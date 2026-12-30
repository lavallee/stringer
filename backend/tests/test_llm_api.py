"""Tests for pluggable LLM routing: somm, command hooks, HTTP workload headers, and fallbacks."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from typing import Any

import pytest
from stringer.agent.llm_api import ask, ask_sync, configured, detect_provider, prefer_external


def test_detect_provider_priority() -> None:
    fake_somm = SimpleNamespace(llm=lambda project: None)
    assert detect_provider({}, somm_module=False) is None
    assert not configured({}, somm_module=False)
    assert detect_provider({"OPENAI_API_KEY": "sk-test"}, somm_module=False) == "openai"
    assert detect_provider({"ANTHROPIC_API_KEY": "sk-ant"}, somm_module=False) == "anthropic"
    assert detect_provider({"STRINGER_LLM_PROVIDER": "ollama"}, somm_module=False) == "ollama"
    assert detect_provider({}, somm_module=fake_somm) == "somm"
    assert detect_provider({"STRINGER_LLM_COMMAND": "echo ok", "OPENAI_API_KEY": "sk-test"}, somm_module=fake_somm) == "command"
    assert prefer_external({"STRINGER_LLM_COMMAND": "echo ok"}) is True
    assert prefer_external({"STRINGER_LLM_PROVIDER": "somm"}) is True
    assert prefer_external({"OPENAI_API_KEY": "sk-test"}) is False


def test_openai_ask_sync_sends_workload_and_extra_headers() -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        seen["url"] = url
        seen["headers"] = headers
        seen["body"] = json.loads(body.decode())
        return json.dumps({"choices": [{"message": {"content": '{"kind": "pursuit"}'}}]}).encode()

    out = ask_sync(
        "Pick a kind",
        {"type": "object", "properties": {"kind": {"type": "string"}}},
        env={
            "OPENAI_API_KEY": "sk-test",
            "OPENAI_BASE_URL": "http://127.0.0.1:8787/v1",
            "STRINGER_LLM_PROVIDER": "openai",
            "STRINGER_LLM_MODEL": "gpt-4o-mini",
            "STRINGER_LLM_EXTRA_HEADERS": json.dumps({"X-Tenant": "desk-a"}),
        },
        workload="choose_kind",
        transport=fake_post,
    )
    assert out == '{"kind": "pursuit"}'
    assert seen["url"] == "http://127.0.0.1:8787/v1/chat/completions"
    assert seen["headers"]["X-Somm-Workload"] == "choose_kind"
    assert seen["headers"]["X-Tenant"] == "desk-a"
    assert seen["body"]["response_format"] == {"type": "json_object"}


def test_anthropic_and_ollama_custom_workload_header() -> None:
    seen_headers: list[dict[str, str]] = []

    def fake_anthropic(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        seen_headers.append(headers)
        assert url == "https://api.anthropic.com/v1/messages"
        return json.dumps({"content": [{"type": "text", "text": '{"ok": true}'}]}).encode()

    out = ask_sync(
        "Hello",
        None,
        env={"ANTHROPIC_API_KEY": "sk-ant", "STRINGER_LLM_PROVIDER": "anthropic", "STRINGER_LLM_WORKLOAD_HEADER": "X-Custom-Workload"},
        workload="signal_draft",
        transport=fake_anthropic,
    )
    assert out == '{"ok": true}'
    assert seen_headers[-1]["X-Custom-Workload"] == "signal_draft"

    def fake_ollama(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        seen_headers.append(headers)
        assert url == "http://127.0.0.1:11434/api/chat"
        payload = json.loads(body.decode())
        assert payload["format"] == "json"
        return json.dumps({"message": {"content": '{"answer": 42}'}}).encode()

    out2 = ask_sync(
        "Count",
        {"type": "object"},
        env={"STRINGER_LLM_PROVIDER": "ollama"},
        workload="claim_reading",
        transport=fake_ollama,
    )
    assert out2 == '{"answer": 42}'
    assert seen_headers[-1]["X-Somm-Workload"] == "claim_reading"


async def test_somm_provider_uses_native_async_structured_and_text() -> None:
    calls: list[dict[str, Any]] = []

    class FakeLLM:
        async def agenerate_structured(self, prompt: str, *, schema: dict[str, Any], workload: str, timeout: float, raise_on_failure: bool) -> Any:
            calls.append({"op": "structured", "prompt": prompt, "schema": schema, "workload": workload, "timeout": timeout, "raise_on_failure": raise_on_failure})
            return SimpleNamespace(data={"kind": "pursuit"})

        async def agenerate(self, prompt: str, *, workload: str, timeout: float, raise_on_failure: bool) -> Any:
            calls.append({"op": "text", "prompt": prompt, "workload": workload, "timeout": timeout, "raise_on_failure": raise_on_failure})
            return SimpleNamespace(text="plain answer")

    projects: list[str] = []
    fake_somm = SimpleNamespace(llm=lambda project: (projects.append(project), FakeLLM())[1])

    res1 = await ask(
        "Choose a kind",
        {"type": "object"},
        env={"STRINGER_LLM_PROVIDER": "somm", "STRINGER_SOMM_PROJECT": "stringer-desk"},
        workload="choose_kind",
        timeout=30.0,
        somm_module=fake_somm,
    )
    assert json.loads(res1) == {"kind": "pursuit"}
    assert projects == ["stringer-desk"]
    assert calls[0]["op"] == "structured"
    assert calls[0]["workload"] == "choose_kind"
    assert calls[0]["raise_on_failure"] is True

    res2 = await ask(
        "Summarize",
        None,
        env={"STRINGER_LLM_PROVIDER": "somm"},
        workload="standing_synopsis",
        timeout=20.0,
        somm_module=fake_somm,
    )
    assert res2 == "plain answer"
    assert calls[1]["op"] == "text"
    assert calls[1]["workload"] == "standing_synopsis"


async def test_command_hook_receives_json_stdin_and_workload_env() -> None:
    script = (
        "import json, os, sys; "
        "req = json.loads(sys.stdin.read()); "
        "print(json.dumps({'seen_workload': req['workload'], 'env_workload': os.environ.get('STRINGER_LLM_WORKLOAD')}))"
    )
    cmd = f"{sys.executable} -c {json.dumps(script)}"
    out = await ask(
        "Draft outline",
        {"type": "object"},
        env={"STRINGER_LLM_COMMAND": cmd},
        workload="outline_critique",
        timeout=10.0,
    )
    assert json.loads(out) == {"seen_workload": "outline_critique", "env_workload": "outline_critique"}


async def test_command_hook_nonzero_exit_raises() -> None:
    cmd = f'{sys.executable} -c "import sys; sys.stderr.write(\'router unavailable\'); sys.exit(2)"'
    with pytest.raises(RuntimeError, match="router unavailable"):
        await ask("Hi", None, env={"STRINGER_LLM_COMMAND": cmd}, workload="stringer_ask", timeout=10.0)
