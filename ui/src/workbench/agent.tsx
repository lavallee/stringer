// The agent dock: the frame's aside inside a notebook (a bottom bar opening a sheet on a
// phone). It leads with what the agent is doing now and what the current piece of work has
// produced (sources captured, claims with their standing and checks, lines of inquiry), read
// from the notebook's own record, not from the agent's say-so. The step-by-step transcript is
// folded underneath. Then the composer (send, steer, queue, stop, start over), anything
// waiting for approval, the queue, earlier exchanges, and the assignment runs, each with its
// own transcript.
//
// The transcript rendering is the first version's (`Agent.tsx`), restyled on the template.
import React, { useId, useMemo, useState } from "react";
import { ChevronRight, Square, Undo2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small, stamp } from "@/components/shell";
import { cn } from "@/lib/utils";
import { useLive } from "@/logic/live";
import { useAgent, type Agent, type Live, type Mode } from "@/logic/notebook";
import type { RunView } from "@/logic/events";
import type { ChatMessage, ChatPart } from "@/logic/codex-messages";
import { plain, tallyOf, type Tally } from "@/logic/plain";
import { standingOf } from "@/logic/standing";
import type { Page, TrailEvent } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { Prose, Ref, StandingLabel } from "@/workbench/evidence";

// --- reading the transcript ---------------------------------------------------------------------

const ORDER: Tally[] = ["searches", "captures", "reads", "grades", "claims", "notes", "ruled out"];
const ONE: Record<Tally, string> = { searches: "search", captures: "capture", reads: "source read", grades: "source graded", claims: "claim added", notes: "note added", "ruled out": "lead ruled out" };
const MANY: Record<Tally, string> = { searches: "searches", captures: "captures", reads: "sources read", grades: "sources graded", claims: "claims added", notes: "notes added", "ruled out": "leads ruled out" };

/** What a run did, counted: only steps that finished and succeeded. */
export function digest(parts: ChatPart[]): string[] {
  const n: Partial<Record<Tally, number>> = {};
  let failed = 0,
    drafts = 0,
    edits = 0;
  for (const p of parts) {
    if (p.type === "tool-editFiles" && p.state === "output-available") {
      if (p.input.changes.some((c) => c.path.includes("/drafts/"))) drafts++;
      else edits++;
    }
    if (p.type !== "tool-runCommand") continue;
    if (p.state === "output-error") {
      if (tallyOf(p.input.command)) failed++;
      continue;
    }
    if (p.state !== "output-available") continue;
    const t = tallyOf(p.input.command);
    if (t) n[t] = (n[t] ?? 0) + 1;
  }
  const bits = ORDER.filter((t) => n[t]).map((t) => `${n[t]} ${n[t] === 1 ? ONE[t] : MANY[t]}`);
  if (drafts) bits.push("draft written");
  if (edits) bits.push(`${edits} file${edits === 1 ? "" : "s"} edited`);
  if (failed) bits.push(`${failed} failed`);
  return bits;
}

function nowOf(parts: ChatPart[]): string {
  const now = [...parts].reverse().find((p) => (p.type === "reasoning" && p.text) || p.type === "tool-runCommand" || p.type === "tool-call");
  if (!now) return "Starting";
  if (now.type === "reasoning") return (now.text.split("\n").at(-1) ?? "").replace(/\*\*/g, "");
  if (now.type === "tool-runCommand") return plain(now.input.command).text;
  if (now.type === "tool-call") return now.input.title;
  return "Working";
}

const asking = (parts: ChatPart[]) => parts.filter((p) => "approval" in p && p.approval && p.state === "approval-requested");

/** The agent's state in a line: for the phone's bottom bar and the head of the dock. */
export function nowLine(messages: ChatMessage[], busy: boolean): { text: string; asking: boolean } {
  const last = messages.at(-1);
  const parts = last?.role === "assistant" ? last.parts : [];
  if (asking(parts).length) return { text: "Needs your approval to run a command", asking: true };
  if (!busy) {
    const report = parts.filter((p): p is Extract<ChatPart, { type: "text" }> => p.type === "text" && !!p.text.trim()).at(-1);
    return { text: report ? report.text.replace(/[*_`#>[\]]/g, "").split("\n")[0] : messages.length ? "Idle" : "Tell the agent what to look for", asking: false };
  }
  return { text: nowOf(parts) || "Working", asking: false };
}

// --- the ledger -------------------------------------------------------------------------------

type Ledger = { sources: string[]; claims: string[]; inquiry: { id?: string; text: string }[]; graded: number };

/** What a piece of work produced, from the notebook's trail since it began, and its searches. */
function ledgerOf(parts: ChatPart[], trail: TrailEvent[], since: string | undefined): Ledger {
  const ledger: Ledger = { sources: [], claims: [], inquiry: [], graded: 0 };
  const after = since ? Date.parse(since) - 1000 : NaN;
  if (Number.isFinite(after)) {
    for (const e of trail) {
      if (!e.by?.startsWith("agent:") || Date.parse(e.at) < after) continue;
      if (e.op === "source.add" && e.ref) ledger.sources.push(e.ref);
      else if (e.op === "claim.add" && e.ref) ledger.claims.push(e.ref);
      else if (e.op === "source.grade") ledger.graded++;
      else if ((e.op === "question.add" || e.op === "question.note") && e.ref) ledger.inquiry.push({ id: e.ref, text: e.text });
    }
  }
  for (const p of parts) {
    if (p.type === "tool-runCommand" && p.state === "output-available" && tallyOf(p.input.command) === "searches") ledger.inquiry.push({ text: plain(p.input.command).text });
  }
  ledger.sources = [...new Set(ledger.sources)];
  ledger.claims = [...new Set(ledger.claims)];
  return ledger;
}

function LedgerView({ ledger, live, running }: { ledger: Ledger; live: Live; running: boolean }) {
  const claims = live.picture?.snapshot.claims ?? [];
  const empty = !ledger.sources.length && !ledger.claims.length && !ledger.inquiry.length && !ledger.graded;
  if (empty) return <Small>{running ? "Nothing recorded in the notebook yet for this piece of work." : "Nothing new in the notebook from this piece of work."}</Small>;
  return (
    <dl className="grid gap-2 text-xs">
      {ledger.sources.length > 0 && (
        <div>
          <dt className="text-muted-foreground">Sources captured ({ledger.sources.length})</dt>
          <dd className="mt-1 flex flex-wrap gap-1">
            {ledger.sources.map((id) => (
              <Ref key={id} id={id} />
            ))}
          </dd>
        </div>
      )}
      {ledger.graded > 0 && (
        <div>
          <dt className="text-muted-foreground">Sources graded</dt>
          <dd className="tabular-nums">{ledger.graded}</dd>
        </div>
      )}
      {ledger.claims.length > 0 && (
        <div>
          <dt className="text-muted-foreground">Claims ({ledger.claims.length})</dt>
          <dd className="mt-1 space-y-1">
            {ledger.claims.map((id) => {
              const claim = claims.find((c) => c.id === id);
              const view = claim ? standingOf(claim, live.assessments) : null;
              const checks = view?.checks ?? [];
              const passed = checks.filter((c) => c.passed === true).length;
              return (
                <div key={id} className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                  <Ref id={id} />
                  {view && <StandingLabel view={view} bare />}
                  <span className="text-muted-foreground">{checks.length ? `${passed} of ${checks.length} checks passed` : view?.provisional ? "standards not run" : ""}</span>
                </div>
              );
            })}
          </dd>
        </div>
      )}
      {ledger.inquiry.length > 0 && (
        <div>
          <dt className="text-muted-foreground">Lines of inquiry</dt>
          <dd className="mt-1 space-y-0.5">
            {ledger.inquiry.slice(-6).map((line, i) => (
              <p key={i} className="line-clamp-2">
                {line.id && <Ref id={line.id} />} {line.text}
              </p>
            ))}
          </dd>
        </div>
      )}
    </dl>
  );
}

// --- the transcript ---------------------------------------------------------------------------

/**
 * One step of the agent's work: a message, a thought, a command (opened to show its output), an
 * edit, or an approval it is waiting on. Without `agent` (a transcript read elsewhere) an
 * approval is shown but answered only in the agent dock.
 */
export function Step({ part, agent }: { part: ChatPart; agent?: Agent }) {
  const [open, setOpen] = useState(false);
  if (part.type === "text") return part.text ? <Prose text={part.text} className="py-1 text-sm" /> : null;
  if (part.type === "reasoning") return part.text ? <p className="line-clamp-2 py-0.5 text-muted-foreground italic">{part.text.split("\n").at(-1)?.replace(/\*\*/g, "")}</p> : null;
  if (part.type === "data-error") return <ErrorBanner message={part.data.message} />;
  if (part.type === "data-notice") return <p className="py-0.5 text-muted-foreground">{part.data.message}</p>;
  if (part.type === "data-plan") return <PlanView steps={part.data.steps} />;
  if (part.type === "tool-call") return <p className="py-0.5">{part.state === "input-available" ? (part.input.runningTitle ?? part.input.title) : part.input.title}</p>;
  if (part.type === "tool-editFiles") return <p className="py-0.5">Edited {part.input.changes.map((c) => c.path.split("/").slice(-2).join("/")).join(", ") || "files"}</p>;
  const p = plain(part.input.command);
  const failed = part.state === "output-error";
  if (part.state === "approval-requested" && part.approval) {
    const approval = part.approval;
    if (!agent)
      return (
        <div className="my-1 space-y-1 rounded-md border p-2" role="group" aria-label="Approval needed">
          <p className="font-medium">Waiting for approval to run a command outside its usual limits</p>
          <code className="block font-mono text-[11px] break-all">{part.input.command}</code>
          <p className="text-muted-foreground">Answer it in the agent dock.</p>
        </div>
      );
    return (
      <div className="my-1 space-y-1.5 rounded-md border p-2" role="group" aria-label="Approval needed">
        <p className="font-medium">The agent wants to run a command outside its usual limits</p>
        <code className="block font-mono text-[11px] break-all">{part.input.command}</code>
        {approval.reason && <p className="text-muted-foreground">{approval.reason}</p>}
        <div className="flex gap-1.5">
          <Button size="sm" onClick={() => agent.approve(approval.id, "accept")}>Allow once</Button>
          <Button size="sm" variant="outline" onClick={() => agent.approve(approval.id, "decline")}>Decline</Button>
        </div>
      </div>
    );
  }
  return (
    <div className="py-0.5">
      <button type="button" className={cn("w-full text-left [overflow-wrap:anywhere] hover:underline", failed ? "text-destructive" : p.quiet ? "text-muted-foreground" : "text-foreground")} onClick={() => setOpen(!open)} aria-expanded={open}>
        {p.text}
        {failed && " (failed)"}
        {part.state === "output-denied" && " (declined)"}
        {part.state === "input-available" && <span className="text-muted-foreground"> · running</span>}
      </button>
      {open && (
        <pre className="mt-1 max-h-60 overflow-auto rounded-md bg-muted p-2 font-mono text-[11px] break-all whitespace-pre-wrap">
          $ {part.input.command}
          {"\n"}
          {part.output?.stdout}
        </pre>
      )}
    </div>
  );
}

/** The agent's plan, as numbered lines; done ones struck through. */
export function PlanView({ steps }: { steps: { title: string; status: string }[] }) {
  if (!steps.length) return null;
  return (
    <ol className="space-y-0.5">
      {steps.map((s, i) => (
        <li key={i} className={cn("flex gap-1.5", s.status === "done" && "text-muted-foreground line-through", s.status === "running" && "font-medium")}>
          <span className="w-4 shrink-0 text-right tabular-nums text-muted-foreground">{i + 1}.</span>
          <span>
            {s.title}
            {s.status === "running" && <span className="sr-only"> (in progress)</span>}
            {s.status === "done" && <span className="sr-only"> (done)</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** A disclosure with a quiet one-line summary. */
function Fold({ summary, children, defaultOpen = false }: { summary: React.ReactNode; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div>
      <button type="button" className="flex w-full items-baseline gap-1 text-left text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ChevronRight className={cn("size-3 shrink-0 self-center transition-transform", open && "rotate-90")} aria-hidden="true" />
        <span className="min-w-0">{summary}</span>
      </button>
      {open && <div className="mt-1 ml-1 space-y-0.5 border-l pl-3">{children}</div>}
    </div>
  );
}

/** One piece of work: now, the plan, what it produced, its report, and the folded steps. */
function Work({ message, since, running, live, agent, trail, current }: { message: ChatMessage; since?: string; running: boolean; live: Live; agent: Agent; trail: TrailEvent[]; current: boolean }) {
  const parts = message.parts;
  const texts = parts.filter((p) => p.type === "text" && p.text.trim());
  const report = !running ? (texts.at(-1) as Extract<ChatPart, { type: "text" }> | undefined) : undefined;
  const plan = [...parts].reverse().find((p): p is Extract<ChatPart, { type: "data-plan" }> => p.type === "data-plan");
  const steps = parts.filter((p) => p !== report && p.type !== "data-error" && p.type !== "data-notice" && p.type !== "data-plan");
  const notices = parts.filter((p) => p.type === "data-error" || p.type === "data-notice");
  const bits = digest(parts);
  const ledger = useMemo(() => ledgerOf(parts, trail, since), [parts, trail, since]);
  return (
    <div className="space-y-2">
      {asking(parts).map((p, i) => (
        <Step key={`ask${i}`} part={p} agent={agent} />
      ))}
      {plan && plan.data.steps.length > 0 && (
        <section aria-label="Plan" className="space-y-1">
          <h4 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Plan</h4>
          <PlanView steps={plan.data.steps} />
        </section>
      )}
      {current && (
        <section aria-label="What this work has produced" className="space-y-1">
          <h4 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{running ? "Produced so far" : "Produced"}</h4>
          <LedgerView ledger={ledger} live={live} running={running} />
        </section>
      )}
      {notices.map((p, i) => (
        <Step key={`n${i}`} part={p} agent={agent} />
      ))}
      {report && (
        <section aria-label="Report" className="rounded-md bg-muted/50 px-2.5 py-2">
          <Prose text={report.text} className="text-sm" />
        </section>
      )}
      {steps.length > 0 && (
        <Fold summary={<>{bits.length ? bits.join(", ") : running ? "Getting oriented" : "Read the notebook, changed nothing"} <span className="text-muted-foreground">· {steps.length} step{steps.length === 1 ? "" : "s"}</span></>}>
          {steps.map((p, i) => (
            <Step key={i} part={p} agent={agent} />
          ))}
        </Fold>
      )}
    </div>
  );
}

/** Pair each of the person's messages with the agent's work that answered it. */
function exchanges(messages: ChatMessage[]): { ask?: ChatMessage; work?: ChatMessage }[] {
  const out: { ask?: ChatMessage; work?: ChatMessage }[] = [];
  for (const m of messages) {
    if (m.role === "user") out.push({ ask: m });
    else if (out.length && !out.at(-1)!.work) out.at(-1)!.work = m;
    else out.push({ work: m });
  }
  return out;
}

const textOf = (m?: ChatMessage) => (m ? m.parts.map((p) => (p.type === "text" ? p.text : "")).join("") : "");

// --- the dock ---------------------------------------------------------------------------------

export function AgentDock() {
  const wb = useWorkbench();
  if (!wb) return <Small>Open a notebook to work with its agent.</Small>;
  return <Dock live={wb.live} />;
}

function Dock({ live }: { live: Live }) {
  const agent = useAgent(live);
  const total = live.picture?.trail.total ?? 0;
  // The recent trail, for the ledger: the picture carries only its last few entries.
  // The window starts on a multiple of 100, so its address (and ETag) holds while entries arrive.
  const from = Math.floor(Math.max(0, total - 200) / 100) * 100;
  const tail = useLive<Page<TrailEvent>>(total ? `${live.base}/trail?limit=300&offset=${from}` : null);
  const trail = tail.data?.items ?? live.picture?.trail.recent ?? [];
  const all = exchanges(agent.messages);
  const latest = all.at(-1);
  const earlier = all.slice(0, -1);
  const now = nowLine(agent.messages, agent.busy);
  return (
    <div className="space-y-4 text-xs">
      <div className="space-y-1" aria-live="polite">
        <p className="flex items-center gap-1.5 font-medium">
          <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-full", agent.busy ? "animate-pulse bg-foreground" : now.asking ? "bg-destructive" : "border border-muted-foreground")} />
          {agent.busy ? "Working" : now.asking ? "Waiting for you" : "Idle"}
          {agent.queued.length > 0 && <span className="font-normal text-muted-foreground">· {agent.queued.length} queued</span>}
        </p>
        {(agent.busy || now.asking) && <p className="line-clamp-3 [overflow-wrap:anywhere]">{now.text}</p>}
      </div>
      {live.stream !== "connected" && <p className="text-muted-foreground">Reconnecting to the agent. Anything you type stays here.</p>}

      {!latest ? (
        <Small>The agent does the legwork in this notebook: it searches, captures, reads and grades sources, and adds claims. The desk's standards settle what they can; what needs a person comes to you. Tell it what to look for.</Small>
      ) : (
        <section aria-label="Current work" className="space-y-2">
          {latest.ask && <YouSaid message={latest.ask} />}
          {latest.work ? (
            <Work message={latest.work} since={latest.ask?.at} running={agent.busy} live={live} agent={agent} trail={trail} current />
          ) : null}
        </section>
      )}

      <Composer agent={agent} />

      {agent.queued.length > 0 && (
        <section aria-label="Queued messages" className="space-y-1">
          <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Queued for when this work ends</h3>
          <ul className="space-y-1">
            {agent.queued.map((q, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="min-w-0 flex-1 line-clamp-2">{q}</span>
                <Button size="xs" variant="ghost" onClick={() => agent.unqueue(i)} aria-label={`Remove queued message ${i + 1}`}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {earlier.length > 0 && (
        <section aria-label="Earlier in this conversation" className="space-y-1.5">
          <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Earlier ({earlier.length})</h3>
          {earlier
            .slice()
            .reverse()
            .map((x, i) => (
              <Fold key={x.ask?.id ?? x.work?.id ?? i} summary={<span className="line-clamp-1">{textOf(x.ask) || "The agent, unprompted"}</span>}>
                {x.ask?.at && <p className="text-muted-foreground">{stamp(x.ask.at)}</p>}
                {x.work ? <Work message={x.work} running={false} live={live} agent={agent} trail={trail} current={false} /> : <Small>No reply.</Small>}
              </Fold>
            ))}
        </section>
      )}

      <Runs agent={agent} live={live} />
    </div>
  );
}

function YouSaid({ message }: { message: ChatMessage }) {
  return (
    <p className="text-muted-foreground">
      <span className="font-medium text-foreground">{message.steer ? "You steered" : "You"}</span>
      {message.at && <> · {stamp(message.at)}</>}
      <span className="mt-0.5 block text-sm whitespace-pre-wrap text-foreground [overflow-wrap:anywhere]">{textOf(message)}</span>
    </p>
  );
}

function Composer({ agent }: { agent: Agent }) {
  const id = useId();
  const [text, setText] = useState("");
  const [mode, setMode] = useState<Mode>("thorough");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const send = async (how: "send" | "queue") => {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    setError("");
    try {
      await (how === "queue" ? agent.queue : agent.send)(message, mode);
      setText((previous) => (previous.trim() === message ? "" : previous));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The message did not reach the agent.");
    } finally {
      setBusy(false);
    }
  };
  const act = async (what: () => Promise<unknown>) => {
    setError("");
    try {
      await what();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not work.");
    }
  };
  return (
    <form
      className="space-y-1.5"
      onSubmit={(event) => {
        event.preventDefault();
        send("send");
      }}
    >
      <label htmlFor={`${id}-text`} className="sr-only">
        Message the agent
      </label>
      <textarea
        id={`${id}-text`}
        rows={3}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && !event.nativeEvent.isComposing) {
            event.preventDefault();
            send("send");
          }
        }}
        placeholder={agent.busy ? "Redirect the work in progress, or queue what comes next" : "Tell the agent what to look for"}
        className="w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-1.5 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
      />
      <ErrorBanner message={error} />
      <div className="flex flex-wrap items-center gap-1.5">
        <label className="sr-only" htmlFor={`${id}-mode`}>
          How much effort
        </label>
        <NativeSelect id={`${id}-mode`} size="sm" value={mode} onChange={(event) => setMode(event.target.value as Mode)} title="Thorough for an open line of inquiry; Quick for a follow-up or a single check">
          <NativeSelectOption value="thorough">Thorough</NativeSelectOption>
          <NativeSelectOption value="quick">Quick</NativeSelectOption>
        </NativeSelect>
        <span className="flex-1" />
        {agent.busy ? (
          <>
            <Button type="button" size="sm" variant="outline" disabled={!text.trim() || busy} onClick={() => send("queue")} title="Send this when the current work ends">
              Queue
            </Button>
            <Button type="submit" size="sm" disabled={!text.trim() || busy} title="Change what the agent is doing right now">
              Steer now
            </Button>
          </>
        ) : (
          <Button type="submit" size="sm" disabled={!text.trim() || busy}>
            {busy ? "Sending…" : "Send"}
          </Button>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {agent.busy && (
          <Button type="button" size="xs" variant="outline" onClick={() => act(agent.interrupt)}>
            <Square aria-hidden="true" /> Stop
          </Button>
        )}
        {!agent.busy && agent.messages.length > 0 && (
          <Button type="button" size="xs" variant="ghost" onClick={() => act(agent.startOver)} title="Forget this conversation. The notebook keeps everything it recorded.">
            <Undo2 aria-hidden="true" /> Start over
          </Button>
        )}
      </div>
    </form>
  );
}

function Runs({ agent, live }: { agent: Agent; live: Live }) {
  const runs: RunView[] = agent.runs;
  if (!runs.length) return null;
  return (
    <section aria-label="Assignment runs" className="space-y-1.5">
      <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Runs ({runs.length})</h3>
      {runs.map((run) => {
        const work = [...run.messages].reverse().find((m) => m.role === "assistant");
        return (
          <Fold
            key={run.id}
            summary={
              <span className="inline-flex flex-wrap gap-x-2">
                <span className="font-mono">{run.id}</span>
                <span className={cn(run.state === "failed" && "text-destructive")}>{run.state}</span>
                {run.busy && <span>· {nowOf(work?.parts ?? [])}</span>}
              </span>
            }
          >
            {run.error && <ErrorBanner message={run.error} />}
            {work ? <Work message={work} running={run.busy} live={live} agent={agent} trail={[]} current={false} /> : <Small>Nothing yet.</Small>}
          </Fold>
        );
      })}
    </section>
  );
}

/** The one line the phone's bottom bar shows. */
export function AgentSummary({ live }: { live: Live }) {
  const agent = useAgent(live);
  const now = nowLine(agent.messages, agent.busy);
  return <>{agent.busy ? `Working · ${now.text}` : now.text}</>;
}
