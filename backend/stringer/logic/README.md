# `logic/`: the pure rules

Stringer's rules were first written in JavaScript, and most modules here reproduce that version.
`backend/tests/logic/golden/` keeps about 26,000 of its answers, and the tests hold these modules
to them. `standards.py` and `review.py` (the five ways an item is settled, the queue and the
sample), `chronology.py` and `cast.py` were written in Python and have ordinary tests only.

## Three helpers for JavaScript semantics

What JavaScript does and Python does not (`undefined`, truthiness, `String(v)`, number printing,
`\s` and `trim()`, key order, `JSON.stringify`) is reproduced in three places:

| Helper | Used by |
|---|---|
| `js_compat.py` | `data`, `figures`, `figure_stats`, `package`, the package builder (`package/`), `people.py`, and the data, figures and package features |
| `_jscompat.py` | `outline`, `story_map`, `claim_review`, `standing_evidence`, and the board and outline features |
| the helpers at the top of `signals.py` | `signals`, `board`, `audiences`, `roles`, and `package/_js.py` (`locale_compare`) |

`package/_js.py` adds what only the package writer needs (indented JSON, `toLocaleString`,
`toISOString`) on top of `js_compat.py`.

The three differ at the edges (`NaN`, `-0`, lone surrogates, key order), so merging them changes
behaviour that only the recorded cases would catch. New code should not import any of them unless
it must match a module that does.
