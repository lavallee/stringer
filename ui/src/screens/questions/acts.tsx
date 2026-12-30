// The acts on a question that are a person's, each a short form that opens in place: add a
// note, record an exchange you had with someone, revise or record the answer, park, close or
// reopen, and send the agent after the question. Which form is open is in the address
// (`act=`), so the reader's "use in a note" can open the note form with a passage quoted.
// Unsaved words survive a reload in this tab (sessionStorage), never longer.
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small } from "@/components/shell";
import { readJSON, useResource } from "@/lib/transport";
import { cn } from "@/lib/utils";
import { useAgent } from "@/logic/notebook";
import { digestText, parseExtract } from "@/logic/reading";
import type { Desk, Question } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { Grade } from "@/workbench/evidence";
import type { Address } from "@/screens/questions/address";
import { EMPTY_CAUSES, answerOf, assignmentsOf, baseVersion, isStale, plusDays, quotedNote, type Assignment } from "@/screens/questions/logic";

export const field = "w-full min-w-0 rounded-lg text-foreground border border-input bg-transparent px-2.5 py-1.5 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50";

/** Ask about an exchange with someone new; flip keeps exchanges on an assignment, so one is opened for it. */
export const EXCHANGE_TEST = "Check the account against a held record or a second, independent witness.";

type ActKey = "note" | "exchange" | "revise" | "answer" | "park" | "close" | "reopen";

function useStored<T>(key: string, initial: () => T, valid: (value: unknown) => value is T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(key) ?? "null");
      if (valid(saved)) return saved;
    } catch {
      /* nothing saved */
    }
    return initial();
  });
  useEffect(() => {
    try {
      sessionStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* private mode: the words stay until the page closes */
    }
  }, [key, value]);
  const clear = () => {
    try {
      sessionStorage.removeItem(key);
    } catch {
      /* ignore */
    }
    setValue(initial());
  };
  return [value, setValue, clear] as const;
}

/** Run one act; report its error in place. */
function useAct() {
  const wb = useWorkbench()!;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (steps: () => Promise<void>) => {
    if (busy) return false;
    setBusy(true);
    setError("");
    try {
      await steps();
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not save.");
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run, act: wb.live.act };
}

function Fieldset({ legend, children, busy }: { legend: string; children: React.ReactNode; busy: boolean }) {
  return (
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      <legend className="mb-2 text-sm font-medium">{legend}</legend>
      {children}
    </fieldset>
  );
}

function Label({ text, hint, children }: { text: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="grid gap-1 text-xs text-muted-foreground [&_input]:text-foreground [&_select]:text-foreground">
      <span>
        <span className="font-medium text-foreground">{text}</span>
        {hint && <span> · {hint}</span>}
      </span>
      {children}
    </label>
  );
}

// --- the bar ---------------------------------------------------------------------------------

export function Acts({ question, address }: { question: Question; address: Address }) {
  const { data: desk } = useResource<Desk>("/api/desk", false);
  const may = (action: string) => !desk?.actions || desk.actions.includes(action);
  const status = question.status;
  const acts: { key: ActKey; label: string; action: string; show: boolean }[] = [
    { key: "note", label: "Add a note", action: "question.evidence", show: true },
    { key: "exchange", label: "Record an exchange", action: "question.report", show: true },
    { key: "revise", label: "Revise the answer", action: "question.revise", show: status === "answered" },
    { key: "answer", label: "Answer it", action: "question.answer", show: status === "open" },
    { key: "park", label: "Park", action: "question.park", show: status === "open" },
    { key: "close", label: "Close", action: "question.close", show: status === "open" },
    { key: "reopen", label: "Reopen", action: "question.reopen", show: status !== "open" },
  ];
  const offered = acts.filter((a) => a.show && may(a.action));
  const open = offered.find((a) => a.key === address.params.act)?.key;
  const close = () => address.go({ act: undefined, quote: undefined });
  return (
    <section aria-label={`Acts on ${question.id}`} className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {offered.map((a) => (
          <Button key={a.key} size="sm" variant={open === a.key ? "default" : "outline"} aria-expanded={open === a.key} aria-controls="question-act" onClick={() => address.go({ act: open === a.key ? undefined : a.key, quote: undefined })}>
            {a.label}
          </Button>
        ))}
        {status !== "closed" && <SendAgent question={question} />}
      </div>
      {!offered.length && <Small>Your role on this desk can read this question but not change it.</Small>}
      {open && (
        <div
          id="question-act"
          role="region"
          aria-label={offered.find((a) => a.key === open)!.label}
          className="max-w-[46rem] rounded-md border px-3 py-3"
          onKeyDown={(event) => {
            if (event.key === "Escape") close();
          }}
        >
          {open === "note" && <NoteForm question={question} quote={address.params.quote} done={close} address={address} />}
          {open === "exchange" && <ExchangeForm question={question} done={close} />}
          {open === "revise" && <ReviseForm question={question} done={close} />}
          {open === "answer" && <AnswerForm question={question} done={close} />}
          {open === "park" && <ParkForm question={question} done={close} />}
          {open === "close" && <CloseForm question={question} done={close} />}
          {open === "reopen" && <ReopenForm question={question} done={close} />}
        </div>
      )}
    </section>
  );
}

function Footer({ busy, ready, verb, done, error }: { busy: boolean; ready: boolean; verb: string; done: () => void; error: string }) {
  return (
    <>
      <ErrorBanner message={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={busy || !ready}>
          {busy ? "Saving…" : verb}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={done}>
          Cancel
        </Button>
      </div>
    </>
  );
}

// --- the agent -------------------------------------------------------------------------------

/** Send the agent after this question, through the agent dock; queued when it is busy. */
export function SendAgent({ question }: { question: Question }) {
  const wb = useWorkbench()!;
  const agent = useAgent(wb.live);
  const [said, setSaid] = useState("");
  const [error, setError] = useState("");
  const send = async () => {
    const text =
      question.status === "answered"
        ? `Check whether [${question.id}] should be reopened: ${question.text}\nFor each of its reopening conditions, look for whether it has been met. Record what you find as notes on ${question.id} with their scope and sources. Do not change the answer.`
        : `Work on [${question.id}]: ${question.text}\nRecord what you find as notes on ${question.id}, each with its scope and the sources it rests on, and say what you could not find.`;
    try {
      await (agent.busy ? agent.queue : agent.send)(text, "thorough", `Work on ${question.id}`);
      setSaid(agent.busy ? "Queued: the agent is busy and will take this next." : "Sent. The agent's work shows in the Agent panel as it goes.");
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The agent could not be reached.");
    }
  };
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button size="sm" variant="outline" onClick={send} title="The agent searches, captures and reads; what it settles appears in its digest">
        {question.status === "answered" ? (agent.busy ? "Queue a check for reopening" : "Have the agent check for reopening") : agent.busy ? "Queue the agent on this" : "Send the agent after this"}
      </Button>
      <span role="status" className="text-xs text-muted-foreground">{said}</span>
      {error && <span role="alert" className="text-xs text-destructive">{error}</span>}
    </span>
  );
}

// --- a note ----------------------------------------------------------------------------------

type NoteDraft = { text: string; scope: string; cause: string; sources: string[] };
const blankNote = (): NoteDraft => ({ text: "", scope: "", cause: "", sources: [] });
const isNote = (v: unknown): v is NoteDraft => !!v && typeof (v as NoteDraft).text === "string" && Array.isArray((v as NoteDraft).sources);

// The page read appends this marker to a capped preview. It is not source text.
const content = (page: { text: string; truncated?: boolean }) => (page.truncated ? page.text.replace(/\n\n…$/, "") : page.text);

/** Read a passage brought from the reader (`extract:<id>` or `passage:<T§label>`) and check it is still what was chosen. */
async function resolveQuote(base: string, sources: { id: string; text?: string }[], spec: string): Promise<{ text: string; source: string; reference: string; target: string }> {
  const at = spec.indexOf(":");
  const kind = spec.slice(0, at),
    id = spec.slice(at + 1);
  if (kind === "extract") {
    const pin = parseExtract(id);
    const source = sources.find((s) => s.id === pin?.source);
    if (!pin || !source) throw new Error("The quoted passage's source is not in this notebook.");
    const page = await readJSON<{ text: string; truncated?: boolean }>(`${base}/page?path=${encodeURIComponent(source.text ?? `sources/text/${pin.source}.txt`)}`);
    const text = content(page);
    if (pin.end > text.length || (await digestText(text)) !== pin.digest) throw new Error("The source's extracted text changed after the passage was chosen. Open the source again and choose it anew.");
    return { text: text.slice(pin.start, pin.end), source: pin.source, reference: `${pin.source}, extracted passage`, target: `extract:${id}` };
  }
  if (kind === "passage" && /^T\d+§[a-z0-9-]+$/.test(id)) {
    const read = await readJSON<{ text: string; lines: number[] }>(`${base}/passage?ref=${encodeURIComponent(id)}`);
    return { text: read.text, source: id.split("§")[0], reference: `${id}, lines ${read.lines.join("–")}`, target: `passage:${id}` };
  }
  throw new Error("That is not a passage the note form can quote.");
}

function NoteForm({ question, quote, done, address }: { question: Question; quote?: string; done: () => void; address: Address }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const key = `stringer.note:${snap.notebook.uid || wb.slug}:${question.id}`;
  const [draft, setDraft, clear] = useStored<NoteDraft>(key, blankNote, isNote);
  const { busy, error, run, act } = useAct();
  const [quoting, setQuoting] = useState(quote ? "Reading the passage…" : "");
  const [find, setFind] = useState("");
  const text = useRef<HTMLTextAreaElement>(null);
  const applied = useRef("");

  useEffect(() => {
    if (!quote || applied.current === quote) return;
    applied.current = quote;
    resolveQuote(wb.live.base, snap.sources, quote).then(
      (q) => {
        const link = nbHref(wb.slug, "questions", [question.id], { read: q.target });
        setDraft((d) => ({ ...d, text: (d.text.trim() ? d.text.trimEnd() + "\n\n" : "") + quotedNote(q.text, q.reference, link) + "\n\n", sources: d.sources.includes(q.source) ? d.sources : [...d.sources, q.source] }));
        setQuoting(`Quoted from ${q.source}. Say what it shows and how it bears on ${question.id}.`);
        address.replace({ quote: undefined });
        requestAnimationFrame(() => {
          const el = text.current;
          if (el) {
            el.focus();
            el.setSelectionRange(el.value.length, el.value.length);
          }
        });
      },
      (reason) => setQuoting(reason instanceof Error ? reason.message : "The passage could not be read."),
    );
  }, [quote]); // eslint-disable-line react-hooks/exhaustive-deps

  const matches = useMemo(() => {
    const term = find.trim().toLowerCase();
    return snap.sources.filter((s) => !term || `${s.id} ${s.title}`.toLowerCase().includes(term));
  }, [snap.sources, find]);
  const empty = draft.scope === "empty";
  const ready = Boolean(draft.text.trim()) && (!empty || Boolean(draft.cause));
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!ready) return;
        const ok = await run(async () => {
          await act("question.evidence", { id: question.id, text: draft.text.trim(), sources: draft.sources, answers: empty ? "" : draft.scope, zero_yield: empty ? draft.cause : "" });
        });
        if (ok) {
          clear();
          done();
        }
      }}
    >
      <Fieldset legend={`A note on ${question.id}`} busy={busy}>
        {quoting && <p role="status" className="text-xs text-muted-foreground">{quoting}</p>}
        <Label text="What did you learn?" hint="Cite claims and sources by id, like [A9]">
          <textarea ref={text} className={cn(field, "min-h-28 font-serif text-[15px] leading-relaxed")} required value={draft.text} onChange={(event) => setDraft({ ...draft, text: event.target.value })} />
        </Label>
        <div className="flex flex-wrap gap-3">
          <Label text="How it bears on the question">
            <NativeSelect value={draft.scope} onChange={(event) => setDraft({ ...draft, scope: event.target.value })}>
              <NativeSelectOption value="">Not said</NativeSelectOption>
              <NativeSelectOption value="as-worded">Answers it as worded</NativeSelectOption>
              <NativeSelectOption value="narrower">Answers a narrower question</NativeSelectOption>
              <NativeSelectOption value="adjacent">Bears on a related question</NativeSelectOption>
              <NativeSelectOption value="empty">The search came back empty</NativeSelectOption>
            </NativeSelect>
          </Label>
          {empty && (
            <Label text="Why it was empty">
              <NativeSelect required value={draft.cause} onChange={(event) => setDraft({ ...draft, cause: event.target.value })}>
                <NativeSelectOption value="">Choose a cause</NativeSelectOption>
                {Object.entries(EMPTY_CAUSES).map(([value, words]) => (
                  <NativeSelectOption key={value} value={value}>
                    {words[0].toUpperCase() + words.slice(1)}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </Label>
          )}
        </div>
        <details className="text-sm" open={draft.sources.length > 0 || undefined}>
          <summary className="cursor-pointer text-xs">
            <span className="font-medium">Sources it rests on</span> <span className="text-muted-foreground">· {draft.sources.length ? draft.sources.join(", ") : "none chosen"}</span>
          </summary>
          <div className="mt-2 space-y-1.5">
            {snap.sources.length > 8 && <Input type="search" className="h-7 max-w-72" aria-label="Find a source" placeholder="Find by id or title" value={find} onChange={(event) => setFind(event.target.value)} />}
            <ul className="max-h-48 overflow-y-auto rounded-md border px-2 py-1">
              {matches.map((s) => (
                <li key={s.id}>
                  <label className="flex items-baseline gap-2 py-0.5 text-xs">
                    <input type="checkbox" className="size-3.5 translate-y-0.5 accent-foreground" checked={draft.sources.includes(s.id)} onChange={(event) => setDraft({ ...draft, sources: event.target.checked ? [...draft.sources, s.id] : draft.sources.filter((id) => id !== s.id) })} />
                    <span className="font-mono">{s.id}</span>
                    <Grade grade={s.grade} className="translate-y-0.5" />
                    <span className="min-w-0 truncate">{s.title}</span>
                  </label>
                </li>
              ))}
              {!matches.length && <li className="py-1 text-xs text-muted-foreground">No source matches.</li>}
            </ul>
            {draft.sources.filter((id) => !snap.sources.some((s) => s.id === id)).map((id) => (
              <Button key={id} type="button" size="xs" variant="outline" onClick={() => setDraft({ ...draft, sources: draft.sources.filter((x) => x !== id) })}>
                Remove {id}, which is not in this notebook
              </Button>
            ))}
          </div>
        </details>
        <Small>To quote a source word for word, open it, select the passage, open it, and choose “Use in a note”.</Small>
        <Footer busy={busy} ready={ready} verb="Record the note" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

// --- an exchange -----------------------------------------------------------------------------

type ExchangeDraft = { with: string; holder: string; outcome: string; asked: string; reply: string; attribution: string; text: string; source: string };
const blankExchange = (): ExchangeDraft => ({ with: "", holder: "", outcome: "reply", asked: "", reply: "", attribution: "", text: "", source: "" });
const isExchange = (v: unknown): v is ExchangeDraft => !!v && typeof (v as ExchangeDraft).outcome === "string" && typeof (v as ExchangeDraft).reply === "string";

const OUTCOMES: [string, string][] = [
  ["reply", "They replied"],
  ["declined", "They declined"],
  ["no-reply", "No reply"],
  ["asked", "Asked; waiting"],
];

function ExchangeForm({ question, done }: { question: Question; done: () => void }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const assignments = assignmentsOf(question);
  const key = `stringer.exchange:${snap.notebook.uid || wb.slug}:${question.id}`;
  const [d, setD, clear] = useStored<ExchangeDraft>(key, () => ({ ...blankExchange(), with: assignments.at(-1)?.id ?? "new" }), isExchange);
  const { busy, error, run, act } = useAct();
  const chosen: Assignment | undefined = assignments.find((a) => a.id === d.with);
  const isNew = !chosen;
  const hasAsked = Boolean(chosen?.steps.some((s) => s.kind === "asked"));
  const needAsked = d.outcome === "reply" || d.outcome === "asked" || !hasAsked;
  const ready =
    (!isNew || Boolean(d.holder.trim())) &&
    (!needAsked || Boolean(d.asked.trim())) &&
    (d.outcome === "reply" ? Boolean(d.reply.trim() && d.attribution.trim()) : d.outcome === "asked" ? true : Boolean(d.text.trim()));
  const source = d.source.trim() ? { source: d.source.trim() } : {};
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!ready) return;
        const ok = await run(async () => {
          let rid = chosen?.id;
          let expected = chosen?.steps.length ?? 0;
          if (!rid) {
            const out = await act("question.assign", { id: question.id, route: "interview", holder: d.holder.trim(), prompt: d.asked.trim(), test: EXCHANGE_TEST });
            rid = /\bR\d+\b/.exec(String(out.output ?? ""))?.[0];
            if (!rid) throw new Error("The record for this exchange was opened, but its id could not be read. Reload and record the exchange on it.");
            expected = 0;
          }
          if (d.outcome === "reply") {
            await act("question.exchange", { id: question.id, rid, expected, prompt: d.asked.trim(), reply: d.reply.trim(), attribution: d.attribution.trim() });
            return;
          }
          if (d.asked.trim()) {
            await act("question.report", { id: question.id, rid, kind: "asked", expected, text: d.asked.trim(), ...(d.outcome === "asked" ? source : {}) });
            expected += 1;
          }
          if (d.outcome !== "asked") await act("question.report", { id: question.id, rid, kind: d.outcome, expected, text: d.text.trim(), ...source });
        });
        if (ok) {
          clear();
          done();
        }
      }}
    >
      <Fieldset legend="An exchange you had" busy={busy}>
        <div className="flex flex-wrap gap-3">
          <Label text="With">
            <NativeSelect value={d.with} onChange={(event) => setD({ ...d, with: event.target.value })}>
              {assignments.map((a) => (
                <NativeSelectOption key={a.id} value={a.id}>
                  {a.id} · {a.holder.length > 40 ? a.holder.slice(0, 38) + "…" : a.holder}
                </NativeSelectOption>
              ))}
              <NativeSelectOption value="new">Someone not listed</NativeSelectOption>
            </NativeSelect>
          </Label>
          {isNew && (
            <Label text="Who" hint="their role, and name if on the record">
              <Input className="w-72" required value={d.holder} onChange={(event) => setD({ ...d, holder: event.target.value })} />
            </Label>
          )}
          <Label text="What happened">
            <NativeSelect value={d.outcome} onChange={(event) => setD({ ...d, outcome: event.target.value })}>
              {OUTCOMES.map(([value, words]) => (
                <NativeSelectOption key={value} value={value}>{words}</NativeSelectOption>
              ))}
            </NativeSelect>
          </Label>
        </div>
        {chosen && <Small>Asking: {chosen.prompt}{chosen.terms ? ` · Terms: ${chosen.terms}` : ""}</Small>}
        <Label text="What you asked" hint={needAsked ? "in the words you used" : "optional; a follow-up question"}>
          <textarea className={cn(field, "min-h-14")} required={needAsked} value={d.asked} onChange={(event) => setD({ ...d, asked: event.target.value })} />
        </Label>
        {d.outcome === "reply" && (
          <>
            <Label text="Their reply" hint="in their words">
              <textarea className={cn(field, "min-h-20 font-serif text-[15px]")} required value={d.reply} onChange={(event) => setD({ ...d, reply: event.target.value })} />
            </Label>
            <Label text="Agreed attribution" hint="how they may be quoted, as agreed with them">
              <Input required value={d.attribution} onChange={(event) => setD({ ...d, attribution: event.target.value })} placeholder="e.g. a company spokesperson, by email" />
            </Label>
          </>
        )}
        {(d.outcome === "declined" || d.outcome === "no-reply") && (
          <Label text={d.outcome === "declined" ? "What they said" : "When and how you tried"}>
            <textarea className={cn(field, "min-h-14")} required value={d.text} onChange={(event) => setD({ ...d, text: event.target.value })} />
          </Label>
        )}
        {d.outcome !== "reply" && (
          <Label text="A held record of it" hint="source id, if you captured one">
            <Input className="w-32 font-mono" value={d.source} onChange={(event) => setD({ ...d, source: event.target.value })} placeholder="A12" />
          </Label>
        )}
        {isNew && <Small>flip keeps exchanges on a reporting record; one is opened for {d.holder.trim() || "this person"}, as an interview, with the check: “{EXCHANGE_TEST}”</Small>}
        <Footer busy={busy} ready={ready} verb="Record the exchange" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

// --- the answer ------------------------------------------------------------------------------

type ReviseDraft = { base: string; original: string; text: string; because: string };
const isRevise = (v: unknown): v is ReviseDraft => !!v && ["base", "original", "text", "because"].every((k) => typeof (v as Record<string, unknown>)[k] === "string");

function ReviseForm({ question, done }: { question: Question; done: () => void }) {
  const wb = useWorkbench()!;
  const snap = wb.live.picture!.snapshot;
  const current = answerOf(question, snap.answers) ?? "";
  const base = baseVersion(question);
  const key = `stringer.revise:${snap.notebook.uid || wb.slug}:${question.id}`;
  const [d, setD, clear] = useStored<ReviseDraft>(key, () => ({ base, original: current, text: current, because: "" }), isRevise);
  const { busy, error, run, act } = useAct();
  const stale = isStale(d, base, current);
  const changed = d.text.trim() && d.text.trim() !== d.original.trim();
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (stale || !changed) return;
        const ok = await run(async () => {
          await act("question.revise", { id: question.id, note: d.text, because: d.because.trim(), base: d.base, sha: await digestText(d.original) });
        });
        if (ok) {
          clear();
          done();
        }
      }}
    >
      <Fieldset legend={`A new version of the answer, after ${d.base}`} busy={busy}>
        <Label text="The answer">
          <textarea className={cn(field, "min-h-48 font-serif text-[15px] leading-relaxed")} required value={d.text} onChange={(event) => setD({ ...d, text: event.target.value })} />
        </Label>
        <Label text="What changed, and why">
          <Input required value={d.because} onChange={(event) => setD({ ...d, because: event.target.value })} />
        </Label>
        {stale && (
          <div role="status" className="space-y-1.5 rounded-md border border-destructive/40 px-3 py-2 text-sm">
            <p className="font-medium">The answer changed while you were editing; this edit would overwrite it.</p>
            <details>
              <summary className="cursor-pointer text-xs">Read the answer as it is now ({base})</summary>
              <p className="mt-1 font-serif text-sm whitespace-pre-wrap">{current}</p>
            </details>
            <Button type="button" size="xs" variant="outline" onClick={() => setD({ ...d, base, original: current })}>
              Keep my words and base them on {base}
            </Button>
          </div>
        )}
        <Footer busy={busy} ready={!stale && Boolean(changed) && Boolean(d.because.trim())} verb="Save the new version" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

function AnswerForm({ question, done }: { question: Question; done: () => void }) {
  const wb = useWorkbench()!;
  const key = `stringer.answer:${wb.live.picture!.snapshot.notebook.uid || wb.slug}:${question.id}`;
  const [d, setD, clear] = useStored<{ note: string }>(key, () => ({ note: "" }), (v): v is { note: string } => !!v && typeof (v as { note: string }).note === "string");
  const { busy, error, run, act } = useAct();
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (await run(() => act("question.answer", { id: question.id, note: d.note.trim() }).then(() => undefined))) {
          clear();
          done();
        }
      }}
    >
      <Fieldset legend={`Answer ${question.id}`} busy={busy}>
        <Label text="The answer, and what it rests on" hint="cite claims by id, like [C3]">
          <textarea className={cn(field, "min-h-32 font-serif text-[15px] leading-relaxed")} required value={d.note} onChange={(event) => setD({ note: event.target.value })} />
        </Label>
        <Small>The claims an answer cites become load-bearing: each is read by a person before anything rests on it.</Small>
        <Footer busy={busy} ready={Boolean(d.note.trim())} verb="Record the answer" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

function ParkForm({ question, done }: { question: Question; done: () => void }) {
  const [until, setUntil] = useState(() => plusDays(new Date(), 30));
  const [note, setNote] = useState("");
  const { busy, error, run, act } = useAct();
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (await run(() => act("question.park", { id: question.id, until, note: note.trim() }).then(() => undefined))) done();
      }}
    >
      <Fieldset legend={`Park ${question.id}`} busy={busy}>
        <div className="flex flex-wrap gap-3">
          <Label text="Look again on">
            <Input type="date" className="w-44" required value={until} onChange={(event) => setUntil(event.target.value)} />
          </Label>
          <Label text="Why it is parked" hint="optional">
            <Input className="w-80" value={note} onChange={(event) => setNote(event.target.value)} />
          </Label>
        </div>
        <Footer busy={busy} ready={/^\d{4}-\d{2}-\d{2}$/.test(until)} verb="Park it" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

const CLOSE_REASONS: [string, string][] = [
  ["dead-end", "A dead end: nothing more can be found"],
  ["split", "Split into narrower questions"],
  ["yielded", "Yielded what it could"],
  ["counter-example", "A counter-example settled it"],
  ["superseded", "Superseded by another question"],
];

function CloseForm({ question, done }: { question: Question; done: () => void }) {
  const [reason, setReason] = useState("dead-end");
  const [note, setNote] = useState("");
  const { busy, error, run, act } = useAct();
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (await run(() => act("question.close", { id: question.id, reason, note: note.trim() }).then(() => undefined))) done();
      }}
    >
      <Fieldset legend={`Close ${question.id} without an answer`} busy={busy}>
        <div className="flex flex-wrap gap-3">
          <Label text="How it ended">
            <NativeSelect value={reason} onChange={(event) => setReason(event.target.value)}>
              {CLOSE_REASONS.map(([value, words]) => (
                <NativeSelectOption key={value} value={value}>{words}</NativeSelectOption>
              ))}
            </NativeSelect>
          </Label>
          <Label text="What happened" hint="optional">
            <Input className="w-80" value={note} onChange={(event) => setNote(event.target.value)} />
          </Label>
        </div>
        <Footer busy={busy} ready verb="Close it" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

function ReopenForm({ question, done }: { question: Question; done: () => void }) {
  const [because, setBecause] = useState("");
  const { busy, error, run, act } = useAct();
  const conditions = question.reopen_when ?? [];
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (await run(() => act("question.reopen", { id: question.id, because: because.trim() }).then(() => undefined))) done();
      }}
    >
      <Fieldset legend={`Reopen ${question.id}`} busy={busy}>
        {conditions.length > 0 && (
          <div className="space-y-1">
            <p className="text-xs text-muted-foreground">It was to be reopened if one of these happened. Choose one, or say what changed.</p>
            <ul className="space-y-1">
              {conditions.map((c, i) => (
                <li key={i}>
                  <button type="button" className="text-left text-xs underline-offset-2 hover:underline" onClick={() => setBecause(c)}>
                    {c}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <Label text="What changed">
          <textarea className={cn(field, "min-h-14")} required value={because} onChange={(event) => setBecause(event.target.value)} />
        </Label>
        <Footer busy={busy} ready={Boolean(because.trim())} verb="Reopen it" done={done} error={error} />
      </Fieldset>
    </form>
  );
}

