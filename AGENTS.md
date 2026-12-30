# AGENTS.md — working on stringer

Stringer is a reporter's workbench over [flip](https://github.com/lavallee/flip) research
notebooks: a Python server (`backend/stringer/`, on `wheelhouse.Admin`, which is Starlette) and a
React 19 interface (`ui/`, Vite, Tailwind 4, the wheelhouse template's parts). How facts are
settled is in `docs/standards.md`.

## Rules

1. **flip is the record of evidence.** Sources, claims, questions, answers and drafts change only
   through the `flip` CLI (`flip.py`, `actions.py`). Never edit a flip page.
2. **Stringer's own records are plain files in two places** (`store.py`): `<desk>/.desk/` for the
   desk, `<notebook>/story/` for one pursuit. One feature owns each file and is its only writer.
   Journals are append-only; every change also appends a row to `story/journal.jsonl`
   (`story.story_journal(root)`).
3. **Every write names a hand**: a person (`human:<id>`), an agent (`agent:codex`), a tool
   (`tool:stringer-standard`, `tool:stringer-policy`) or, as the basis of a tool's step, a
   policy or standard with its version (`policy:research-in-scope@1`, `document.v1`). Use
   `ctx.actor`; never a module-level identity.
4. **Five ways an item is settled**, and the record says which: by standard (a written rule
   checked mechanically), by default (the agent goes ahead; it shows in a digest and can be
   undone), by sample (a person audits a random share), by exception (a short ranked queue),
   by a person, always. Always a person's, built as buttons and never automation: what to
   pursue, contacting anyone, adverse claims about identifiable people, the claims a piece
   leads with, rights to republish, sign-off, publishing, and the standards themselves.
   Deterministic checks establish; model judgment only routes to a person.
5. **Nothing is invented.** A view computed from the notebook says what it could not determine.
6. **This repository is public.** No private names, hosts or paths, and no real reporting material,
   in code, tests, comments or docs. Other services are reached through configured commands.

## A backend feature

A feature adds files; it changes shared files only to register itself. `features/<name>.py`
is discovered (no list to edit) and may define:

- `register(admin, services)`: its reads (`@admin.read("/nb/{slug}/<name>…")`) and commands
  (`@admin.command("<name>-<verb>")`, the notebook named as `slug` in the body). Every command
  needs some role already (`authz.guard_commands`); an editor's act calls
  `authz.need(services.person(ctx), "editor")`. `services.open_hub(admin, slug)` gives the
  notebook's hub: `hub.root`, `await hub.ensure()`, `hub.snap` (the flip snapshot), `hub.poke()`.
  Writes take `async with hub.lock:`. Anything over a second is a job:
  `return services.jobs.start(name, work, slug=, by=ctx.actor)` (`jobs.py`); pure CPU work goes
  through `asyncio.to_thread`.
- `picture(root, snap) -> dict`: its part of the live picture, under `story[<name>]`; small and
  cheap, as it is rebuilt on every change.
- `desk(ctx, services) -> dict`: its part of `GET /api/desk`, under `features[<name>]`.
- Startup and shutdown: `@admin.on_startup` / `@admin.on_shutdown` inside `register`.
- After each revision: append an async callback to `services.hubs.after_revision`; it should
  only schedule work. `services.hubs.also_changed["story/<name>"]` names reads that change with it.

Pure rules go in `logic/<name>.py` with tests in `backend/tests/logic/`. Most
modules there are held to recorded cases (`logic/README.md`): change a rule and its cases together.

## A screen

A notebook screen is `ui/src/screens/<id>.tsx`, named for its id in `ui/src/workbench/routes.ts`
(which gives its label, group and what it reads). It exports a `…Screen` component and may export
`…ReaderActions` (what it adds to the reader for an item of its kind); both are found, not
listed. Its parts go in `ui/src/screens/<id>/`, pure logic beside them with tests in `ui/tests/`.
`useWorkbench()` gives `{slug, live, open, statusOf, known}`; ids are shown with `Ref`/`Refs` and
hands with `By` (`ui/src/workbench/evidence.tsx`). `ui/src/components/` and `ui/src/lib/` are
the template's shared parts: change them upstream, not here.

## File drops

The agent records passages, derivations, events and the cast by appending JSON lines to
`story/proposals/{passages,derivations,chronology,cast}.jsonl`. After each revision the owning
feature reads the new complete lines from its stored offset, checks each against the held copy
(a derivation is run and must reproduce the claim's number), records what passes as the agent's,
and journals each refusal (`passage.refused`, `derivation.refused`, `event.refused`,
`cast.refused`, `relationship.refused`) with what it found instead. The agent reads and corrects
those. The protocol is described once to the agent, in `agent/prompts.py` (`FILE_DROPS`).

## The records

| File | Owner | Shape |
|---|---|---|
| `.desk/signals.jsonl` | signals | journal; a signal folds to `{id: "S1", text, source?, state, triage, draft?, watch?, routed?, closed?, notebook?}` |
| `.desk/standards.json` | standards | the desk's standard set (absent: `logic.standards.DEFAULT_STANDARDS`) |
| `.desk/people.json`, `.desk/people.jsonl`, `.desk/membership.json` | people | people (secrets as hashes, file sealed), their history, `{<slug>: [ids]}` |
| `story/commission.json` | signals | `{signal?, question, reader_change, smallest_answer, answer_standard, rivals, stop_when, reopen_when, standards?, budget?: {sources?, runs?}, scope?, commissioned_by, commissioned_at}` |
| `story/audiences.json`, `story/reader-questions.json` | audiences | `{audiences: [{id: "AU1", …}]}`; `{questions: [{id: "RQ1", audience, text, locked_at?, withdrawn?, question?, claims}]}` |
| `story/passages.json` | standards | `{passages: [{claim, source, text, held?, caveat?, by, at, withdrawn?}]}`; `held` says which held text matched |
| `story/settlements.jsonl` | standards | `stringer-settlement/1` rows: `settle`, `reopen`, `person`, `sampled`, `audit`, `escape`, `machine-reading`, `refused` |
| `story/standards-state.json` | standards | `{apply?, by?, at?, rules: {<rule>: switching state}, sample, proposals: {offset}}` |
| `story/chronology.json` | chronology | `{events: [{id: "E1", when, what, sources: [{source, passage}], cast, claims, status, by, at, …}], apart, rulings, taken: {offset}}` |
| `story/cast.json` | cast | `{entries: [{id: "PE1" \| "OG1", kind, name, also_known_as, role, sources, relationships: [{id: "RL1", …}], sensitivity?, status, …}], apart, taken}` |
| `story/board.jsonl` | board | journal of proposals, approvals and runs; a policy's step is by `tool:stringer-policy` with `basis: "policy:…@n"`. The assignments are flip's |
| `story/derivations.json` | data | `{derivations: {<claim>: spec \| [spec]}}`, `spec = {from, op, metric \| x, y, control, where?, number?, recomputed, rows, used, by, at}`; saved only if it reproduces |
| `story/data-state.json`, `story/pins/<id>.json`, `<notebook>/data/` | data | `{drop: {offset}}`, how far the derivations drop has been read; pallet's pin per dataset; the notebook's pallet store, specs, exports. A derivation's exceptions (`derivation.refused` and the draft's) are journal rows |
| `story/explorations.jsonl`, `analysis/figures/<id>/` | figures | each view opened large or acted on; a kept chart (`chart.json`, `chart.svg`, `rows.csv`, with `dataset_caveats`) |
| `story/outline.json`, `story/proposals/<P>-<B>.md` | outline | `{projections: [{id: "P1", audience?, form, title, state, beats: [{id: "B1", …}], definitions, unknowns, findings, manuscript?, signoff?}]}`; agent-drafted beats wait in proposals until a person keeps them |
| `story/rights.json` | package | `{sources: {<id>: {redistribute, licence, basis, by, at}}, figures: {<id>: {rows, by, at}}}`; no entry means undecided |
| `story/proposals/*.jsonl` | the agent | the file drops above; read by their owners, never rewritten |
| `story/journal.jsonl` | every feature | one row per change: `{ts, by, event, …}` |

Ids never collide with flip's (`A F T K R` sources, `C Q D`): stringer has `S`, `AU`, `RQ`,
`P`, `B`, `AS` (a board card), `ST` (a settlement), `E` (an event), `PE`, `OG`, `RL`.

## Vocabulary

A claim's standing is **established, probable, contested** or **not established**, derived by
rule and kept apart from the quality of its evidence. What settling it waits on is said in the
same words everywhere: "waits on a passage", "waits on a derivation", "needs a person because …".
"Banked" and "in play" are older words for the same things; do not use them in new text.

## Look and behaviour

Before writing interface code read `ui/src/workbench/tones.ts`, `evidence.tsx` and two screens
(`claims.tsx`, `overview.tsx`), and match them: theme tokens only, a meaning carried by a mark
and a word as well as a tone, dense tables over cards, plain words over jargon. Every screen
works under 768px wide, is reachable by keyboard, and says what is empty and what to do about
it. Ids are chips that open the item.

## Checks

```sh
./ci.sh      # uv sync, ruff, pytest (all of backend/), then in ui/: npm ci, test, tsc, build
```

Tests use temporary directories, never a real desk. Tests that need flip, pallet or vizier skip,
saying so, when those are missing. To try it, copy a notebook into a scratch desk and run
`STRINGER_DESK=<scratch> STRINGER_CONFIG=<scratch>/.config PORT=<free port> ./dev.sh`
(add `--signin` for the self-hosted sign-in links).
