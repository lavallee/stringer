"""What is left for a person, once the standards have settled what they can.

- ``queue``: the exception queue, ranked by consequence and capped. Over the cap it says which
  rule or which part of the commission is producing the overflow instead of growing.
- The sampled audit: ``choose_sample`` picks standard-settled items reproducibly from a seed;
  ``record_audit`` writes a person's agree or disagree (a disagreement reopens the item and is
  counted against the rule); ``next_state`` moves each rule's sampling rate by switching rules
  of the kind acceptance sampling uses; ``with_suspensions`` stops a failing rule settling.
- ``trace_escape``: how a corrected fact had been settled.
- ``digest``: what was settled since a time, for "show me what you did".
- ``overview``: what we know, what we do not, and three to five next actions.

Pure functions over assessments (``standards.assess``) and journal rows
(``story/settlements.jsonl``). No I/O, no clock: times are passed in.
"""

from __future__ import annotations

import copy
import hashlib
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from stringer.logic.standards import (
    DEFAULT_STANDARDS,
    Assessment,
    _idkey,
    digest_of,
    settlement_id,
)

# ---------------------------------------------------------------------------------------------
# The exception queue
# ---------------------------------------------------------------------------------------------

_REMEDY = {
    "adverse": "These name parties in unfavourable terms. If the commission is about one party, list it in the "
               "commission so the others stop being flagged; if not, the commission is too broad.",
    "adverse-cannot-tell": "The record cannot show these are not adverse. Name the commission's parties, or "
                           "rephrase claims so the subject of the unfavourable predicate is explicit.",
    "absence": "Claims that something does not exist. Scope each to the corpus or to named surfaces, or keep "
               "only the null the answer rests on.",
    "load-bearing": "More claims carry the piece than a person can read. Narrow the answer, or clear flip's "
                    "load-bearing flag where a claim does not carry it.",
    "verified-without-basis": "flip shows these verified with no rule or person behind it. Rule on them as a "
                              "batch, or send them back to asserted.",
    "sole-support-load-bearing": "Load-bearing claims rest on one origin. Find a second, independent origin.",
    "sole-support-ungraded": "Load-bearing claims rest on ungraded sources. Grade them.",
    "decides-adverse": "Source grades decide possibly adverse claims; they are read with those claims.",
    "rubric-check-failed": "Grades that do not follow from the record. Regrade, or recapture thin copies.",
    "contrary-evidence": "Recorded evidence contradicts these claims. Rule on them, or supersede them.",
    "audit-disagreed": "A person disagreed with what a rule settled. Revise the rule if this recurs.",
    "thin-evidence": "The desk sends thin evidence to the queue. Let the agent work it by default instead.",
    "routed": "A machine check routed these. Its threshold may be miscalibrated.",
    "interview-quotation": "Quotations from speech wait for the reporter who heard them.",
    "contrary-since-ruling": "Tests recorded after a person's ruling found errors.",
}


@dataclass
class Queue:
    items: list[Assessment]
    open: int
    cap: int
    overflow: int
    diagnosis: list[dict[str, Any]] = field(default_factory=list)
    held_back: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"items": [a.to_dict() for a in self.items], "open": self.open, "cap": self.cap,
                "overflow": self.overflow, "diagnosis": self.diagnosis, "held_back": self.held_back}


def _key(a: Assessment) -> tuple:
    # within a tier, claims come before the sources that are checked with them
    return (a.rank[0], 0 if a.item_type == "claim" else 1, a.rank[1], _idkey(a.item))


def queue(assessments: Iterable[Assessment], standards: Mapping | None = None, *, cap: int | None = None) -> Queue:
    """The items waiting on a person, ranked: adverse first, then load-bearing, then by reach
    (how many reader questions, beats, answers and other claims depend on it); within a tier a
    claim comes before the sources checked with it. At most ``cap``
    are open (the desk's ``queue.cap``, default 10). Past the cap the rest are held back, not
    dropped, and ``diagnosis`` names the causes producing them, largest first, each with the
    rule or commission part responsible and a remedy."""
    standards = standards or DEFAULT_STANDARDS
    cap = int(cap if cap is not None else (standards.get("queue") or {}).get("cap", 10))
    waiting = sorted((a for a in assessments if a.awaiting and not a.set_aside), key=_key)
    items, rest = waiting[:cap], waiting[cap:]
    q = Queue(items=items, open=len(waiting), cap=cap, overflow=len(rest), held_back=[a.item for a in rest])
    if rest:
        q.diagnosis = diagnose(waiting, standards, cap)
    return q


def diagnose(waiting: list[Assessment], standards: Mapping, cap: int) -> list[dict[str, Any]]:
    """Why there are more items than a person can attend to, by cause."""
    by: dict[str, list[Assessment]] = defaultdict(list)
    for a in waiting:
        by[a.why_code or "unexplained"].append(a)
    out = []
    for code, group in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        d: dict[str, Any] = {"cause": code, "count": len(group), "items": [a.item for a in group],
                             "remedy": _REMEDY.get(code, "Look at what these share.")}
        if code == "load-bearing":
            only_flag = [a.item for a in group if a.load_bearing and all(b.startswith("flip records") for b in a.load_bearing)]
            d["part"] = "load-bearing definition"
            if only_flag:
                d["detail"] = (f"{len(only_flag)} of {len(group)} are load-bearing only because flip's flag is set "
                               f"({', '.join(only_flag)}); the answer and the first beats do not cite them.")
        elif code in ("adverse", "adverse-cannot-tell"):
            d["part"] = "always a person's: adverse"
        elif code == "absence":
            d["part"] = "always a person's: absence"
        else:
            rules = Counter(a.rule for a in group if a.rule)
            if rules:
                d["part"] = "rule " + ", ".join(r for r, _ in rules.most_common())
        out.append(d)
    changes = ((standards.get("tightened_by") or {}).get("changes")) or []
    for ch in changes:
        hit = [a.item for a in waiting if any(c.param == ch["param"] and c.passed is False for c in a.checks)]
        if hit:
            out.append({"cause": "commission", "part": f"commission: {ch['param']} = {ch['value']} (desk: {ch['desk']})",
                        "count": len(hit), "items": hit,
                        "remedy": "The commission's tightening produces these. Keep it if it is meant; otherwise relax it to the desk standard."})
    out.sort(key=lambda d: -d["count"])
    total = len(waiting)
    out.insert(0, {"cause": "summary", "count": total,
                   "detail": f"{total} items wait on a person against a cap of {cap}. That many means a standard is "
                             f"miscalibrated or the commission is too broad; the largest cause is "
                             f"{out[0]['cause'] if out else 'unknown'} ({out[0]['count'] if out else 0})."})
    return out


# ---------------------------------------------------------------------------------------------
# Sampling, audits and switching rules
# ---------------------------------------------------------------------------------------------

MODES = ("normal", "tightened", "reduced", "suspended")
#: Below this share of the claim's words in its passages, a settlement is sampled at the
#: tightened rate (stratified sampling, ISA 530 Appendix 1).
LOW_COVERAGE = 0.25


def initial_state(rule: str) -> dict[str, Any]:
    return {"rule": rule, "mode": "normal", "results": [], "since": [], "switches": []}


def rate(state: Mapping | None, standards: Mapping | None = None) -> float:
    """The audit rate a rule's state calls for, kept within [floor, 1]."""
    s = (standards or DEFAULT_STANDARDS).get("sample") or {}
    mode = (state or {}).get("mode", "normal")
    r = {"normal": s.get("rate", 0.10), "tightened": s.get("tightened", 0.25),
         "reduced": s.get("reduced", 0.05), "suspended": 1.0}[mode]
    return max(float(s.get("floor", 0.05)), min(1.0, float(r)))


def next_state(state: Mapping, result: str) -> dict[str, Any]:
    """Move a rule's sampling state by one audit result (``agree`` or ``disagree``).

    After ANSI/ASQ Z1.4's switching rules, with one audited item as one lot:
    normal -> tightened when 2 of the last 5 audits disagree; tightened -> normal after 5
    agreements in a row; normal -> reduced after 10 agreements in a row; reduced -> normal on
    any disagreement; tightened -> suspended when 5 disagreements accumulate while tightened.
    A suspended rule stays suspended until a person adopts a new version of it."""
    if result not in ("agree", "disagree"):
        raise ValueError("an audit result is agree or disagree")
    st = copy.deepcopy(dict(state))
    st["results"] = [*st.get("results", []), result]
    mode = st.get("mode", "normal")
    if mode == "suspended":
        return st
    since = [*st.get("since", []), result]
    new = mode
    run = 0
    for r in reversed(since):
        if r != "agree":
            break
        run += 1
    if mode == "normal":
        if since[-5:].count("disagree") >= 2:
            new = "tightened"
        elif run >= 10:
            new = "reduced"
    elif mode == "tightened":
        if since.count("disagree") >= 5:
            new = "suspended"
        elif run >= 5:
            new = "normal"
    elif mode == "reduced" and result == "disagree":
        new = "normal"
    if new != mode:
        st["switches"] = [*st.get("switches", []), {"from": mode, "to": new, "after": len(st["results"])}]
        st["mode"], st["since"] = new, []
    else:
        st["since"] = since
    return st


def fold_states(rows: Iterable[Mapping]) -> dict[str, dict[str, Any]]:
    """Each rule's sampling state, from the audit rows of the journal, in time order. A rule's
    state is keyed by its versioned id (``document.v1``), so a new version starts afresh."""
    states: dict[str, dict[str, Any]] = {}
    for r in sorted((r for r in rows if r.get("act") == "audit"), key=lambda r: str(r.get("at") or "")):
        for rule in str(r.get("rule") or "").split("+"):
            if rule:
                states[rule] = next_state(states.get(rule) or initial_state(rule), r["result"])
    return states


def with_suspensions(standards: Mapping, states: Mapping[str, Mapping]) -> dict[str, Any]:
    """The standard set with every suspended rule switched off (a tightening), so the items it
    would settle go back to people until it is revised. The digest changes, as it should."""
    out = copy.deepcopy(dict(standards))
    for rule, st in states.items():
        if st.get("mode") != "suspended":
            continue
        name, _, ver = rule.rpartition(".v")
        r = (out.get("rules") or {}).get(name)
        if r and str(r.get("version")) == ver:
            r["enabled"] = False
            r["suspended"] = True
    out["digest"] = digest_of(out)
    return out


def _u(seed: str, item: str, rule: str, digest: str) -> float:
    h = hashlib.sha256(f"{seed}|{item}|{rule}|{digest}".encode()).hexdigest()
    return int(h[:16], 16) / 2 ** 64


def choose_sample(assessments: Iterable[Assessment], *, seed: str, states: Mapping[str, Mapping] | None = None,
                  standards: Mapping | None = None, already: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Choose standard-settled items to audit, reproducibly.

    Each candidate gets a number u in [0, 1) from sha256(seed, item, rule, standards digest);
    it is chosen when u is below its rule's current rate. Anyone holding the seed and the
    assessments can recompute the choice. At least ``sample.minimum`` items (default 3) are
    chosen per pursuit when there are that many, taking the lowest u first. Items in
    ``already`` (chosen before and not yet audited) are not chosen again."""
    standards = standards or DEFAULT_STANDARDS
    states = states or {}
    skip = set(already)
    pool = [a for a in assessments if a.way == "standard" and a.rule and a.item not in skip]
    scored = []
    for a in pool:
        rules = a.rule.split("+")
        r = max(rate(states.get(x), standards) for x in rules)
        stratum = "rule"
        cov = (a.evidence or {}).get("passage_coverage")
        if cov is not None and cov < LOW_COVERAGE:
            # a passage carrying little of the claim's wording: the risk stratum, sampled harder
            r, stratum = max(r, rate({"mode": "tightened"}, standards)), "low passage coverage"
        scored.append({"item": a.item, "rule": a.rule, "u": _u(seed, a.item, a.rule, str(a.standards.get("digest"))),
                       "rate": r, "stratum": stratum, "seed": seed, "standards": dict(a.standards)})
    chosen = [s for s in scored if s["u"] < s["rate"]]
    minimum = int((standards.get("sample") or {}).get("minimum", 3))
    if len(chosen) < minimum:
        extra = sorted((s for s in scored if s not in chosen), key=lambda s: s["u"])
        chosen += extra[: minimum - len(chosen)]
    for s in chosen:
        s["why"] = "u below the rule's rate" if s["u"] < s["rate"] else "to reach the minimum per pursuit"
    return sorted(chosen, key=lambda s: _idkey(s["item"]))


def sample_rows(chosen: Iterable[Mapping], at: str) -> list[dict[str, Any]]:
    """Journal rows recording which items were chosen, so the choice is auditable later."""
    rows = []
    for s in chosen:
        row = {"schema": "stringer-settlement/1", "act": "sampled", "item": s["item"], "rule": s["rule"],
               "standards": s["standards"], "seed": s["seed"], "u": s["u"], "rate": s["rate"], "why": s.get("why"),
               "by": "tool:stringer-review", "at": at}
        row["id"] = settlement_id({**row, "flip": [s["seed"]]})
        rows.append(row)
    return rows


def record_audit(settlement: Mapping, *, result: str, by: str, at: str, note: str | None = None) -> dict[str, Any]:
    """A person's audit of one settlement. Returns {rows, actions}: the audit row and, on a
    disagreement, a reopen row plus the flip commands that undo the settlement. Only a person
    audits: ``by`` must be a ``human:`` actor."""
    if result not in ("agree", "disagree"):
        raise ValueError("an audit result is agree or disagree")
    if not str(by).startswith("human:"):
        raise ValueError("an audit is a person's act; by must be a human: actor")
    base = {"schema": "stringer-settlement/1", "item": settlement["item"], "rule": settlement.get("rule"),
            "standards": settlement.get("standards"), "settlement": settlement.get("id"), "by": by, "at": at}
    rows = [{**base, "act": "audit", "result": result, "note": note}]
    actions: list[list[str]] = []
    if result == "disagree":
        rows.append({**base, "act": "reopen", "why": f"audit by {by} disagreed with {settlement.get('rule')}"
                                                     + (f": {note}" if note else ""), "counts_against": settlement.get("rule")})
        actions = [list(a) for a in settlement.get("undo") or [] if a]
    for r in rows:
        r["id"] = settlement_id({**r, "flip": [r["act"], at]})
    return {"rows": rows, "actions": actions}


def rule_record(rows: Iterable[Mapping]) -> dict[str, dict[str, Any]]:
    """Per rule: items settled, audited, agreed, disagreed, escapes, and the observed audit
    error rate. This is how the desk measures its standards."""
    rows = list(rows)
    rec: dict[str, dict[str, Any]] = defaultdict(lambda: {"settled": 0, "audited": 0, "agreed": 0, "disagreed": 0, "escapes": 0})
    for r in rows:
        for rule in str(r.get("rule") or "").split("+"):
            if not rule:
                continue
            if r.get("act") == "settle":
                rec[rule]["settled"] += 1
            elif r.get("act") == "audit":
                rec[rule]["audited"] += 1
                rec[rule]["agreed" if r.get("result") == "agree" else "disagreed"] += 1
            elif r.get("act") == "escape":
                rec[rule]["escapes"] += 1
    states = fold_states(rows)
    out = {}
    for rule, v in rec.items():
        v = dict(v)
        v["error_rate"] = round(v["disagreed"] / v["audited"], 4) if v["audited"] else None
        v["mode"] = (states.get(rule) or {}).get("mode", "normal")
        out[rule] = v
    return out


# ---------------------------------------------------------------------------------------------
# Escapes
# ---------------------------------------------------------------------------------------------

def trace_escape(correction: Mapping, rows: Iterable[Mapping]) -> dict[str, Any]:
    """Given a correction to a published fact ({item, at, by, note}), find how that fact was
    settled before the correction: which way and rule (and standard version), whether it was
    sampled and what the audit said, or which person ruled. Returns the trace and the journal
    row that counts the escape against the rule (or the person). Says plainly when nothing
    recorded how the fact was settled."""
    item, when = correction["item"], str(correction.get("at") or "￿")
    mine = sorted((r for r in rows if r.get("item") == item and str(r.get("at") or "") <= when),
                  key=lambda r: str(r.get("at") or ""))
    settle = [r for r in mine if r.get("act") in ("settle", "person")]
    last = settle[-1] if settle else None
    trace: dict[str, Any] = {"item": item, "correction": dict(correction)}
    if last is None:
        trace.update(settled=None, way="unrecorded",
                     summary=f"Nothing in the settlements journal records how {item} was settled before it was corrected.")
    else:
        sampled = [r for r in mine if r.get("act") == "sampled" and r.get("rule") == last.get("rule") and str(r.get("at") or "") >= str(last.get("at") or "")]
        audits = [r for r in mine if r.get("act") == "audit" and r.get("settlement") == last.get("id")]
        way = "person" if last.get("act") == "person" else ("sample" if audits else last.get("way") or "standard")
        trace.update(
            settled={k: last.get(k) for k in ("id", "act", "way", "rule", "standards", "by", "at", "standing", "reason")},
            way=way, rule=last.get("rule"), by=last.get("by"),
            sampled=bool(sampled), sample=sampled[-1] if sampled else None,
            audit=audits[-1] if audits else None,
        )
        if way == "person":
            trace["summary"] = f"{item} was ruled {last.get('standing')} by {last.get('by')} on {str(last.get('at') or '')[:10]}."
        else:
            s = last.get("standards") or {}
            a = audits[-1] if audits else None
            trace["summary"] = (f"{item} was settled by rule {last.get('rule')} of {s.get('id')} v{s.get('version')} on "
                                f"{str(last.get('at') or '')[:10]}; "
                                + (f"audited by {a['by']}, who {'agreed' if a['result'] == 'agree' else 'disagreed'}." if a else
                                   "chosen for the sample but not yet audited." if sampled else "not sampled."))
    row = {"schema": "stringer-settlement/1", "act": "escape", "item": item, "rule": trace.get("rule"),
           "standards": (trace.get("settled") or {}).get("standards"), "settled_by": trace.get("by"), "way": trace["way"],
           "by": correction.get("by"), "at": correction.get("at"), "note": correction.get("note")}
    row["id"] = settlement_id({**row, "flip": ["escape", str(correction.get("at"))]})
    trace["row"] = row
    return trace


# ---------------------------------------------------------------------------------------------
# The digest and the overview
# ---------------------------------------------------------------------------------------------

def digest(rows: Iterable[Mapping], since: str, *, assessments: Iterable[Assessment] = (), limit: int = 5) -> dict[str, Any]:
    """What was settled since ``since``: counts by way and rule, what was reopened, audit
    results, and the handful of items worth a glance (reopened items, audit disagreements, and
    the standard-settled items with the most depending on them)."""
    rows = [r for r in rows if str(r.get("at") or "") > since]
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r.get("act") == "settle":
            counts[r.get("way") or "standard"][r.get("rule") or "-"] += 1
        elif r.get("act") == "person":
            counts["person"][r.get("by") or "-"] += 1
    reopened = [r["item"] for r in rows if r.get("act") == "reopen"]
    audits = [r for r in rows if r.get("act") == "audit"]
    by_item = {a.item: a for a in assessments}
    settled_items = [r["item"] for r in rows if r.get("act") == "settle"]
    glance: list[dict[str, Any]] = []
    for r in audits:
        if r.get("result") == "disagree":
            glance.append({"item": r["item"], "why": f"{r.get('by')} disagreed with {r.get('rule')}"})
    for item in reopened:
        if not any(g["item"] == item for g in glance):
            glance.append({"item": item, "why": "reopened"})
    ranked = sorted({i for i in settled_items if i in by_item}, key=lambda i: by_item[i].rank)
    for item in ranked:
        if len(glance) >= limit:
            break
        if not any(g["item"] == item for g in glance):
            a = by_item[item]
            glance.append({"item": item, "why": f"settled by {a.rule}; {sum(a.reach.values()) if a.reach else 0} things depend on it"})
    return {
        "since": since,
        "total": sum(sum(v.values()) for v in counts.values()),
        "by_way": {w: dict(v) for w, v in counts.items()},
        "reopened": reopened,
        "audits": {"agree": sum(1 for r in audits if r.get("result") == "agree"),
                   "disagree": sum(1 for r in audits if r.get("result") == "disagree")},
        "glance": glance[:limit],
    }


def overview(assessments: Iterable[Assessment], gaps: Iterable[Mapping] = (), *, q: Queue | None = None,
             standards: Mapping | None = None, limit: int = 5) -> dict[str, Any]:
    """What we know, what we do not, and what is next.

    ``know``: claims whose standing is established, with how. ``unknown``: claims that are not,
    with what stands in the way, then the gaps (an input list of {text, refs?}, from the story
    map). ``next``: three to five actions: a person's items from the top of the queue, then the
    agent's moves grouped by kind, then the top gaps. Fewer than three only when there is less
    than that to do, and it says so."""
    alist = [a for a in assessments if a.item_type == "claim" and not a.set_aside]
    q = q or queue(assessments, standards)
    know = [{"item": a.item, "how": a.way + (f" ({a.rule})" if a.rule else ""), "reasons": a.reasons[:1]}
            for a in alist if a.standing == "established"]
    unknown = [{"item": a.item, "standing": a.standing, "why": a.why or (a.next or "")}
               for a in sorted(alist, key=_key) if a.standing != "established"]
    gaps = list(gaps)
    unknown += [{"gap": g.get("text"), "refs": list(g.get("refs") or [])} for g in gaps]
    nxt: list[dict[str, Any]] = []
    for a in q.items[:2]:
        nxt.append({"who": "person", "text": f"Rule on {a.item}: {a.why}", "refs": [a.item]})
    moves: dict[str, list[str]] = defaultdict(list)
    for a in sorted(alist, key=_key):
        if a.way == "default" and a.next and a.next.startswith("agent:"):
            moves[_move_kind(a.next)].append(a.item)
    for kind, items in sorted(moves.items(), key=lambda kv: -len(kv[1])):
        if len(nxt) >= limit - (1 if gaps else 0):
            break
        nxt.append({"who": "agent", "text": f"{kind} for {', '.join(items[:6])}" + (f" and {len(items) - 6} more" if len(items) > 6 else ""),
                    "refs": items})
    for g in gaps:
        if len(nxt) >= limit:
            break
        nxt.append({"who": g.get("who", "agent"), "text": f"Close a gap: {g.get('text')}", "refs": list(g.get("refs") or []),
                    "gap": True})
    # one kind of move over many claims reads as one action; split it until there are three
    by_item = {a.item: a for a in alist}
    while len(nxt) < 3:
        # a gap's refs are questions, beats or sources as well as claims: never split one
        group = max((n for n in nxt if n["who"] == "agent" and not n.get("gap") and len(n["refs"]) > 1),
                    key=lambda n: len(n["refs"]), default=None)
        if group is None:
            break
        first = group["refs"][0]
        rest = group["refs"][1:]
        nxt[nxt.index(group)] = {"who": "agent", "text": _sentence(by_item[first].next.removeprefix("agent:").strip()), "refs": [first]}
        label = group["text"].split(" for ")[0]
        nxt.append({"who": "agent", "text": f"{label} for {', '.join(rest[:6])}" + (f" and {len(rest) - 6} more" if len(rest) > 6 else ""),
                    "refs": rest})
    for a in q.items[2:]:
        if len(nxt) >= min(limit, 3):
            break
        nxt.append({"who": "person", "text": f"Rule on {a.item}: {a.why}", "refs": [a.item]})
    out = {"know": know, "unknown": unknown, "next": nxt[:limit]}
    if len(out["next"]) < 3:
        out["note"] = "Fewer than three next actions: there is no more to do on the record as it stands."
    return out


def _sentence(t: str) -> str:
    return t[:1].upper() + t[1:]


def _move_kind(next_text: str) -> str:
    t = next_text.removeprefix("agent:").strip()
    for key, label in (("cite", "Cite the document as the claim's subject and record its passage"),
                       ("record the passage", "Record the passage each claim rests on"),
                       ("widen", "Widen the recorded passage to carry every figure"),
                       ("derivation", "Record a derivation that reproduces the number"),
                       ("extract", "Extract readable text of the held copy"),
                       ("pin", "Pin the dataset a derivation reads"),
                       ("second source", "Find a second source of independent origin"),
                       ("find where", "Find where the figures come from"),
                       ("grade", "Grade against the rubric")):
        if key in t:
            return label
    return t[:60]
