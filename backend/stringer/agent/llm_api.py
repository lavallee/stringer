"""Pluggable LLM routing for one-shot ``Services.ask`` calls.

Supports four optional backends with zero required dependencies:

1. **Command hook** (``STRINGER_LLM_COMMAND``): runs an external command receiving JSON
   ``{"prompt", "schema", "workload", "cwd", "timeout"}`` on stdin and returning the answer on
   stdout. Also sets ``STRINGER_LLM_WORKLOAD`` in the child environment.
2. **somm** (optional: ``uv sync --extra somm``, or ``STRINGER_LLM_PROVIDER=somm``): routes
   through ``somm.llm(project="stringer")`` using native async ``agenerate_structured`` /
   ``agenerate`` with per-task ``workload`` telemetry, budgets, and routing.
3. **HTTP endpoints** (``OPENAI_API_KEY`` + optional ``OPENAI_BASE_URL``, ``ANTHROPIC_API_KEY`` +
   optional ``ANTHROPIC_BASE_URL``, or ``STRINGER_LLM_PROVIDER=ollama``): works with direct
   providers or ``somm serve``. Automatically attaches ``X-Somm-Workload`` (configurable via
   ``STRINGER_LLM_WORKLOAD_HEADER``) and any JSON headers in ``STRINGER_LLM_EXTRA_HEADERS``.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import shlex
import urllib.request
from collections.abc import Callable
from typing import Any

from .prompts import ASK_INSTRUCTIONS

Transport = Callable[[str, dict[str, str], bytes, float], bytes]


def _default_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _import_somm() -> Any | None:
    try:
        return importlib.import_module("somm")
    except ImportError:
        return None


def detect_provider(env: dict[str, str], *, somm_module: Any = None) -> str | None:
    if (env.get("STRINGER_LLM_COMMAND") or "").strip():
        return "command"
    explicit = (env.get("STRINGER_LLM_PROVIDER") or "").strip().lower()
    if explicit in ("somm", "openai", "anthropic", "ollama"):
        return explicit
    mod = _import_somm() if somm_module is None else (somm_module or None)
    if mod is not None:
        return "somm"
    if (env.get("OPENAI_API_KEY") or "").strip():
        return "openai"
    if (env.get("ANTHROPIC_API_KEY") or "").strip():
        return "anthropic"
    return None


def configured(env: dict[str, str], *, somm_module: Any | None = None) -> bool:
    return detect_provider(env, somm_module=somm_module) is not None


def prefer_external(env: dict[str, str]) -> bool:
    """True when the user explicitly selected a command hook or somm over the Codex CLI."""
    if (env.get("STRINGER_LLM_COMMAND") or "").strip():
        return True
    return (env.get("STRINGER_LLM_PROVIDER") or "").strip().lower() == "somm"


def _extra_headers(env: dict[str, str], workload: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    raw_extra = (env.get("STRINGER_LLM_EXTRA_HEADERS") or "").strip()
    if raw_extra:
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if isinstance(k, str) and k.strip() and v is not None:
                        headers[k.strip()] = str(v)
        except json.JSONDecodeError:
            pass
    workload_header = (env.get("STRINGER_LLM_WORKLOAD_HEADER") or "X-Somm-Workload").strip()
    if workload_header and workload:
        headers[workload_header] = workload
    return headers


def _prompt_with_schema(prompt: str, schema: dict[str, Any] | None) -> str:
    if not schema:
        return prompt
    return f"{prompt}\n\nRespond with a single JSON object matching this schema:\n{json.dumps(schema)}"


def ask_sync(
    prompt: str,
    schema: dict[str, Any] | None,
    *,
    env: dict[str, str],
    workload: str = "stringer_ask",
    timeout: float = 45.0,
    transport: Transport = _default_post,
) -> str:
    provider = detect_provider(env)
    if provider not in ("openai", "anthropic", "ollama"):
        raise RuntimeError(f"HTTP provider not configured (detected: {provider!r}).")
    user_content = _prompt_with_schema(prompt, schema)
    extra = _extra_headers(env, workload)

    if provider == "openai":
        key = (env.get("OPENAI_API_KEY") or "").strip()
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set.")
        base = (env.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        model = (env.get("STRINGER_LLM_MODEL") or "gpt-4o-mini").strip()
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": ASK_INSTRUCTIONS},
                {"role": "user", "content": user_content},
            ],
        }
        if schema:
            payload["response_format"] = {"type": "json_object"}
        raw = transport(
            f"{base}/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **extra},
            json.dumps(payload).encode(),
            timeout,
        )
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
        return str(parsed["choices"][0]["message"]["content"])

    if provider == "anthropic":
        key = (env.get("ANTHROPIC_API_KEY") or "").strip()
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        base = (env.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").rstrip("/")
        model = (env.get("STRINGER_LLM_MODEL") or "claude-3-5-sonnet-latest").strip()
        payload = {
            "model": model,
            "max_tokens": 2048,
            "system": ASK_INSTRUCTIONS,
            "messages": [{"role": "user", "content": user_content}],
        }
        raw = transport(
            f"{base}/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01", "Content-Type": "application/json", **extra},
            json.dumps(payload).encode(),
            timeout,
        )
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
        blocks = parsed.get("content") or []
        return "".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")

    # ollama
    host = (env.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
    model = (env.get("STRINGER_LLM_MODEL") or "llama3.2").strip()
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": ASK_INSTRUCTIONS},
            {"role": "user", "content": user_content},
        ],
    }
    if schema:
        payload["format"] = "json"
    raw = transport(
        f"{host}/api/chat",
        {"Content-Type": "application/json", **extra},
        json.dumps(payload).encode(),
        timeout,
    )
    parsed = json.loads(raw.decode("utf-8", errors="replace"))
    return str((parsed.get("message") or {}).get("content") or "")


async def _ask_command(
    prompt: str,
    schema: dict[str, Any] | None,
    *,
    env: dict[str, str],
    workload: str,
    cwd: str | None,
    timeout: float,
) -> str:
    cmd_str = (env.get("STRINGER_LLM_COMMAND") or "").strip()
    argv = shlex.split(cmd_str)
    if not argv:
        raise RuntimeError("STRINGER_LLM_COMMAND is empty.")
    child_env = {**env, "STRINGER_LLM_WORKLOAD": workload}
    payload = json.dumps({
        "prompt": prompt,
        "schema": schema,
        "workload": workload,
        "cwd": cwd,
        "timeout": timeout,
    }).encode()
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd or None,
        env=child_env,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(payload), timeout=timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"STRINGER_LLM_COMMAND timed out after {timeout}s.") from None
    if proc.returncode != 0:
        err = stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(err or f"STRINGER_LLM_COMMAND exited with status {proc.returncode}.")
    return stdout.decode("utf-8", errors="replace").strip()


async def _ask_somm(
    prompt: str,
    schema: dict[str, Any] | None,
    *,
    env: dict[str, str],
    workload: str,
    timeout: float,
    somm_module: Any | None = None,
) -> str:
    mod = somm_module if somm_module is not None else _import_somm()
    if mod is None:
        raise RuntimeError("somm is not installed. Install with: uv sync --extra somm")
    project = (env.get("STRINGER_SOMM_PROJECT") or "stringer").strip()
    llm = mod.llm(project=project)
    if schema:
        result = await llm.agenerate_structured(
            prompt,
            schema=schema,
            workload=workload,
            timeout=timeout,
            raise_on_failure=True,
        )
        data = getattr(result, "data", None)
        if data is not None:
            return data if isinstance(data, str) else json.dumps(data)
        return str(getattr(result, "text", result))
    result = await llm.agenerate(
        prompt,
        workload=workload,
        timeout=timeout,
        raise_on_failure=True,
    )
    return str(getattr(result, "text", result))


async def ask(
    prompt: str,
    schema: dict[str, Any] | None,
    *,
    env: dict[str, str],
    workload: str = "stringer_ask",
    cwd: str | None = None,
    timeout: float = 45.0,
    transport: Transport = _default_post,
    somm_module: Any | None = None,
) -> str:
    provider = detect_provider(env, somm_module=somm_module)
    if provider == "command":
        return await _ask_command(prompt, schema, env=env, workload=workload, cwd=cwd, timeout=timeout)
    if provider == "somm":
        return await _ask_somm(prompt, schema, env=env, workload=workload, timeout=timeout, somm_module=somm_module)
    return await asyncio.to_thread(
        ask_sync,
        prompt,
        schema,
        env=env,
        workload=workload,
        timeout=timeout,
        transport=transport,
    )
