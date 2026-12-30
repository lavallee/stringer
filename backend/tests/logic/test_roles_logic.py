"""The pure rules about roles. The checks that run commands (checkRoles,
doctor, programOf) belong to the server and are not part of this module."""

import re

from stringer.logic.roles import ROLES, parse_config_show, parse_version, version_at_least

CONFIG_WITH = """[fetchers]
  web  flip-fetch {url} {dest}
[research]
  find  flip-research find {query}
  ask   flip-research ask {query}
flip runs these verbatim.
"""


def test_every_declared_role_has_the_documented_fields():
    assert [r["id"] for r in ROLES] == ["flip", "agent", "capture", "research.find", "research.ask", "data", "figures", "map", "publish"]
    for r in ROLES:
        for k in ("purpose", "filledBy", "check", "without", "openDefault", "fix"):
            assert r[k], f"{r['id']}.{k}"
    assert [r["id"] for r in ROLES if r["required"]] == ["flip"]


def test_parsers():
    assert parse_config_show(CONFIG_WITH) == {"fetchers": {"web": "flip-fetch {url} {dest}"}, "research": {"find": "flip-research find {query}", "ask": "flip-research ask {query}"}}
    assert parse_version("flip, version 0.26.0") == [0, 26, 0]
    assert version_at_least([0, 26, 0], [0, 26, 0]) and version_at_least([1, 0, 0], [0, 26, 0]) and not version_at_least([0, 25, 9], [0, 26, 0])
    assert parse_version("banana") is None
    assert re.search(r"find = ", ROLES[3]["fix"])
