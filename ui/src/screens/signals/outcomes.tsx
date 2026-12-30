// What to do with a signal: watch, route, close, reopen, or (an editor) commission. Each one
// is one act with the words it needs. Watching and closing are respectable outcomes: most
// leads should end there.
import { useState } from "react";
import { Eye, Route as RouteIcon, RotateCcw, ClipboardCheck, Archive } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorBanner, Small } from "@/components/shell";
import { command } from "@/lib/transport";
import { CommissionForm, type DraftResult } from "@/screens/commission/form";
import type { Commission } from "@/screens/commission/logic";
import { Field, Input, TextArea, useAct } from "@/screens/forms/parts";
import { ACTION_WORDS, inDays, type Recommendation, type Signal } from "./logic";
import { nbHref } from "@/workbench/routes";

type Open = "watch" | "route" | "close" | "reopen" | "commission" | null;

export function Outcomes({ signal, today, editor, suggested, startWith }: { signal: Signal; today: string; editor: boolean; suggested?: Recommendation | null; startWith?: Open }) {
  const [open, setOpen] = useState<Open>(startWith ?? null);
  const s = signal;
  if (s.state === "commissioned")
    return (
      <p className="text-sm">
        This signal became a notebook.{" "}
        {s.notebook && (
          <>
            <a className="underline underline-offset-2" href={nbHref(s.notebook, "commission")}>
              Read its commission
            </a>
            , or{" "}
            <a className="underline underline-offset-2" href={nbHref(s.notebook, "claims")}>
              open the notebook
            </a>
            .
          </>
        )}
      </p>
    );
  const can = { watch: s.state !== "closed", route: s.state !== "closed", close: s.state !== "closed", reopen: s.state !== "observed", commission: s.state !== "closed" };
  const mark = (what: Recommendation["action"]) => (suggested?.action === what ? " (suggested)" : "");
  const toggle = (what: Exclude<Open, null>) => setOpen(open === what ? null : what);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {can.watch && (
          <Button size="sm" variant={open === "watch" ? "secondary" : "outline"} aria-expanded={open === "watch"} onClick={() => toggle("watch")}>
            <Eye aria-hidden="true" /> {s.state === "watching" ? "Change the watch" : "Watch it"}
            {mark("watch")}
          </Button>
        )}
        {can.route && (
          <Button size="sm" variant={open === "route" ? "secondary" : "outline"} aria-expanded={open === "route"} onClick={() => toggle("route")}>
            <RouteIcon aria-hidden="true" /> Route it{mark("route")}
          </Button>
        )}
        {can.close && (
          <Button size="sm" variant={open === "close" ? "secondary" : "outline"} aria-expanded={open === "close"} onClick={() => toggle("close")}>
            <Archive aria-hidden="true" /> Close it{mark("close")}
          </Button>
        )}
        {can.reopen && (
          <Button size="sm" variant={open === "reopen" ? "secondary" : "outline"} aria-expanded={open === "reopen"} onClick={() => toggle("reopen")}>
            <RotateCcw aria-hidden="true" /> Reopen it
          </Button>
        )}
        {can.commission && (
          <Button
            size="sm"
            variant={open === "commission" ? "secondary" : "default"}
            aria-expanded={open === "commission"}
            disabled={!editor}
            title={editor ? undefined : "Commissioning is an editor's act"}
            onClick={() => toggle("commission")}
          >
            <ClipboardCheck aria-hidden="true" /> Commission it{mark("commission")}
          </Button>
        )}
      </div>
      {!editor && can.commission && <Small>Commissioning opens a notebook and is an editor's act. Ask an editor if this one should become a pursuit.</Small>}
      {open === "watch" && <Watch signal={s} today={today} suggested={suggested} onDone={() => setOpen(null)} />}
      {open === "route" && <RouteForm signal={s} suggested={suggested} onDone={() => setOpen(null)} />}
      {open === "close" && <Close signal={s} suggested={suggested} onDone={() => setOpen(null)} />}
      {open === "reopen" && <Reopen signal={s} onDone={() => setOpen(null)} />}
      {open === "commission" && editor && <CommissionHere signal={s} />}
    </div>
  );
}

function Panel({ children, help, error }: { children: React.ReactNode; help: string; error: string }) {
  return (
    <div className="space-y-2.5 rounded-md border bg-muted/30 p-3">
      <Small className="max-w-prose">{help}</Small>
      {children}
      <ErrorBanner message={error} />
    </div>
  );
}

const reasonOf = (suggested: Recommendation | null | undefined, action: Recommendation["action"]) => (suggested?.action === action ? suggested.reason : "");

function Watch({ signal, today, suggested, onDone }: { signal: Signal; today: string; suggested?: Recommendation | null; onDone: () => void }) {
  const [note, setNote] = useState(signal.watch?.note ?? reasonOf(suggested, "watch"));
  const [until, setUntil] = useState(signal.watch?.until ?? "");
  const { busy, error, run } = useAct();
  return (
    <Panel help="Watching is a respectable outcome. It keeps a lead that is not ready to pursue, and says what would make it worth a second look. Nothing is spent on it until then." error={error}>
      <form
        className="space-y-2.5"
        onSubmit={async (event) => {
          event.preventDefault();
          if (await run("watch", () => command("signal-watch", { id: signal.id, note, ...(until ? { until } : {}) }))) onDone();
        }}
      >
        <Field label="What would make this worth a second look?">{(p) => <TextArea {...p} rows={2} required value={note} onChange={(event) => setNote(event.target.value)} />}</Field>
        <Field label="Look again on (optional)">
          {(p) => (
            <div className="flex flex-wrap items-center gap-1.5">
              <Input {...p} type="date" className="w-40" value={until} onChange={(event) => setUntil(event.target.value)} />
              {[
                ["in 2 weeks", 14],
                ["in a month", 30],
                ["in 3 months", 91],
              ].map(([label, days]) => (
                <Button key={label as string} type="button" size="xs" variant="outline" onClick={() => setUntil(inDays(today, days as number))}>
                  {label}
                </Button>
              ))}
            </div>
          )}
        </Field>
        <Button type="submit" size="sm" disabled={Boolean(busy) || !note.trim()}>
          {busy ? "Saving…" : "Keep watching it"}
        </Button>
      </form>
    </Panel>
  );
}

function RouteForm({ signal, suggested, onDone }: { signal: Signal; suggested?: Recommendation | null; onDone: () => void }) {
  const [to, setTo] = useState(signal.routed?.to ?? "");
  const [note, setNote] = useState(signal.routed?.note ?? reasonOf(suggested, "route"));
  const { busy, error, run } = useAct();
  return (
    <Panel help="Routing hands the lead to someone better placed: a colleague, another desk, a beat. Say where it went so it can be found again." error={error}>
      <form
        className="space-y-2.5"
        onSubmit={async (event) => {
          event.preventDefault();
          if (await run("route", () => command("signal-route", { id: signal.id, to, note }))) onDone();
        }}
      >
        <Field label="Who or where is it going to?">{(p) => <Input {...p} required value={to} onChange={(event) => setTo(event.target.value)} />}</Field>
        <Field label="A note for them (optional)">{(p) => <TextArea {...p} rows={2} value={note} onChange={(event) => setNote(event.target.value)} />}</Field>
        <Button type="submit" size="sm" disabled={Boolean(busy) || !to.trim()}>
          {busy ? "Saving…" : "Route it"}
        </Button>
      </form>
    </Panel>
  );
}

function Close({ signal, suggested, onDone }: { signal: Signal; suggested?: Recommendation | null; onDone: () => void }) {
  const [reason, setReason] = useState(reasonOf(suggested, "close"));
  const { busy, error, run } = useAct();
  return (
    <Panel help="Closing is a respectable outcome, and most leads should end here. The reason is kept, so nobody chases it again without knowing. It can be reopened." error={error}>
      <form
        className="space-y-2.5"
        onSubmit={async (event) => {
          event.preventDefault();
          if (await run("close", () => command("signal-close", { id: signal.id, reason }))) onDone();
        }}
      >
        <Field label="Why is it closed?">{(p) => <TextArea {...p} rows={2} required value={reason} onChange={(event) => setReason(event.target.value)} />}</Field>
        <Button type="submit" size="sm" disabled={Boolean(busy) || !reason.trim()}>
          {busy ? "Saving…" : "Close it"}
        </Button>
      </form>
    </Panel>
  );
}

function Reopen({ signal, onDone }: { signal: Signal; onDone: () => void }) {
  const [note, setNote] = useState("");
  const { busy, error, run } = useAct();
  return (
    <Panel help="Reopening puts it back among the new signals, with its history kept." error={error}>
      <form
        className="space-y-2.5"
        onSubmit={async (event) => {
          event.preventDefault();
          if (await run("reopen", () => command("signal-reopen", { id: signal.id, note }))) onDone();
        }}
      >
        <Field label="What changed? (optional)">{(p) => <TextArea {...p} rows={2} value={note} onChange={(event) => setNote(event.target.value)} />}</Field>
        <Button type="submit" size="sm" disabled={Boolean(busy)}>
          {busy ? "Saving…" : "Reopen it"}
        </Button>
      </form>
    </Panel>
  );
}

function CommissionHere({ signal }: { signal: Signal }) {
  const initial: Partial<Commission> = {
    question: /\?\s*$/.test(signal.text) ? signal.text : "",
    reopen_when: signal.watch?.note ? [signal.watch.note] : [],
  };
  return (
    <div className="rounded-md border bg-muted/30 p-3">
      <CommissionForm
        initial={initial}
        draft={async () => (await command("signal-draft", { id: signal.id, what: "commission" }, { invalidate: false })) as unknown as DraftResult}
        save={async (body) => {
          const out = await command("signal-commission", { id: signal.id, ...body });
          location.hash = nbHref(String(out.slug), "commission");
        }}
        saveLabel="Commission it: open the notebook"
        intro={
          <Small className="max-w-prose">
            Commissioning opens a notebook for this question and records the terms below. You can also tighten the desk's standards for it below; it can never loosen them.
          </Small>
        }
      />
    </div>
  );
}

export { ACTION_WORDS };
