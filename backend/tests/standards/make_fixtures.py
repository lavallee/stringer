"""Write the invented notebooks the standards are tested on, under ``fixtures/<slug>/``.

Every place, organisation, person, document and number here is made up. The notebooks have the
shape of real ones (flip's snapshot, held texts, events), and each claim is written to exercise
one thing the standards must get right; the tests say which.

Per notebook:

- ``snapshot.json``     a flip-snapshot/1 document, with what the standards read
- ``texts.json.gz``     the held text of each source a claim cites, by source id
- ``claim_pages.json``  claim frontmatter the snapshot omits (``absence``)
- ``story.json``        the notebook's stringer story records, if any
- ``events.json``       flip's write events: who set a status or a grade

    uv run python backend/tests/standards/make_fixtures.py
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from pathlib import Path

from stringer.logic.standards import derive_grade

OUT = Path(__file__).parent / "fixtures"
AGENT = "agent:codex"
PERSON = "human:reporter"

FERRY = "ferry-cancellations"
FARES = "ferry-fares"
CLINIC = "clinic-visits-and-income"
HOURS = "library-opening-hours"
TOOLS = "transcription-tools"
SCHOOL = "school-budget-options"


def source(sid, url, *, day, independence="self-reported", basis="official-record", method="Read the document", title=None, base=None,
           n=None, vintage=None, fidelity="text-only", notes="", kind="web", status="captured", graded=True, read=(AGENT,)):
    support = {"basis": basis, "method": method}
    support.update({k: v for k, v in (("n", n), ("vintage", vintage), ("base_defined", base)) if v is not None})
    s = {
        "id": sid, "title": title or re.sub(r"^https?://", "", url).rstrip("/"), "description": "web source", "kind": kind, "url": url,
        "local": f"sources/raw/{sid}/capture.html", "status": status, "grade": "?", "grade_reason": "", "capture_fidelity": fidelity,
        "independence": independence if graded else None, "freshness": "fresh" if graded else None, "support": support if graded else None,
        "notes": notes, "path": f"references/{sid.lower()}.md", "by": AGENT, "at": f"{day}T09:00:00Z",
        "custody": {"ts": f"{day}T09:00:00Z", "sha256": hashlib.sha256(f"{sid} {url}".encode()).hexdigest(), "bytes": 4096, "tool": "builtin:http",
                    "strategy": "http-get" if graded else "record-only", "status": "success" if graded else None, "mime": "text/html" if graded else None},
        "text": None, "cited_by": [], "read_by": [{"actor": a, "ts": f"{day}T09:05:00Z"} for a in read] if graded else [],
    }
    s["grade"] = derive_grade(s)
    return s


def claim(cid, text, sources, *, day, status="asserted", load_bearing=False, value=None, notes=None, verified=(), independent=0, exposure="bent"):
    slug = "-".join(re.findall(r"[a-z0-9]+", text.lower())[:8])
    return {
        "id": cid, "text": text, "summary": text if len(text) <= 160 else text[:159].rstrip() + "…", "status": status, "load_bearing": load_bearing,
        "sources": list(sources), "about": [], "citations": [{"ref": s, "role": "evidence"} for s in sources], "corroboration": independent,
        "exposure": exposure, "value": value, "unit": None, "notes": notes, "stances": [], "rivals": [], "tests": [], "verified": list(verified),
        "derives_from": [], "path": f"claims/{slug}.md", "by": AGENT, "at": f"{day}T10:00:00Z",
    }


def question(qid, text, *, day, status="open", notes=(), answer=None, reopen_when=()):
    return {"id": qid, "text": text, "reporting": [], "status": status, "status_note": None, "closed_reason": None,
            "answered_at": f"{day}T12:00:00Z" if answer else None, "path": f"questions/{qid.lower()}.md", "by": PERSON, "at": f"{day}T08:00:00Z",
            "review_by": None, "reopen_when": list(reopen_when), "resolves_via": [], "formulations": [],
            "evidence": [{"anchor": hashlib.sha256(t.encode()).hexdigest()[:24], "date": day, "text": t, "answers": None, "zero_yield": None, "sources": list(refs)}
                         for t, refs in notes],
            "answer": answer, "answer_revisions": []}


def notebook(slug, title, kind, *, day, sources=(), claims=(), questions=(), texts=None, pages=None, story=None, events=(), passed=(), leads=(), uid=None):
    texts = texts or {}
    sources, claims = list(sources), list(claims)
    for s in sources:
        s["cited_by"] = [c["id"] for c in claims if s["id"] in c["sources"]]
        if s["id"] in texts:
            s["text"] = f"sources/text/{s['id']}.txt"
    grades = [{"ts": s["at"], "actor": AGENT, "op": "source.grade", "id": s["id"], "to": s["grade"], "from": "?"} for s in sources if s["grade"] != "?"]
    snap = {
        "schema": "flip-snapshot/1", "generated": f"{day}T18:00:00Z", "root": f"<desk>/{slug}",
        "notebook": {"slug": slug, "uid": uid or "nb-" + hashlib.sha256(slug.encode()).hexdigest()[:8], "title": title, "kind": kind, "status": "active",
                     "created": day, "updated": day, "visibility": "internal", "workflow": None, "idle_days": 0, "draft_versions": [], "question_plan": None},
        "sources": sources, "claims": claims, "questions": list(questions), "decisions": [], "commissions": [], "passed": list(passed), "leads": list(leads),
    }
    return {"snapshot": snap, "texts": texts, "claim_pages": pages or {}, "story": story or {}, "events": [*grades, *events]}


# ---- the ferries: load-bearing claims, sources only a person can let stand, an absence ------------


def ferry():
    d = "2026-08-13"
    release = "https://www.quayside-research.example/releases/{}-passenger-crossing-study"
    survey = {"independence": "independent", "basis": "survey", "base": True}
    record = {"independence": "independent", "basis": "official-record", "base": True}
    sources = [
        source("A4", release.format(2025), day=d, title="2025 Passenger Crossing Study | Quayside Research", n="6,120 regular passengers",
               method="passenger panel survey; a non-boarding trip is one to the pier that ended without boarding", vintage="2025-06", **survey),
        source("A14", "https://ports.westmark.example/trends/quarterly", day=d, independence="independent", basis="platform-data", base=True,
               n="every scheduled sailing in the port register", method="port register rollup, quarterly", vintage="2024-06"),
        source("A15", "https://ports.westmark.example/data/sailings", day=d, independence="independent", basis="platform-data", base=True,
               n="scheduled sailings, 2010 to 2023", method="port register annual count", vintage="2023"),
        source("A16", "https://law.westmark.example/title-12/section-88", day=d, method="current text of the ferry service rule", vintage="2026-08", **record),
        source("A21", "https://library.ports-laboratory.example/reports/71", day=d, independence="independent", basis="synthesis", base=True,
               n="41-page literature review", method="Ports Laboratory synthesis of surveys and pier counts", vintage="2024-08"),
        source("A22", "https://www.dockaid.example/2025-reliability-report", day=d, independence="independent", basis="measured", base=False,
               n="not stated on the page", method="operator telemetry, headline figures only", vintage="2025"),
        source("A24", "https://crossings.westmark.example/data", day=d, method="crossings office programme page", vintage="2026-08", **record),
        source("A27", "https://quayside-weekly.example/2026-crossing-study", day=d, independence="derivative", basis="survey", base=True,
               method="trade-press write-up of the 2026 study", vintage="2026-08"),
        source("A30", release.format(2024), day=d, title="2024 Passenger Crossing Study | Quayside Research", n="7,480 regular passengers",
               method="passenger panel survey", vintage="2024-06", fidelity="unknown", **survey),
        source("A31", release.format(2023), day=d, title="2023 Passenger Crossing Study | Quayside Research", n="11,300 regular passengers",
               method="passenger panel survey", vintage="2023-06", fidelity="unknown", **survey),
        source("P1", "https://preprints.example/abs/2203.0088", day=d, kind="paper", independence="independent", basis="measured", base=True, fidelity="faithful",
               n="640 sailings from all 58 open piers of the Outer Sound", method="observers at the pier: a sailing counted if it left within ten minutes", vintage="2022-03"),
    ]
    claims = [
        claim("C1", "Quayside Research's non-boarding rate — the share of regular passengers who went to a pier and did not board — fell from 22% (2023) to 18% (2024) to 13% (2025), the series' three-year low.",
              ["A4", "A21", "A30", "A31"], day=d, status="verified", load_bearing=True, value="22→18→13", independent=4,
              notes="Same survey each year, but reported by passengers, and the sample shrank. The 2023 figure is also quoted in the Ports Laboratory review.",
              verified=[{"by": "agent:claude", "at": f"{d}T12:53:06Z", "method": "adversarial", "against": ["A4", "A21"], "note": "The question and the definition are the same in all three years."}]),
        claim("C2", "The measured 2022 baseline for sailings was poor: 73.4% of 640 Outer Sound sailings left within ten minutes of schedule, against operators' self-reported 95-98% punctuality.",
              ["A21", "P1"], day=d, status="verified", load_bearing=True, value="73.4", independent=2,
              verified=[{"by": "agent:claude", "at": f"{d}T12:58:46Z", "method": "independent-sources", "against": ["P1", "A21"], "note": "The field study and the review give the same figure."}]),
        claim("C3", "Subsidised piers are required to average greater than 97% annual availability per berth (12 WSC 88.116(b)), with exclusions for weather closures.",
              ["A16", "A21"], day=d, status="verified", load_bearing=True, value=">97", independent=2,
              verified=[{"by": "agent:claude", "at": f"{d}T12:52:56Z", "method": "independent-sources", "against": ["A16", "A21"], "note": "The rule and the review agree on the threshold."}]),
        claim("C4", "Scheduled public sailings grew from 21,480 (2022) to 24,905 (2023), with quarterly growth of 4-7% continuing through the second quarter of 2024.",
              ["A15", "A14"], day=d, value="24905", independent=2),
        claim("C5", "DockAid's 2025 reliability report states that 71% of attempted crossings succeed and that 35% of cancellations happen at berths that appear open.",
              ["A22"], day=d, value="71", independent=1, notes="Headline figures only; the denominator is not defined on the page."),
        claim("C6", "No public, regional dataset of measured sailing punctuality exists as of August 2026: the availability returns required by 12 WSC 88.112 go to a portal open only to operators.",
              ["A24"], day=d, load_bearing=True, independent=1),
    ]
    texts = {
        "A4": "2025 Passenger Crossing Study\nPort Alder: 13 August 2025\nNon-boarding is down for the second year. In 2025, 13% of regular passengers went to a pier and did not board, "
              "from 18% in 2024 and 22% in 2023, the lowest rate in three years.\nA non-boarding trip is one to the pier that ended without boarding.\n"
              "The study is based on responses from 6,120 regular passengers and was fielded from January to June 2025.\n",
        "A14": "Quarterly trends\nThe register lists scheduled sailings at every public pier.\nSecond quarter 2024: 26,310 sailings on an annual basis, up 4% on the quarter.\n"
               "First quarter 2024: up 7% on the quarter.\nFourth quarter 2023: up 5% on the quarter.\n",
        "A15": "Scheduled sailings by year\nYear Sailings\n2020 17,902\n2021 19,655\n2022 21,480\n2023 24,905\nSource: port register, annual count.\n",
        "A16": "Title 12 WSC, chapter 88\nSection 88.116 Availability\n(b) Minimum availability. Each berth at a subsidised pier must average greater than 97% annual availability.\n"
               "(c) Closures ordered for weather are excluded from the calculation.\nSection 88.112 Returns. Operators submit availability returns each quarter.\n",
        "A21": "Reliability of passenger ferries: a review\nPorts Laboratory, August 2024\nQuayside Research (2023) found that 22% of regular passengers had gone to a pier and not boarded.\n"
               "A field study of the Outer Sound found that 73.4% of 640 sailings left within ten minutes of schedule, while operators self-reported 95-98% punctuality.\n"
               "Berths at subsidised piers must average greater than 97% annual availability.\n",
        "A22": "2025 Reliability Report\n71% of attempted crossings succeed.\n35% of cancellations happen at berths that appear open.\nDownload the full report by filling in the form.\n",
        "A24": "Crossings data\nOperators submit their quarterly availability returns through the returns portal. Access to the portal is limited to operators.\n",
        "A30": "2024 Passenger Crossing Study\nPort Alder: 14 August 2024\nIn 2024, 18% of regular passengers did not board, from 22% a year earlier.\n",
        "A31": "2023 Passenger Crossing Study\nPort Alder: 16 August 2023\nIn 2023, 22% of regular passengers did not board.\n",
        "P1": "Punctuality of open public ferries in the Outer Sound\nEvery open pier (n = 58) was visited between February 12, 2022\nand March 7, 2022.\n"
              "Of 640 scheduled sailings, 73.4% left within ten minutes of schedule.\n",
    }
    answer = "Yes, on the measure passengers report: the non-boarding rate fell from 22% to 13% between 2023 and 2025 [C1], while sailings grew [C4]. Measured punctuality has only a 2022 baseline [C2] and no public series since [C6]."
    return notebook(FERRY, "Are the ferries getting more reliable?", "pursuit", day=d, sources=sources, claims=claims, texts=texts, pages={
        "C6": {"absence": {"surfaces": ["crossings.westmark.example (data pages)", "ports.westmark.example (register and trends)", "general web search, queries recorded on Q1"], "scope": "named_surfaces"}}},
        questions=[
            question("Q1", "Did the share of passengers who miss a crossing measurably fall between 2023 and 2026?", day=d, status="answered", answer=answer,
                     notes=[("The 2025 study gives 13%, from 18% and 22%; one survey, one definition.", ["A4", "A30", "A31"]),
                            ("The review holds the 2022 field figure, 73.4% of 640 sailings, against self-reported 95-98%.", ["A21", "P1"])],
                     reopen_when=["The 2026 study becomes readable at its publisher"]),
            question("Q2", "Does the 2026 study change the picture?", day=d, notes=[("Only a trade-press write-up is held; the study itself is not.", ["A27"])]),
        ],
        passed=[{"ts": f"{d}T12:47:30Z", "text": "Trade-press coverage of the crossing studies as evidence", "reason": "It restates the publisher's release and adds no data.", "url": None, "actor": "agent:claude"}])


def fares():
    d = "2026-08-14"
    return notebook(FARES, "Which ferry fares rose fastest in 2026?", "pursuit", day=d,
                    sources=[source("A2", "https://ports.westmark.example/fares", day=d, independence="independent", base=False)],
                    questions=[question("Q1", "Which ferry fares rose fastest in 2026?", day=d)])


def hours():
    d = "2026-08-15"
    return notebook(HOURS, "What does research say about longer library opening hours?", "lit-review", day=d,
                    questions=[question("Q1", "Do longer library opening hours raise visits?", day=d)])


# ---- the clinics: computed numbers with no derivation, a figure the extraction dropped ----------------


def clinic():
    d = "2026-11-18"
    held = "https://data.westmark.example/{}"
    data = {"kind": "dataset", "independence": "independent", "base": True}
    sources = [
        source("A1", "https://health.westmark.example/survey/methods", day=d, method="survey office's own methods page"),
        source("A2", "https://health.westmark.example/survey", day=d, method="landing page"),
        source("A18", "https://directory.example/areas", day=d, basis="synthesis", independence="independent", base=False, method="secondary directory of area names"),
        *[source(f"F{i}", held.format(name), day=d, basis=basis, method=method, vintage="2025", **data) for i, name, basis, method in (
            (2, "clinic-visits.json", "measured", "survey office estimates by area"), (12, "income.csv", "survey", "household income survey"),
            (13, "age.csv", "survey", "age profile by area"), (14, "cohort.csv", "synthesis", "joined table built in this notebook"),
            (15, "model.json", "synthesis", "fitted model built in this notebook"), (16, "traffic.csv", "measured", "road traffic by area"),
            (19, "crosswalk.csv", "synthesis", "area crosswalk built in this notebook"), (20, "screen.csv", "synthesis", "screening table built in this notebook"),
            (22, "method.json", "synthesis", "method note built in this notebook"))],
        source("F28", "https://journal.example/2007/roadside", day=d, kind="paper", independence="independent", basis="measured", base=True, method="abstract of the primary study"),
    ]
    claims = [
        claim("C1", "The Westmark health survey office documents that it uses a regression model for clinic-visit estimates by area, with models that may include district poverty as well as age.", ["A1"], day=d),
        claim("C2", "The captured clinic-visit slice for areas 00400 through 00899 contains 9640 records across 241 areas and 40 measures.", ["F2"], day=d, notes="Descriptive audit of the held file."),
        claim("C3", "In the 212-area cohort, income has little monotonic association with road traffic: Spearman -0.041 for daily vehicles and +0.083 for heavy vehicles.", ["F20", "F19", "F12", "F16"], day=d, independent=3,
              notes="Computed exploratory association; not proof of no relationship."),
        claim("C4", "Under the stated screening rule, areas 00417 and 00410 combine top-quartile traffic with positive visit residuals; visit rates are 9.4% and 9.5%, about 1.12 and 1.05 percentage points above the model.",
              ["F20", "F14", "F19", "F2"], day=d, independent=4, notes="Rankings exploratory; computed from the joined table."),
        claim("C5", "Among well-off areas, 00430, 00411 and 00402 lead the traffic residuals; their traffic estimates are at the 99.2nd, 98.7th and 98.1st percentiles of the cohort.", ["F20", "F19", "F16"], day=d, independent=3,
              notes="Computed percentiles of included areas."),
        claim("C6", "Area 00432 has a modeled visit prevalence of 10.8%, about 3.41 percentage points above the primary fit; the residual remains positive across six model specifications.", ["F20", "F14", "F2"], day=d, independent=4,
              notes="Computed point estimates and model residuals."),
        claim("C7", "The captured area directory labels 00417 North Alder, 00410 Fenwick, 00432 Calder Heights and 00430 Porthaven.", ["A18"], day=d, notes="Labels from a secondary directory."),
        claim("C8", "Under the lower-income screen, areas 00406 and 00407 fall below income-and-age predictions in all 12 model specifications, with a mean standardized residual of -1.37.", ["F2", "F12", "F13"], day=d, independent=2,
              notes="Computed ranking; not a validated index."),
        claim("C9", "The captured traffic file lists daily vehicles for each area and leaves 3 areas blank.", ["F16"], day=d),
        claim("C10", "The captured income file reports a median household income of 141350 in North Alder and 126905 in Fenwick.", ["F12"], day=d),
        claim("C11", "This notebook analysis has not estimated traffic-visits associations: the visit models use income and age, and the traffic models compare vehicles with income.", ["F15", "F22"], day=d,
              notes="Method clarification."),
        claim("C12", "The captured roadside study abstract describes a crossover trial of 60 adults, in which walking beside a busy road produced a greater short-term fall in lung function than walking in a park.", ["F28"], day=d, independent=1),
    ]
    texts = {
        "A1": "How the estimates are made\nThe survey office uses a regression model for clinic-visit estimates by area. Models may include district poverty as well as age and sex.\n",
        "A18": "Area directory\nName District\nNorth Alder Dunmore\nFenwick Dunmore\nCalder Heights Calder\nPorthaven Westhaven\n",  # the extraction dropped the code column
    }
    q = "Which areas depart furthest from the link between household income and clinic visits, and are they exposed to heavy traffic?"
    return notebook(CLINIC, q, "data-investigation", day=d, sources=sources, claims=claims, texts=texts, questions=[
        question("Q1", q, day=d, notes=[("The slice holds 9640 records across 241 areas.", ["F2"]), ("Income barely tracks traffic: Spearman -0.041.", ["F20", "F16"])])],
        leads=[{"url": "https://health.westmark.example/map", "title": "Survey map", "snippet": "An interactive map of the estimates.", "query": "westmark clinic visits by area",
                "note": None, "ts": f"{d}T03:04:02Z", "actor": AGENT, "state": "open", "source_id": None, "reason": None}])


# ---- the tools: claims about product pages, where matching a figure is not carrying the claim ----------


def tools():
    d = "2026-11-19"
    sources = [
        source("A3", "https://github.com/example-lab/larkspur", day=d),
        source("A4", "https://github.com/example-audio/wren", day=d),
        source("A5", "https://github.com/example-runtime/teasel", day=d),
        source("A6", "https://www.fernmachines.example/desk-mini/specs", day=d),
        source("A7", "https://huggingface.co/example-community/sorrel-4b-4bit", day=d),
        source("A8", "https://github.com/example-audio/wren/blob/main/docs/server.md", day=d),
        source("A9", "https://huggingface.co/example-speech/plover-0.6b", day=d, basis="measured"),
        source("A10", "https://github.com/example-bench/audio/blob/main/results.md", day=d, basis="measured"),
        source("A11", "https://huggingface.co/example-dev/dunlin-local", day=d, basis="measured"),
    ]
    claims = [
        claim("C1", "The Larkspur project documents a desktop implementation with 4-bit and 8-bit weights, reports testing on a laptop, and recommends the web page for echo cancellation.", ["A3"], day=d),
        claim("C2", "Wren documents speech recognition and synthesis interfaces, streaming examples, quantization, and small-model candidates including Plover 0.6B and Dunlin 82M; this does not establish end-to-end conversational performance.", ["A4"], day=d),
        claim("C3", "Fern Machines lists a Desk Mini configuration with 16GB unified memory in its technical specifications.", ["A6"], day=d),
        claim("C4", "A published 4-bit conversion of Sorrel 4B has documented loading and chat-server instructions.", ["A7", "A5"], day=d),
        claim("C5", "Wren documents HTTP speech and transcription interfaces and realtime transcription sockets, but its documented realtime protocol is not a complete audio-response interface.", ["A8"], day=d),
        claim("C6", "The Plover developer reports an average English word error rate of 6.52% across eight named benchmark datasets in its model-card table, rising to 11.87% under its noise condition; these are the developer's own results.", ["A9"], day=d),
        claim("C7", "The Dunlin developer reports a warm median synthesis time of 174 ms versus 1561 ms for its pinned baseline on a 15-second clip, with peak memory 251 MB versus 794 MB; this is not end-to-end voice latency.", ["A11"], day=d),
    ]
    texts = {
        "A3": "Larkspur\nThe desktop version runs with 4-bit and 8-bit weights. We tested it on a laptop.\nUse the web page if you need echo cancellation.\n",
        "A4": "Wren\nInstall:\npip install wren\nwren.transcribe --model example-speech/plover-0.6b --audio in.wav\nwren.generate --model example-dev/dunlin-82m --text hello --stream\nQuantize a model with wren.convert.\n",
        "A5": "Teasel\nLoad a model with load(path) and start a chat server with teasel.server.\n",
        "A6": "Desk Mini technical specifications\nMemory\n16GB unified memory\nConfigurable to 24GB or 32GB\n",
        "A7": "sorrel-4b-4bit\nConverted from sorrel-4b. Load it with teasel.\n",
        "A8": "Server\nPOST /v1/audio/speech\nPOST /v1/audio/transcriptions\nGET /v1/realtime (transcription)\nRequests run one at a time.\n",
        "A9": "Plover 0.6B\nResults, word error rate (%)\nAverage 6.52\nNoise, 0 dB 11.87\n",
        "A11": "Dunlin, local build\nclip pipeline baseline pipeline_mb baseline_mb\n15s 174 1561 251 794\n",
    }
    q = "What is the best way to run speech transcription on a small desktop computer?"
    ruled = [{"ts": f"{d}T11:00:00Z", "actor": AGENT, "op": "claim.cite", "id": "C4"}]
    return notebook(TOOLS, q, "pursuit", day=d, sources=sources, claims=claims, texts=texts, events=ruled, questions=[question("Q1", q, day=d)])


# ---- the school budget: claims about documents, prepared passages, a person's ruling --------------------

BUDGET = """User Friendly Budget Summary
North Alder-Fenwick School District
Generated on May 12, 2026
This summary is produced by the budget software from the figures the district entered. It is a plan and not a statement of actual results.
Enrollment
Category October 15, 2024 Actual October 15, 2025 Actual October 15, 2026 Estimated
Pupils on roll, full time 2,411 2,436 2,452
Pupils on roll, shared time 14 12 12
Pupils sent to other districts 61 58 57
Pupils received 9 11 11
Advertised Revenues
Budget Category Account 2024-25 Actual 2025-26 Revised 2026-27 Anticipated
Budgeted Fund Balance-Operating Budget 10-303 0 3,918,250 3,207,415
Local Tax Levy-Base Budget 10-1210 40,736,915 42,305,480 44,118,230
Tuition 10-1300 212,440 205,000 208,000
Rents and Royalties 10-1910 88,125 90,000 92,500
Unrestricted Miscellaneous Revenues 10-1XXX 455,310 402,000 410,000
Categorical Special Education Aid 10-3132 2,604,115 2,711,905 2,874,330
Categorical Security Aid 10-3177 188,340 196,475 202,120
Categorical Transportation Aid 10-3121 310,220 317,000 342,455
Advertised Appropriations
Budget Category Account 2024-25 Actual 2025-26 Revised 2026-27 Appropriations
Regular Programs-Instruction 11-1XX-100-XXX 15,120,445 16,004,210 15,980,330
Special Education-Instruction 11-2XX-100-XXX 5,310,870 5,702,115 5,644,980
School-Sponsored Activities 11-401-100-XXX 402,115 415,330 398,200
Undistributed Expenditures-Health Services 11-000-213-XXX 610,240 645,820 640,115
Undistributed Expenditures-Student Transportation 11-000-270-XXX 2,240,335 2,402,610 2,388,940
Personal Services-Employee Benefits 11-XXX-XXX-2XX 5,733,120 6,914,330 8,702,615
Capital Outlay 12-XXX-XXX-XXX 512,330 640,500 390,000
General Fund Grand Total 48,212,660 51,377,940 52,604,185
Advertised Recapitulation of Balances
Audited Balance 06/30/2024 Audited Balance 06/30/2025 Estimated Balance
06/30/2026 Estimated Balance 06/30/2027 Unrestricted General Operating Budget 1,902,310 2,655,490 2,416,870 1,138,245
Legal Reserve 4,310,225 3,960,180 1,874,560 0
Capital Reserve 1,204,115 1,310,440 905,220 905,220
Maintenance Reserve 402,335 415,110 415,110 300,000
Emergency Reserve 250,000 250,000 250,000 250,000
Advertised Per Pupil Cost Calculations
Category 2024-25 Actual 2025-26 Revised 2026-27 Proposed
Total Budgetary Comparative Per Pupil Cost 18,440 19,205 19,612
Total Classroom Instruction 11,020 11,480 11,515
Support Services 2,910 3,040 3,105
Administrative Costs 1,745 1,802 1,811
Operations and Maintenance of Plant 1,990 2,066 2,104
"""

MINUTES = """A Special Meeting of the Board of Education of North Alder-Fenwick
The meeting was held in the District Meeting Room and on the public
conference platform on May 5, 2026. Board President Lindqvist called the meeting to order at 6:30 p.m.
Present: Board Member Pryce, Board President Lindqvist, Board Member Osei
4964A. WHEREAS, the North Alder Fenwick Board of Education adopted a TENTATIVE budget on March 17, 2026, and submitted it to the Executive Regional Superintendent of Schools for approval, and
WHEREAS, the TENTATIVE budget was approved by the Executive Regional Superintendent of Schools on April 9, 2026
the Board of Education hereby adopts the following FINAL Budget
for SY2026-2027:

                  Revised           Less: Anticipated
                  Proposed Budget   Revenues          Tax Levy
 General Fund     $52,604,185       $8,485,955        $44,118,230
 Special Revenue  $4,105,320        $4,105,320        $0
 Debt Service     $3,987,450        $884,675          $3,102,775

 Total            $60,696,955       $13,475,950       $47,221,005

BE IT RESOLVED that the Board approves and authorizes the application to increase the General Fund tax levy by $12,480 for an enrollment adjustment and by $1,644,310 for a health care cost adjustment.
Motion carried, seven in favor and zero opposed.
"""

RESOLUTION = """Finance resolutions 4964 A and B
WHEREAS, the North Alder Fenwick Board of Education adopted a TENTATIVE budget on March 17, 2026, and submitted it to the Executive Regional Superintendent of Schools for approval, and
      General Fund        $52,690,500            $8,480,915               $44,209,585
WHEREAS, the TENTATIVE budget was approved by the Executive Regional Superintendent of Schools on April 9, 2026, and
WHEREAS, the TENTATIVE budget was advertised in the legal section of the Fenwick Courier on April 23, 2026, and
WHEREAS, the TENTATIVE budget was presented to the public at a hearing on May 5, 2026,
NOW, THEREFORE, BE IT RESOLVED that in consideration of the above, the Board of
Education hereby adopts the following FINAL Budget for SY2026-2027:

                         Revised                Less: Anticipated
                         Proposed Budget        Revenues                 Tax Levy
      General Fund       $52,604,185            $8,485,955               $44,118,230
      Special Revenue    $4,105,320             $4,105,320               $0
      Debt Service       $3,987,450             $884,675                 $3,102,775

      Total              $60,696,955            $13,475,950              $47,221,005

BE IT RESOLVED that the Board approves and authorizes the application to increase the General Fund tax levy for the 2026-2027 school year by $12,480 for an enrollment adjustment and by $1,644,310 for a health care cost adjustment.
"""

LEVY_BOARD = ("The Board of Levy Review for North Alder & Fenwick is a governing entity that approves the school budget's tax levy. It is comprised of three (3) members from the "
              "Governing Body of North Alder Village, three (3) members of the Township Committee of Fenwick, and two (2) members from the North Alder & Fenwick Board of Education.")
OPTIONS = ("Most of the options would need a change in the law to be permanent. The report identifies four changes: measures of local wealth averaged over several years, special education aid "
           "that follows actual enrollment, limits on how far aid can rise or fall in one year, and flexibility for districts to exceed the levy limit. The report sets out options and does not recommend one.")
CAP = ("Levy growth. The base is 2% growth on the prior year's levy, plus eligible statutory adjustments for enrollment, health care costs and pension costs. A district that levies less than it may "
       "can bank the unused amount, and qualifying banked cap may be carried for any of the next three succeeding budget years. Guidance and worksheets for FY27 set out the amounts each district may use.")
LEGAL = ("Legal Reserve. General fund surplus that is legally restricted is reported on this line. It includes audited excess surplus and restricted appropriations that were unspent at the end of the "
         "year. The label does not identify a reserve for litigation.")
SURPLUS_1 = "$1,874,560 has been restricted as excess surplus and will be designated for 2026-27 expenditures; and the remaining $914,205 is reported as unassigned."
SURPLUS_2 = ("School districts must reserve general fund balance for future tax relief when it exceeds 2% of the prior year's spending. The audited excess at June 30, 2025 is $3,960,180, of which "
             "$1,874,560 is the restricted surplus that must be appropriated in the 2026-2027 budget.")
RECAP_1 = "- Facilities: emergency HVAC work was completed after the two-day closure of Fenwick High School (FHS)."
RECAP_2 = ("- Transportation: the board continued its review of transportation costs across the district.\n- Energy: under the energy savings program, the board approved a solar power purchase agreement.")
RECAP_3 = "- Labor: the board formed its negotiations committee and began preparations for union contract negotiations."


def school():
    d = "2026-11-18"
    nafsd = "https://www.nafsd.example/{}"
    minutes = "https://minutes.nafsd.example/files/{}"
    state = {"independence": "independent", "base": True}
    sources = [
        source("A1", nafsd.format("budget"), day=d),
        source("A4", "https://education.westmark.example/aid/fy2027", day=d, method="state aid table by district", **state),
        source("A8", "https://www.nwsba.example/school-finance-101", day=d, status="recorded", fidelity="thin", graded=False),
        source("A9", nafsd.format("files/user-friendly-budget-2026-27.pdf"), day=d, method="District budget summary generated May 12 2026", read=(AGENT, PERSON)),
        source("A10", "https://education.westmark.example/reports/funding-options", day=d, method="state policy report", **state),
        source("A20", nafsd.format("board/recap-october-2026"), day=d),
        source("A24", nafsd.format("board/levy-review"), day=d),
        source("A25", nafsd.format("benefits/2027"), day=d),
        source("A26", "https://education.westmark.example/budget/manual-fy27", day=d, method="state budget manual", **state),
        source("A32", "https://audits.westmark.example/nafsd-2025", day=d, method="audited financial report", **state),
        source("A36", minutes.format("2026-05-05-special-meeting.pdf"), day=d, method="Minutes of the May 5 meeting"),
        source("A39", minutes.format("4964-finance.pdf"), day=d, method="Finance resolutions of the May 5 meeting"),
        *[source(f"A{i}", nafsd.format(f"archive/{i}"), day=d) for i in (40, 41)],
    ]
    claims = [
        claim("C1", "NWDOE FY2027 district aid table lists North Alder-Fenwick aid of $3,418,905 versus $3,225,380 in FY2026, an increase of $193,525 (6.00%); the table excludes debt service aid.", ["A4"], day=d, status="verified", independent=1),
        claim("C2", "NAFSD published May 12 2026 user friendly budget lists FY2026-27 proposed general fund spending of $52,604,185, a $44,118,230 operating tax levy and $3,207,415 of budgeted operating fund balance.", ["A9"], day=d),
        claim("C3", "NAFSD May 12 2026 budget projects unrestricted general operating balance falling from $2,416,870 on June 30 2026 to $1,138,245 on June 30 2027, and the line labeled Legal Reserve falling from $1,874,560 to zero; these are estimates, not audited outcomes.", ["A9"], day=d),
        claim("C4", "NAFSD published FY27 plan raises employee benefits from $6,914,330 in the FY26 revised budget to $8,702,615, while total operating spending rises from $51,377,940 to $52,604,185.", ["A9"], day=d),
        claim("C5", "NWDOE policy report identifies changes to wealth measures, actual special education enrollment, annual aid limits and levy flexibility as options generally requiring a change in the law; the report is a menu rather than evidence of enactment.", ["A10"], day=d, independent=1),
        claim("C6", "NWDOE FY27 guidance allows a 2% levy growth base plus eligible statutory adjustments and qualifying unused banked cap carried for three succeeding budget years; district-specific amounts require worksheets and approval.", ["A26"], day=d, independent=1),
        claim("C7", "NAFSD says its Board of Levy Review approves the school budget tax levy and comprises three representatives from each municipality and two Board of Education members.", ["A24"], day=d),
        claim("C8", "NAFSD announces a plan-year 2027 transition to a new medical plan and a new prescription plan; the captured overview does not quantify savings.", ["A25"], day=d),
        claim("C9", "NAFSD October 2026 board recap reports emergency HVAC work after a two-day FHS closure, a solar power purchase agreement under its energy savings program, transportation-cost review and preparations for union negotiations.", ["A20"], day=d),
        claim("C10", "NWDOE FY27 manual defines Legal Reserve as legally restricted general fund surplus, including audited excess surplus or unspent restricted appropriations; the label does not by itself identify a litigation reserve.", ["A26"], day=d, independent=1),
        claim("C11", "NAFSD Board of Education adopted its final FY2026-27 budget on May 5 2026 by a seven-to-zero vote: general fund $52,604,185, special revenue $4,105,320 and debt service $3,987,450; combined appropriations $60,696,955.", ["A36", "A39"], day=d),
        claim("C12", "The May 5 FY27 adoption resolution sets general fund tax levy at $44,118,230 and debt service tax levy at $3,102,775, totaling $47,221,005; it authorizes applications for a $12,480 enrollment adjustment and $1,644,310 health care cost adjustment.", ["A36", "A39"], day=d),
        claim("C13", "NAFSD FY2025 audited financial report identifies $1,874,560 as restricted excess surplus that must be appropriated for tax relief in the FY2026-27 budget, rather than discretionary litigation reserves.", ["A32"], day=d, independent=1),
        claim("C14", "Across all 30 general fund categories in NAFSD May 12 2026 user friendly budget, FY27 minus FY26 revised appropriations total +$1,226,245; employee benefits account for +$1,788,285, while all remaining categories net to -$562,040. These are budget comparisons, not realized savings.",
              ["A9"], day=d, notes="Computed from the account lines; both year totals reconcile."),
    ]
    texts = {
        "A4": "District aid, fiscal year 2027\nDistrict FY2026 FY2027 Change Percent\nNorth Alder-Fenwick 3,225,380 3,418,905 193,525 6.00\nThe table excludes debt service aid.\n",
        "A9": BUDGET, "A10": f"Options for school funding\n{OPTIONS}\n",
        "A20": f"Board recap, October 2026\n{RECAP_1}\n{RECAP_2}\n{RECAP_3}\nThe Board of Education will hold a public Board Retreat on Tuesday, November 17, 2026, at 6:30 p.m. in the "
               "District Meeting Room, 12 Quarry Lane, Fenwick, NW.\n",
        "A24": f"Board of Levy Review\n{LEVY_BOARD}\n",
        "A25": "Benefits for plan year 2027\nThe district is moving to a new medical plan and a new prescription plan. If you take no action you will be enrolled in the plan closest to the one you have.\n",
        "A26": f"Budget manual, FY27\n{CAP}\n{LEGAL}\n",
        "A32": f"Audited financial report, fiscal year 2025\n{SURPLUS_1}\n{SURPLUS_2}\n",
        "A36": MINUTES, "A39": RESOLUTION,
    }
    q = "What options does the North Alder Fenwick School District have for funding over the next couple of years, and what else must it plan for over the next three to five years?"
    ruled = [{"ts": f"{d}T03:17:44Z", "actor": PERSON, "op": "claim.status", "id": "C1", "to": "verified", "from": "asserted"}]
    # the uid seeds the audit sample; this one draws a claim as well as sources
    return notebook(SCHOOL, q, "research-review", day=d, uid="nb-school02", sources=sources, claims=claims, texts=texts, events=ruled, questions=[
        question("Q1", q, day=d, notes=[("The aid table lists $3,418,905, up 6%. One year's rise says nothing about the next.", ["A4"]), ("The budget summary was generated May 12 2026.", ["A9"])])])


def school_passages():
    """What an agent's prepare run records: each document claim re-cited as about its document,
    and the passages that carry it. Three do not carry all of what their claim says."""
    def adopted(text: str) -> str:
        return text[text.index("Education hereby adopts" if "Education hereby adopts" in text and "NOW, THEREFORE" in text else "the Board of Education hereby adopts"):text.index("cost adjustment.") + 16]
    pick = {
        "C2": [("A9", "Local Tax Levy-Base Budget 10-1210 40,736,915 42,305,480 44,118,230"), ("A9", "Budgeted Fund Balance-Operating Budget 10-303 0 3,918,250 3,207,415"),
               ("A9", "General Fund Grand Total 48,212,660 51,377,940 52,604,185")],
        "C4": [("A9", "Personal Services-Employee Benefits 11-XXX-XXX-2XX 5,733,120 6,914,330 8,702,615"), ("A9", "General Fund Grand Total 48,212,660 51,377,940 52,604,185")],
        "C3": [("A9", "06/30/2026 Estimated Balance 06/30/2027 Unrestricted General Operating Budget 1,902,310 2,655,490 2,416,870 1,138,245"), ("A9", "Legal Reserve 4,310,225 3,960,180 1,874,560 0")],
        "C5": [("A10", OPTIONS)], "C6": [("A26", CAP)], "C7": [("A24", LEVY_BOARD)],
        "C8": [("A25", "The district is moving to a new medical plan and a new prescription plan.")],
        "C9": [("A20", RECAP_1), ("A20", RECAP_2), ("A20", RECAP_3)], "C10": [("A26", LEGAL)],
        "C12": [("A36", adopted(MINUTES)), ("A39", adopted(RESOLUTION))], "C13": [("A32", SURPLUS_1), ("A32", SURPLUS_2)],
    }
    return {"recite": sorted(pick, key=lambda c: int(c[1:])),
            "passages": [{"claim": c, "source": s, "text": t, "by": AGENT} for c, rows in pick.items() for s, t in rows]}


def dump(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    for build in (ferry, fares, clinic, hours, tools, school):
        nb = build()
        d = OUT / nb["snapshot"]["notebook"]["slug"]
        d.mkdir(parents=True, exist_ok=True)
        for name in ("snapshot", "claim_pages", "story", "events"):
            dump(d / f"{name}.json", nb[name])
        # mtime=0 keeps the archive byte-identical across runs
        (d / "texts.json.gz").write_bytes(gzip.compress(json.dumps(nb["texts"], ensure_ascii=False, sort_keys=True).encode(), compresslevel=9, mtime=0))
    dump(OUT / SCHOOL / "prepare-passages.json", school_passages())


if __name__ == "__main__":
    main()
