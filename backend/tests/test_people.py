"""The desk's people, in-process: secrets, hashing, roles, membership and failing closed. Also
the first version's sealed files."""
import base64
import hashlib
import hmac
import json
import os
import re
from pathlib import Path

import pytest
from stringer.authz import Person, may_act, need, need_act, role_for
from stringer.people import Membership, People, hash_secret, matches_hash, new_secret, same_secret, seal_key_from, slug_of
from wheelhouse.errors import AdminError

TOKEN = "owner-token-for-tests"


def fresh(tmp: Path, token: str = TOKEN) -> People:
    return People(str(tmp), seal_key=seal_key_from(token), owner_actor="human:owner", owner_hash=lambda: hash_secret(token))


def status(error: pytest.ExceptionInfo) -> int:
    return error.value.status


def test_secrets_are_24_random_bytes_and_only_their_sha256_is_matched():
    s = new_secret()
    assert re.fullmatch(r"[A-Za-z0-9_-]{32}", s)
    assert len(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))) == 24
    assert new_secret() != s
    h = hash_secret(s)
    assert re.fullmatch(r"[0-9a-f]{64}", h)
    assert matches_hash(s, h) is True
    assert matches_hash(s + "x", h) is False
    assert matches_hash("", h) is False
    assert matches_hash(s, "not-a-hash") is False
    assert matches_hash(None, h) is False
    assert matches_hash(s, h + "\n") is False
    assert same_secret("abc", "abc") is True
    assert same_secret("abc", "abd") is False
    assert same_secret("abc", "abcd") is False
    assert same_secret("", "") is False


def test_names_become_ids():
    assert slug_of("Ana Ruiz") == "ana-ruiz"
    assert slug_of("  José   Ñúñez ") == "jose-nunez"
    assert slug_of("!!!") == ""


def test_the_owner_token_works_with_no_people_file_and_the_desk_is_single_owner(tmp_path):
    desk = fresh(tmp_path)
    assert desk.who_is(TOKEN).owner is True
    assert desk.who_is(TOKEN).actor == "human:owner"
    assert desk.who_is("wrong") is None
    assert desk.who_is("") is None
    assert desk.can_see(desk.who_is(TOKEN), "anything") is True
    assert [p.id for p in desk.list()] == ["owner"]
    assert not (tmp_path / ".desk" / "people.json").exists()


def test_invite_sign_in_revoke_the_secret_is_refused_at_once_and_never_stored(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    person, secret = desk.add("Ana Ruiz", ["reporter"], owner)
    assert person.actor == "human:ana-ruiz"
    text = (tmp_path / ".desk" / "people.json").read_text()
    assert secret not in text
    assert hash_secret(secret) in text
    ana = desk.who_is(secret)
    assert [ana.id, ana.name, ana.actor, ana.roles, ana.owner] == ["ana-ruiz", "Ana Ruiz", "human:ana-ruiz", ["reporter"], False]
    closed = []
    desk.on(closed.append)
    desk.revoke("ana-ruiz", owner)
    assert desk.who_is(secret) is None
    assert closed == [{"type": "signed-out", "id": "ana-ruiz"}]
    rows = [json.loads(line) for line in (tmp_path / ".desk" / "people.jsonl").read_text().strip().split("\n")]
    assert [[r["by"], r["event"], r["id"]] for r in rows] == [["human:owner", "person.add", "ana-ruiz"], ["human:owner", "person.revoke", "ana-ruiz"]]


def test_reissuing_a_link_invalidates_the_old_secret_and_reinstates_a_revoked_person(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    _, first = desk.add("Bo", ["editor"], owner)
    _, second = desk.reissue("bo", owner)
    assert desk.who_is(first) is None
    assert desk.who_is(second).id == "bo"
    desk.revoke("bo", owner)
    assert desk.who_is(second) is None
    _, third = desk.reissue("bo", owner)
    assert desk.who_is(third).roles == ["editor"]
    rows = [json.loads(line) for line in (tmp_path / ".desk" / "people.jsonl").read_text().strip().split("\n")]
    assert rows[-1]["event"] == "person.reissue" and rows[-1]["reinstated"] is True


def test_names_are_unique_and_cannot_take_the_owner_identity_roles_are_checked(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    desk.add("Ana", [], owner)
    for name, roles, code in [("ana", [], 409), ("Owner", [], 409), ("", [], 400), ("Cy", ["admin"], 400)]:
        with pytest.raises(AdminError) as e:
            desk.add(name, roles, owner)
        assert status(e) == code, name
    assert desk.set_roles("ana", ["editor", "reporter"], owner).roles == ["reporter", "editor"]


def test_roles_rulings_and_outgoing_words_are_a_reporters_a_reader_can_only_open_sources():
    reporter, editor, reader = Person("human:r", ["reporter"]), Person("human:e", ["editor"]), Person("human:x", [])
    assert role_for("claim.status", {"status": "verified"}) == "reporter"
    assert role_for("claim.status", {"status": "needs-2nd"}) == "any"
    for a in ["question.answer", "question.revise", "draft.save", "directive.add", "directive.withdraw"]:
        assert may_act(reporter, a, {}) is True, a
        assert may_act(editor, a, {}) is False, a
    assert may_act(editor, "claim.status", {"status": "verified"}) is False
    assert may_act(editor, "claim.status", {"status": "retracted"}) is True
    assert may_act(editor, "question.add", {}) is True
    assert may_act(reader, "question.add", {}) is False
    assert may_act(reader, "source.read", {}) is True
    assert may_act(reader, "some.future.action", {}) is False
    with pytest.raises(AdminError) as e:
        need_act(editor, "question.answer", {})
    assert e.value.status == 403 and "reporter role" in e.value.message
    with pytest.raises(AdminError) as e:
        need_act(reader, "claim.add", {})
    assert e.value.status == 403
    with pytest.raises(AdminError) as e:
        need(reporter, "editor")
    assert e.value.status == 403


def test_membership_an_open_notebook_is_the_desks_a_closed_one_is_its_members_and_the_editors(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    ana = desk.who_is(desk.add("Ana", ["reporter"], owner)[1])
    bo = desk.who_is(desk.add("Bo", ["reporter"], owner)[1])
    ed = desk.who_is(desk.add("Ed", ["editor"], owner)[1])
    assert desk.can_see(bo, "nb") is True
    left = []
    desk.on(left.append)
    desk.set_members("nb", ["ana"], ana)
    assert desk.can_see(ana, "nb") is True
    assert desk.can_see(bo, "nb") is False
    assert desk.can_see(ed, "nb") is True
    assert desk.can_see(owner, "nb") is True
    assert desk.can_see(bo, "other") is True
    assert any(e["type"] == "left" and e["id"] == "bo" and e["slug"] == "nb" for e in left)
    with pytest.raises(AdminError) as e:
        desk.set_members("nb", ["ana", "nobody"], ana)
    assert status(e) == 404
    desk.revoke("ana", owner)
    # A revoked member stays listed without blocking further changes.
    assert desk.set_members("nb", ["ana", "bo"], ed)["members"] == ["ana", "bo"]
    desk.set_members("nb", None, ed)
    assert desk.members("nb") is None
    pic = desk.picture("nb", bo, [bo, ed, ed, None])
    assert pic["here"] == ["Ed"]
    assert desk.picture("nb", bo, None)["here"] is None  # who is here cannot be told


def test_a_tampered_people_file_fails_closed_nobody_but_the_owner_gets_in(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    _, secret = desk.add("Ana", [], owner)
    file = tmp_path / ".desk" / "people.json"
    good = file.read_text()
    # Someone gives themselves the editor role by editing the file.
    file.write_text(good.replace('"roles": []', '"roles": ["editor"]'))
    assert desk.who_is(secret) is None
    assert desk.who_is(TOKEN).owner is True
    assert "seal" in desk.roster()["problem"]
    with pytest.raises(AdminError) as e:
        desk.add("Cy", [], owner)
    assert status(e) == 409
    # Someone adds a person with a hash they know the secret of.
    forged = json.loads(good)
    forged["people"].append({"id": "mallory", "name": "Mallory", "roles": ["editor"], "hash": hash_secret("mine")})
    file.write_text(json.dumps(forged))
    assert desk.who_is("mine") is None
    assert desk.who_is(secret) is None
    assert desk.binding("ana") is None  # a session resting on it fails too
    # Restoring the file restores access.
    file.write_text(good)
    assert desk.who_is(secret).id == "ana"


def test_an_unreadable_or_malformed_people_file_fails_closed(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    _, secret = desk.add("Ana", ["reporter"], owner)
    file = tmp_path / ".desk" / "people.json"
    file.write_text("{ not json")
    assert desk.who_is(secret) is None
    assert desk.who_is(TOKEN).owner is True
    file.write_text(json.dumps({"people": "everyone"}))
    assert desk.who_is(secret) is None
    if os.getuid() != 0:
        file.write_text("{}")
        file.chmod(0)
        assert desk.who_is(secret) is None
        assert desk.who_is(TOKEN).owner is True
        file.chmod(0o600)


def test_a_server_with_a_different_key_does_not_trust_anothers_people_file(tmp_path):
    desk = fresh(tmp_path)
    _, secret = desk.add("Ana", ["reporter"], desk.who_is(TOKEN))
    assert fresh(tmp_path, "another-token").who_is(secret) is None


def test_a_broken_membership_file_hides_closed_and_open_notebooks_from_all_but_editors(tmp_path):
    desk = fresh(tmp_path)
    owner = desk.who_is(TOKEN)
    ana = desk.who_is(desk.add("Ana", ["reporter"], owner)[1])
    (tmp_path / ".desk" / "membership.json").write_text('{"nb": "ana"}')
    assert desk.can_see(ana, "nb") is False
    assert desk.can_see(ana, "open-one") is False
    assert desk.can_see(owner, "nb") is True
    with pytest.raises(AdminError) as e:
        desk.set_members("nb", ["ana"], owner)
    assert status(e) == 409


# --- the files are the first version's ---------------------------------------------------------------

def node_seal(token: str, people: list) -> str:
    key = hmac.new(token.encode(), b"stringer people seal v1", hashlib.sha256).digest()
    # JSON.stringify(list): no spaces, keys in insertion order.
    return hmac.new(key, json.dumps(people, separators=(",", ":"), ensure_ascii=False).encode(), hashlib.sha256).hexdigest()


def test_a_people_file_the_node_server_sealed_is_accepted_and_ours_reads_the_same(tmp_path):
    secret = "a-secret-for-ana"
    people = [{"id": "ana", "name": "Ána", "roles": ["reporter"], "hash": hash_secret(secret), "added_by": "human:owner",
               "added_at": "2026-01-01T00:00:00.000Z", "issued_at": "2026-01-01T00:00:00.000Z"}]
    (tmp_path / ".desk").mkdir()
    (tmp_path / ".desk" / "people.json").write_text(json.dumps({"people": people, "seal": node_seal(TOKEN, people)}, indent=2,
                                                                ensure_ascii=False) + "\n")
    desk = fresh(tmp_path)
    assert desk.who_is(secret).name == "Ána"
    desk.set_roles("ana", ["reporter", "editor"], desk.owner)
    raw = json.loads((tmp_path / ".desk" / "people.json").read_text())
    assert raw["seal"] == node_seal(TOKEN, raw["people"])


def test_membership_writes_the_node_servers_format(tmp_path):
    m = Membership(str(tmp_path))
    out, lost = m.set_members("nb", ["ana", "bo", "ana"], Person("human:ed", ["editor"]), known=["ana", "bo"], everyone=["ana", "bo", "cy"])
    assert out == {"members": ["ana", "bo"]} and lost == ["cy"]
    assert (tmp_path / ".desk" / "membership.json").read_text() == '{\n  "nb": [\n    "ana",\n    "bo"\n  ]\n}\n'
