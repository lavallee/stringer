// The beats of one piece, in order, and the piece read whole. A beat says what the passage does
// for the reader (its function), the one sentence it tells them, the reader questions it answers
// and the claims it rests on, and whether it is ready to write. Move a beat with its arrows, or
// with Alt+Up and Alt+Down on its row's toggle. The agent drafts on request; its proposals are
// kept by reading the piece whole.
import { useEffect, useId, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Bot, ChevronRight, CircleCheck, Hourglass, Plus, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Section, Small, stamp } from "@/components/shell";
import { cn } from "@/lib/utils";
import { useAgent } from "@/logic/notebook";
import { useWorkbench } from "@/workbench/context";
import { Prose, Ref, Refs } from "@/workbench/evidence";
import { useAct } from "@/screens/runs/act";
import { draftable, moveTarget, pieceWhole, readinessWords, type Beat, type OutlinePicture, type Projection } from "@/screens/outline/logic";

const TEXTAREA =
  "text-foreground w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-1.5 font-serif text-[15px] leading-relaxed shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50";

/** Ask the agent to draft these beats: the first is sent, the rest queue behind it. */
function useDraft(p: Projection) {
  const wb = useWorkbench()!;
  const agent = useAgent(wb.live);
  const act = useAct();
  const draft = (beats: Beat[]) =>
    act.run("draft", async () => {
      let busy = agent.busy;
      for (const b of beats) {
        const out = await wb.live.run("outline-draft-request", { projection: p.id, beat: b.id });
        const prompt = String(out.prompt ?? "");
        const label = String(out.label ?? `Draft ${p.id} · ${b.id}`);
        if (busy) await agent.queue(prompt, "quick", label);
        else await agent.send(prompt, "quick", label);
        busy = true;
      }
    });
  const draftDirect = (beats: Beat[]) =>
    act.run("direct", async () => {
      for (const b of beats) {
        await wb.live.run("outline-draft-oneshot", { projection: p.id, beat: b.id });
      }
    });
  return { draft, draftDirect, act };
}

export function Beats({ p, outline, closed }: { p: Projection; outline: OutlinePicture; closed: boolean }) {
  const wb = useWorkbench()!;
  const [open, setOpen] = useState<Set<string>>(() => new Set());
  const [focus, setFocus] = useState<string | null>(null);
  const act = useAct();
  const { draft, draftDirect, act: drafting } = useDraft(p);
  const ready = draftable(p.beats);
  const listRef = useRef<HTMLOListElement>(null);
  // After a move the row re-renders in its new place; keep the keyboard on it.
  useEffect(() => {
    if (!focus) return;
    listRef.current?.querySelector<HTMLElement>(`[data-beat-toggle="${focus}"]`)?.focus();
    setFocus(null);
  }, [p.beats, focus]);
  const move = (beat: Beat, by: -1 | 1) => {
    const i = p.beats.findIndex((b) => b.id === beat.id);
    if (moveTarget(i, p.beats.length, by) === null) return;
    setFocus(beat.id);
    act.run("move", () => wb.live.run("outline-beat", { projection: p.id, op: "move", beat: beat.id, by }));
  };
  const toggle = (id: string) =>
    setOpen((now) => {
      const next = new Set(now);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  return (
    <Section
      title={`Beats (${p.beats.length})`}
      description="What each passage must do for the reader, the one thing it says, and the claims it rests on. A beat can be written once every claim under it is established."
      action={
        !closed && ready.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <Button size="sm" variant="outline" disabled={Boolean(drafting.busy)} onClick={() => draftDirect(ready)} title="Draft each ready beat directly from its closed packet using your configured AI backend">
              <Sparkles aria-hidden="true" /> {drafting.busy === "direct" ? "Drafting…" : `Draft ${ready.length === 1 ? "ready beat" : `${ready.length} ready beats`}`}
            </Button>
            <Button size="sm" variant="outline" disabled={Boolean(drafting.busy)} onClick={() => draft(ready)} title="The agent drafts each ready beat from the packet, one after another">
              <Bot aria-hidden="true" /> {drafting.busy === "draft" ? "Asking…" : "Draft with agent"}
            </Button>
          </div>
        ) : undefined
      }
    >
      <ErrorBanner message={act.error || drafting.error} />
      {p.beats.length === 0 ? (
        <Empty>This piece has no beats. Add one for each thing the reader must be told, in order.</Empty>
      ) : (
        <ol ref={listRef} className="divide-y" aria-label="Beats, in order">
          {p.beats.map((b, i) => (
            <BeatRow key={b.id} p={p} beat={b} index={i} count={p.beats.length} open={open.has(b.id)} toggle={() => toggle(b.id)} move={(by) => move(b, by)} outline={outline} closed={closed} draft={() => draft([b])} drafting={Boolean(drafting.busy)} />
          ))}
        </ol>
      )}
      {!closed && <AddBeat p={p} />}
    </Section>
  );
}

function BeatRow({ p, beat, index, count, open, toggle, move, outline, closed, draft, drafting }: { p: Projection; beat: Beat; index: number; count: number; open: boolean; toggle: () => void; move: (by: -1 | 1) => void; outline: OutlinePicture; closed: boolean; draft: () => void; drafting: boolean }) {
  const r = readinessWords(beat);
  const id = `beat-${p.id}-${beat.id}`;
  const text = beat.draft?.trim() ? "has text" : beat.proposal ? "text proposed" : "";
  return (
    <li className="py-2.5">
      <div className="grid grid-cols-[1.25rem_minmax(0,1fr)_auto] gap-x-2 gap-y-1">
        <span className="pt-0.5 text-right text-xs text-muted-foreground tabular-nums">{index + 1}</span>
        <div className="min-w-0 space-y-1">
          <button
            type="button"
            data-beat-toggle={beat.id}
            aria-expanded={open}
            aria-controls={id}
            aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown"
            onClick={toggle}
            onKeyDown={(event) => {
              if (!event.altKey || closed) return;
              if (event.key === "ArrowUp") {
                event.preventDefault();
                move(-1);
              } else if (event.key === "ArrowDown") {
                event.preventDefault();
                move(1);
              }
            }}
            className="group flex w-full items-start gap-1 rounded-sm text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <ChevronRight className={cn("mt-1 size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" />
            <span className="min-w-0">
              <span className="text-sm font-medium first-letter:uppercase">{beat.function || "No function yet"}</span>
              <span className="ml-1.5 font-mono text-[11px] text-muted-foreground">{beat.id}</span>
              <span className={cn("block font-serif text-[15px] leading-snug group-hover:underline", !beat.says && "text-muted-foreground italic")}>{beat.says || "What it tells the reader, in one sentence, is not written yet."}</span>
            </span>
          </button>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pl-[1.125rem] text-xs">
            <span className={cn("inline-flex items-center gap-1", r.ready ? "text-foreground" : "text-muted-foreground")}>
              {r.ready ? <CircleCheck className="size-3.5" aria-hidden="true" /> : <Hourglass className="size-3.5" aria-hidden="true" />}
              {r.text}
            </span>
            {beat.claims.length > 0 && (
              <span className="inline-flex flex-wrap items-center gap-1">
                <span className="text-muted-foreground">Rests on</span> <Refs ids={beat.claims} />
              </span>
            )}
            {beat.reader_questions.length > 0 && (
              <span className="inline-flex flex-wrap items-center gap-1">
                <span className="text-muted-foreground">Answers</span> <Refs ids={beat.reader_questions} />
              </span>
            )}
            {text && <span className="text-muted-foreground">· {text}</span>}
            {beat.gate && !beat.gate.pass && <span className="font-medium text-destructive">· {beat.gate.count} truth problem{beat.gate.count === 1 ? "" : "s"}</span>}
          </div>
        </div>
        {!closed && (
          <div className="flex gap-0.5">
            <Button size="icon-xs" variant="ghost" aria-label={`Move ${beat.id} up`} disabled={index === 0} onClick={() => move(-1)}>
              <ArrowUp aria-hidden="true" />
            </Button>
            <Button size="icon-xs" variant="ghost" aria-label={`Move ${beat.id} down`} disabled={index === count - 1} onClick={() => move(1)}>
              <ArrowDown aria-hidden="true" />
            </Button>
          </div>
        )}
      </div>
      {open && (
        <div id={id} className="mt-2 ml-[1.75rem] rounded-md bg-muted/30 p-3">
          <BeatEditor p={p} beat={beat} outline={outline} closed={closed} draft={draft} drafting={drafting} />
        </div>
      )}
    </li>
  );
}

function BeatEditor({ p, beat, outline, closed, draft, drafting }: { p: Projection; beat: Beat; outline: OutlinePicture; closed: boolean; draft: () => void; drafting: boolean }) {
  const wb = useWorkbench()!;
  const id = useId();
  const [fn, setFn] = useState(beat.function);
  const [says, setSays] = useState(beat.says);
  const [text, setText] = useState(beat.draft ?? "");
  const act = useAct();
  useEffect(() => setFn(beat.function), [beat.function]);
  useEffect(() => setSays(beat.says), [beat.says]);
  useEffect(() => setText(beat.draft ?? ""), [beat.draft]);
  const update = (fields: Record<string, unknown>, extra: Record<string, unknown> = {}) => act.run("save", () => wb.live.run("outline-beat", { projection: p.id, op: "update", beat: beat.id, fields, ...extra }));
  const claims = wb.live.picture?.snapshot.claims ?? [];
  const rqs = outline.readerQuestions.filter((q) => !p.audience || q.audience === p.audience);
  const changed = fn !== beat.function || says !== beat.says || text !== (beat.draft ?? "");
  const readOnly = closed;
  return (
    <div className="space-y-3 text-sm">
      <div className="grid gap-2 sm:grid-cols-[12rem_minmax(0,1fr)]">
        <label htmlFor={`${id}-fn`} className="grid gap-1 text-xs text-muted-foreground">
          What it does for the reader
          <Input id={`${id}-fn`} className="text-foreground h-8" value={fn} onChange={(e) => setFn(e.target.value)} readOnly={readOnly} />
        </label>
        <label htmlFor={`${id}-says`} className="grid gap-1 text-xs text-muted-foreground">
          The one sentence it says
          <Input id={`${id}-says`} className="text-foreground h-8" value={says} maxLength={400} onChange={(e) => setSays(e.target.value)} readOnly={readOnly} />
        </label>
      </div>

      <div className="space-y-1">
        <p className="text-xs text-muted-foreground">Rests on</p>
        <div className="flex flex-wrap items-center gap-1.5">
          {beat.claims.map((c) => (
            <span key={c} className="inline-flex items-center gap-0.5">
              <Ref id={c} />
              {!readOnly && (
                <Button size="icon-xs" variant="ghost" aria-label={`Remove ${c} from ${beat.id}`} onClick={() => update({ claims: beat.claims.filter((x) => x !== c) })}>
                  <X aria-hidden="true" />
                </Button>
              )}
            </span>
          ))}
          {!beat.claims.length && <span className="text-xs text-muted-foreground">No claim yet.</span>}
          {!readOnly && (
            <NativeSelect size="sm" aria-label={`Add a claim to ${beat.id}`} value="" onChange={(e) => e.target.value && update({ claims: [...beat.claims, e.target.value] })}>
              <NativeSelectOption value="">Add a claim…</NativeSelectOption>
              {claims.filter((c) => !beat.claims.includes(c.id)).map((c) => (
                <NativeSelectOption key={c.id} value={c.id}>
                  {c.id} · {c.status} · {c.text.length > 60 ? c.text.slice(0, 60) + "…" : c.text}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          )}
        </div>
      </div>

      {(rqs.length > 0 || beat.reader_questions.length > 0) && (
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground">Answers the reader's question</p>
          <div className="flex flex-wrap items-center gap-1.5">
            {beat.reader_questions.map((q) => (
              <span key={q} className="inline-flex items-center gap-0.5">
                <Ref id={q} />
                <span className="text-xs">{rqs.find((x) => x.id === q)?.text}</span>
                {!readOnly && (
                  <Button size="icon-xs" variant="ghost" aria-label={`Remove ${q} from ${beat.id}`} onClick={() => update({ reader_questions: beat.reader_questions.filter((x) => x !== q) })}>
                    <X aria-hidden="true" />
                  </Button>
                )}
              </span>
            ))}
            {!readOnly && rqs.some((q) => !beat.reader_questions.includes(q.id)) && (
              <NativeSelect size="sm" aria-label={`Add a reader question to ${beat.id}`} value="" onChange={(e) => e.target.value && update({ reader_questions: [...beat.reader_questions, e.target.value] })}>
                <NativeSelectOption value="">Add a reader question…</NativeSelectOption>
                {rqs.filter((q) => !beat.reader_questions.includes(q.id)).map((q) => (
                  <NativeSelectOption key={q.id} value={q.id}>
                    {q.id} · {q.text}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            )}
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
        <label className="inline-flex items-center gap-1.5">
          <input type="checkbox" className="size-3.5 accent-foreground" checked={Boolean(beat.connective)} disabled={readOnly} onChange={(e) => update({ connective: e.target.checked })} />
          Connective: it links beats and states no fact
        </label>
        {outline.figures.length > 0 && (
          <label className="inline-flex items-center gap-1.5 text-muted-foreground">
            Figure
            <NativeSelect size="sm" value={beat.figure ?? ""} disabled={readOnly} onChange={(e) => update({ figure: e.target.value || null })}>
              <NativeSelectOption value="">None</NativeSelectOption>
              {outline.figures.map((f) => (
                <NativeSelectOption key={f.id} value={f.id}>
                  {f.title}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        )}
      </div>

      {beat.proposal && (
        <div className="space-y-1.5 rounded-md border bg-background p-2.5">
          <p className="text-xs text-muted-foreground">
            <Bot className="mr-1 inline size-3.5 align-[-2px]" aria-hidden="true" />
            Proposed by the agent {stamp(beat.proposal.at)}. It is kept with the whole piece below, or here on its own.
          </p>
          <Prose text={beat.proposal.text} />
          {beat.proposal.lacks && <p className="text-xs"><span className="font-medium">The packet lacks: </span>{beat.proposal.lacks}</p>}
          {!readOnly && (
            <div className="flex gap-1.5">
              <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={() => update({ draft: beat.proposal!.text }, { proposal: true })}>
                Keep this beat's text
              </Button>
              <Button size="xs" variant="ghost" disabled={Boolean(act.busy)} onClick={() => act.run("discard", () => wb.live.run("outline-proposal", { projection: p.id, beat: beat.id, op: "discard" }))}>
                Discard
              </Button>
            </div>
          )}
        </div>
      )}

      <label htmlFor={`${id}-text`} className="grid gap-1 text-xs text-muted-foreground">
        Its text {beat.drafted_from === "proposal" && "(kept from the agent's proposal)"}
        <textarea id={`${id}-text`} rows={Math.min(12, Math.max(3, Math.ceil((text.length || 1) / 90)))} className={TEXTAREA} value={text} readOnly={readOnly} onChange={(e) => setText(e.target.value)} placeholder="Write the passage, citing each claim it states as [C3]. Or ask the agent to draft it from the packet." />
      </label>
      <ErrorBanner message={act.error} />
      {!readOnly && (
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" disabled={!changed || Boolean(act.busy)} onClick={() => update({ function: fn, says, draft: text })}>
            {act.busy === "save" ? "Saving…" : "Save the beat"}
          </Button>
          <Button size="sm" variant="outline" disabled={!beat.readiness?.ready || drafting || Boolean(beat.proposal)} onClick={draft} title={beat.readiness?.ready ? "The agent drafts this beat from the packet and proposes it" : beat.readiness?.note}>
            <Bot aria-hidden="true" /> Draft with the agent
          </Button>
          <span className="flex-1" />
          <Button size="sm" variant="ghost" disabled={Boolean(act.busy)} onClick={() => act.run("remove", () => wb.live.run("outline-beat", { projection: p.id, op: "remove", beat: beat.id }))}>
            Remove the beat
          </Button>
        </div>
      )}
    </div>
  );
}

function AddBeat({ p }: { p: Projection }) {
  const wb = useWorkbench()!;
  const id = useId();
  const [fn, setFn] = useState("");
  const [adding, setAdding] = useState(false);
  const act = useAct();
  if (!adding)
    return (
      <Button size="xs" variant="ghost" className="mt-2 -ml-2" onClick={() => setAdding(true)}>
        <Plus aria-hidden="true" /> Add a beat
      </Button>
    );
  return (
    <form
      className="mt-2 flex flex-wrap items-end gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (!fn.trim()) return;
        act.run("add", async () => {
          await wb.live.run("outline-beat", { projection: p.id, op: "add", function: fn.trim() });
          setFn("");
          setAdding(false);
        });
      }}
    >
      <label htmlFor={id} className="grid min-w-56 flex-1 gap-1 text-xs text-muted-foreground">
        Add a beat at the end: what it must do for the reader
        <Input id={id} className="text-foreground h-7" autoFocus value={fn} onChange={(e) => setFn(e.target.value)} placeholder="e.g. what the district can still decide" />
      </label>
      <Button size="sm" variant="outline" type="submit" disabled={!fn.trim() || Boolean(act.busy)}>
        <Plus aria-hidden="true" /> Add
      </Button>
      <Button size="sm" variant="ghost" type="button" onClick={() => setAdding(false)}>
        Cancel
      </Button>
      <ErrorBanner message={act.error} />
    </form>
  );
}

/** The piece read whole, with the agent's proposals in place; keeping the draft is one act. */
export function PieceWhole({ p, closed }: { p: Projection; closed: boolean }) {
  const wb = useWorkbench()!;
  const parts = pieceWhole(p.beats);
  const proposed = parts.filter((x) => x.from === "proposed").length;
  const missing = parts.filter((x) => x.from === "none").length;
  const act = useAct();
  if (parts.every((x) => x.from === "none")) return null;
  return (
    <Section
      title="The piece, read whole"
      description={proposed ? `${proposed} passage${proposed === 1 ? " is" : "s are"} proposed by the agent and marked. Read the piece through, then keep the draft in one act.` : missing ? `${missing} beat${missing === 1 ? " has" : "s have"} no text yet.` : "Every beat has its text."}
      action={
        !closed && proposed > 0 ? (
          <Button size="sm" disabled={Boolean(act.busy)} onClick={() => act.run("keep", () => wb.live.run("outline-proposal", { projection: p.id, keep_all: true }))}>
            {act.busy ? "Keeping…" : "Keep the draft"}
          </Button>
        ) : undefined
      }
    >
      <ErrorBanner message={act.error} />
      <article className="max-w-prose space-y-4">
        {parts.map(({ beat, text, from }) => (
          <section key={beat.id} aria-label={`${beat.id}, ${beat.function}`} className={cn(from === "proposed" && "rounded-md border border-dashed p-2.5")}>
            <p className="mb-1 text-[11px] text-muted-foreground">
              <span className="font-mono">{beat.id}</span> · {beat.function}
              {from === "proposed" && " · proposed by the agent, not kept yet"}
            </p>
            {from === "none" ? <p className="text-sm text-muted-foreground italic">No text yet.</p> : <Prose text={text} />}
          </section>
        ))}
      </article>
    </Section>
  );
}

