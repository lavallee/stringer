# Stringer

Stringer is a reporter's workbench for investigating one question at a time. You collect sources,
write down what each one supports, and turn the claims that hold up into a finished piece. It runs
on your own machine as a small web server with one page.

It sits on top of [flip](https://github.com/lavallee/flip), a command-line tool that keeps a
research notebook as plain files: every source is held as a copy with a hash and a grade, and every
claim cites its sources. Stringer never edits those files itself. Everything it records about
evidence goes through `flip`, so the notebook is still yours, and still readable, without Stringer.

What Stringer adds is the work around the notebook. An agent can be sent after a question with a
plan and a budget. Written rules settle the routine checks, such as whether a quoted passage is
really in the held copy, or whether a number can be recomputed from its data. A person is asked only
about what the rules cannot or should not decide: what to pursue, contacting anyone, adverse claims
about identifiable people, the claims a piece leads with, rights, and publishing. The published
package shows how each fact was settled, and anyone can check it with one command.

## Quick start

You need [uv](https://docs.astral.sh/uv/), which fetches Python 3.11 or later if you do not have it;
Node 22 or later, with npm; and `flip` 0.26 or later. On PyPI flip is called `flip-notebook`; the packages there named `flip` and
`stringer` are other people's.

```sh
uv tool install flip-notebook
flip config init                 # so that flip can capture web pages

git clone https://github.com/lavallee/stringer && cd stringer
uv sync
(cd ui && npm ci && npm run build)

uv run stringer doctor
uv run stringer serve --desk ~/stringer --open
```

The workbench opens at `http://127.0.0.1:8896/`. Choose **Try a sample notebook** to get a small
invented story about school solar panels, with two sources, two claims and a table. Or write your own
question under **Start an inquiry**, press **Open notebook**, and add sources under
**Sources**: a file, pasted text or a web address. Each notebook is a directory under the desk
(`~/stringer` here).

![The claims in the sample notebook, each with its standing and the source it rests on](docs/claims.png)

Text files can be read as they are. For PDFs and other formats, flip needs a program that turns them
into text; name one under `[extractors]` in `~/.flip/config.toml`.

`stringer doctor` lists the outside tools Stringer can use, says which are present, and says what
you lose without each one. Only `flip` is required.

To write a first draft and take it out of the notebook:

```sh
printf '# Solar cut the bills\n\nSpending fell from $1.42 million to $980,000 [C1].\n' > /tmp/draft.md
flip --notebook ~/stringer/sample-solar-schools draft save --file /tmp/draft.md --because "first draft"

uv run stringer export ~/stringer/sample-solar-schools --format markdown
uv run stringer package ~/stringer/sample-solar-schools --out /tmp/solar --draft
uv run stringer reproduce /tmp/solar
```

`export` also writes `html`, `cms` and `docx`. `package` builds a static directory with the piece,
the evidence behind each claim, and the data you have cleared for republication. `reproduce` checks
every file in it and recomputes the numbers whose derivation was recorded. Without `--draft`,
`package` refuses until the notebook passes the release checks, which this draft does not: nobody has
established its claim yet.

With Docker, `docker compose up --build` serves the same workbench at the same address, with `flip`
included.

## What needs a model

Stringer works without any AI model. You can add and grade sources, write claims and tables, outline
a piece, and apply the written standards, and exports and packages are ordinary code. The
chronology, the cast and the synopsis are mostly filled in by the agent.

An agent that works through a notebook by itself needs the
[Codex CLI](https://github.com/openai/codex), signed in with `codex login`. No API key is involved.
The agent runs `flip` inside the notebook's directory in Codex's sandbox. What it reads in your
notebook is sent to the model provider.

The overview can carry a short synopsis of where the inquiry stands. Writing one sends what the
notebook holds to the model provider, so it happens only when you press **Write it now** or
**Rewrite it**. Set `STRINGER_AUTO_SYNOPSIS=1` to have it kept up to date whenever a notebook is
opened or a run ends.

One-off help, such as suggesting a table row or drafting a paragraph from chosen claims, uses Codex
if it is there. It can also use any one of these:

| Setting | What it does |
|---|---|
| `OPENAI_API_KEY`, with optional `OPENAI_BASE_URL` | calls OpenAI, or anything that speaks its API |
| `ANTHROPIC_API_KEY`, with optional `ANTHROPIC_BASE_URL` | calls Anthropic |
| `STRINGER_LLM_PROVIDER=ollama`, with optional `OLLAMA_HOST` | calls a local Ollama |
| `STRINGER_LLM_PROVIDER=somm`, after `uv sync --extra somm` | routes calls through [somm](https://github.com/lavallee/somm) |
| `STRINGER_LLM_COMMAND` | runs your own command: JSON on its input, the answer on its output |

Set `STRINGER_LLM_MODEL` to a model your provider currently offers. The built-in defaults are old.

## Configuration

Everything is an environment variable, and `serve` has options for the common ones: `--desk`,
`--config`, `--host`, `--port` and `--signin`.

| Variable | Meaning |
|---|---|
| `STRINGER_DESK` | the directory of notebooks (default `~/stringer`) |
| `STRINGER_CONFIG` | the server's own state; `serve` puts it in the desk, under `.stringer-config`. Two servers must never share one |
| `STRINGER_FLIP`, `STRINGER_PALLET`, `STRINGER_VIZIER` | where those programs are, if not on the `PATH` |
| `STRINGER_AUTO_SYNOPSIS=1` | keep each synopsis up to date without being asked (off by default) |
| `STRINGER_MAX_RUNS` | how many agent runs may work at once |
| `STRINGER_QUICK_MODEL`, `STRINGER_THOROUGH_MODEL`, and `_EFFORT` for each | the Codex models for short and long work |
| `STRINGER_TRANSCRIBE_COMMAND` | a command that prints the transcript of an uploaded recording |
| `STRINGER_PUBLISH_COMMAND` | a command, containing `{dir}`, that sends a finished package somewhere |
| `STRINGER_SIGNOFF_SECOND_PERSON=1` | whoever saved a manuscript may not sign it off |

By default there is no sign-in: whoever can reach the port is the owner. That is why it listens only
on `127.0.0.1`. To share a desk, run `stringer serve --signin`. It prints a sign-in link for the
owner, who then adds people and gives them roles in **Settings**. Put HTTPS in front of it before it
leaves your machine. `STRINGER_AUTH=proxy` instead takes the person and their groups from headers
set by a sign-in proxy; `backend/stringer/identity.py` describes the settings.

Two optional tools add features. [pallet](https://github.com/lavallee/pallet) keeps the exact release
of a dataset, which the Datasets screen needs.
[vizier](https://github.com/lavallee/vizier) (`uv tool install datavizier`) suggests and draws
charts.

## Limits

This is early software, used so far by very few people.

- One server process only. A second one on the same state directory refuses to start.
- Codex is the only program that can do long agent runs.
- `reproduce` recomputes only the numbers whose derivation was recorded.
- The rules are lexical. They can confirm that a passage is in a document, but not that it means what
  the claim says, so read what they settle. The thresholds were chosen from a handful of notebooks.
  [docs/standards.md](docs/standards.md) describes them and how each one fails.
- If two people edit the same page at the same moment, the later save wins.

## Development

`./ci.sh` runs every check: lint, the backend tests, and the interface's tests, types and build.
Tests that need `flip`, `pallet` or `vizier` are skipped when the tool is missing. `./dev.sh` runs
the server from the checkout, and `npm run dev` in `ui/` serves the interface with live reload.
[AGENTS.md](AGENTS.md) explains how the code is laid out and which file belongs to which feature.

All notebooks, documents and figures in the tests are invented.

## Credits and licence

MIT; see [LICENSE](LICENSE). The server and interface are built on
[wheelhouse](https://github.com/lavallee/wheelhouse). The agent client and transcript view are
adapted from [toucan](https://github.com/lavallee/toucan). Interface parts come from
[shadcn/ui](https://ui.shadcn.com), and the typeface is Geist.
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) has the licences.
