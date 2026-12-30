// The domain parts every workbench screen uses, built only from the template's primitives and
// theme tokens (the mapping from meaning to token is `tones.ts`):
//
//   Ref       an id chip for a claim, source, question, passage, reader question, beat or card;
//             it shows what the id is now (a claim's standing, a source's grade) and opens it
//   Standing  established / probable / contested / not established, with how it was settled
//   Way       how an item was settled: by standard, by default, by sample, by a person, waiting
//   Grade     a source's grade letter
//   By        whose hand: a person, an agent, or a standard
//   Prose     notebook Markdown, with [C3]-style references as Refs, in the reading face
//   Quote     a quoted passage, its source, and whether it matches the held copy
//   Check     one deterministic check and its result
//
// Each says plainly when it has nothing to show.
import React, { useState } from "react";
import { Markdown } from "@/logic/markdown";
import { Bot, CircleCheck, CircleDashed, CircleHelp, CircleX, Dices, Hourglass, Ruler, User } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { href } from "@/lib/route";
import { fromLegacy, localPassage } from "@/logic/reading";
import { notebookRefs, quotedMarkdown } from "@/logic/prose-refs";
import { SETTLED_LABEL, SETTLED_MEANING, STANDING_LABEL, STANDING_MEANING, type Settled, type StandingView } from "@/logic/standing";
import type { Check as CheckRecord } from "@/logic/types";
import { READABLE, kindOf, useWorkbench, type RefKind, type RefStatus } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { CHECK_TONE, GRADE_TONE, HAND_TONE, STANDING_CHIP, STANDING_MARK, STANDING_TEXT, type StandingKey } from "@/workbench/tones";

// --- standing ---------------------------------------------------------------------------------

/** The shape that stands for a standing. Decorative: the word always accompanies it. */
export function Mark({ standing, className }: { standing: StandingKey; className?: string }) {
  return <span aria-hidden="true" className={cn("inline-block shrink-0", STANDING_MARK[standing], className)} />;
}

const WAY_ICON: Record<Settled, typeof Ruler> = {
  standard: Ruler,
  default: Bot,
  sample: Dices,
  person: User,
  waiting: Hourglass,
  unknown: CircleHelp,
};

/** How an item was settled, as an icon and words. */
export function Way({ settled, className }: { settled: Settled; className?: string }) {
  const Icon = WAY_ICON[settled];
  return (
    <span className={cn("inline-flex items-center gap-1 whitespace-nowrap", settled === "waiting" ? "font-medium text-foreground" : "text-muted-foreground", className)}>
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      {SETTLED_LABEL[settled]}
    </span>
  );
}

/** A standing word with its mark, and (unless `bare`) how it was settled. Presentational. */
export function StandingLabel({ view, bare, className }: { view: StandingView; bare?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-x-2 gap-y-0.5", className)}>
      <span className={cn("inline-flex items-center gap-1.5 font-medium whitespace-nowrap", STANDING_TEXT[view.standing])}>
        <Mark standing={view.standing} />
        {STANDING_LABEL[view.standing]}
      </span>
      {!bare && <Way settled={view.settled} />}
    </span>
  );
}

/** One line for a tooltip or a screen reader: what the standing means here and why. */
export function standingSentence(view: StandingView): string {
  const reason = view.why || view.reasons[0];
  return [
    `${STANDING_LABEL[view.standing]}. ${SETTLED_LABEL[view.settled]}${view.rule ? ` (${view.rule})` : ""}.`,
    reason,
    view.provisional ? "Provisional: read from flip's status; the desk's standards are not available." : "",
  ]
    .filter(Boolean)
    .join(" ");
}

/**
 * Wrap an interactive element (the row's details toggle, a chip) so its standing and reason
 * show on hover and on keyboard focus. The child must be focusable.
 */
export function StandingTip({ view, children }: { view: StandingView; children: React.ReactElement }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent side="top" align="start" className="max-w-sm flex-col items-start gap-1 text-left">
        <span className="font-medium">
          {STANDING_LABEL[view.standing]} · {SETTLED_LABEL[view.settled]}
        </span>
        <span>{view.why || view.reasons[0] || STANDING_MEANING[view.standing]}</span>
      </TooltipContent>
    </Tooltip>
  );
}

/** A standing with its mark and how it was settled; its reason on hover and focus. */
export function Standing({ view }: { view: StandingView }) {
  return (
    <StandingTip view={view}>
      <button type="button" className="rounded-sm text-left text-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-label={standingSentence(view)}>
        <StandingLabel view={view} />
      </button>
    </StandingTip>
  );
}

/** The details row under a claim: why it stands where it does, under which rule, the checks, what is next. */
export function StandingDetails({ view }: { view: StandingView }) {
  return (
    <div className="grid gap-3 text-sm sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="min-w-0 space-y-1.5">
        <p className="text-xs text-muted-foreground">
          {STANDING_MEANING[view.standing]} {SETTLED_MEANING[view.settled]}
        </p>
        {view.reasons.length ? (
          <ul className="list-disc space-y-1 pl-4">
            {view.reasons.map((reason, index) => (
              <li key={index}>
                <Prose text={reason} inline />
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground">No reasons are recorded.</p>
        )}
        {view.why && <p className="text-sm"><span className="font-medium">Why a person must look: </span>{view.why}</p>}
        {view.next && <p className="text-sm"><span className="font-medium">Next: </span><Prose text={view.next} inline /></p>}
        {view.provisional && <p className="text-xs text-muted-foreground">Provisional. Read from flip's status because the desk's standards are not available on this server.</p>}
      </div>
      <div className="min-w-0 space-y-1.5">
        <p className="text-xs text-muted-foreground">{view.rule ? <>Rule <code className="font-mono">{view.rule}</code></> : "No rule decided this."}</p>
        {view.checks.length ? (
          <ul className="space-y-1">
            {view.checks.map((check, index) => (
              <li key={index}>
                <Check check={check} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-muted-foreground">{view.provisional ? "No checks: the standards did not run." : "No checks were recorded."}</p>
        )}
      </div>
    </div>
  );
}

// --- checks, grades, hands ----------------------------------------------------------------

/** One deterministic check: passed, failed, or could not be run, and what it found. */
export function Check({ check }: { check: CheckRecord }) {
  const state = check.passed === true ? "passed" : check.passed === false ? "failed" : "unrun";
  const Icon = state === "passed" ? CircleCheck : state === "failed" ? CircleX : CircleDashed;
  const word = state === "passed" ? "Passed" : state === "failed" ? "Failed" : "Could not run";
  return (
    <span className="flex items-start gap-1.5 text-sm">
      <Icon className={cn("mt-0.5 size-3.5 shrink-0", CHECK_TONE[state])} aria-hidden="true" />
      <span className="min-w-0">
        <span className={cn("font-medium", CHECK_TONE[state])}>{word}</span> <span className="font-mono text-xs">{check.name}</span>
        {check.detail && <span className="block text-xs text-muted-foreground"><Prose text={check.detail} inline /></span>}
      </span>
    </span>
  );
}

/** A source's grade as a letter. `?` is "not graded yet". */
export function Grade({ grade, className }: { grade: string | null | undefined; className?: string }) {
  const g = grade && GRADE_TONE[grade] ? grade : "?";
  const label = g === "?" ? "Not graded" : `Grade ${g}`;
  return (
    <span role="img" aria-label={label} title={label} className={cn("inline-grid size-4 shrink-0 place-items-center rounded-[3px] border font-mono text-[10px] leading-none font-semibold", GRADE_TONE[g], className)}>
      <span aria-hidden="true">{g}</span>
    </span>
  );
}

type Hand = { kind: "person" | "agent" | "standard" | "unknown"; name: string };

const POLICY_NAMES: Record<string, string> = {
  "research-in-scope": "research inside the commission",
  reported: "close a run that reported a finding",
  "auto-suggest": "propose from the gaps",
};

/** A desk policy's plain name: `policy:research-in-scope@1` -> "the desk's policy: research inside the commission". */
export function policyName(id: string): string {
  if (id === "tool:stringer-policy") return "the desk's policy";
  const name = id.replace(/^policy:/, "").replace(/@\d+$/, "");
  return `the desk's policy: ${POLICY_NAMES[name] ?? name.replace(/-/g, " ")}`;
}

export function handOf(actor: string | null | undefined): Hand {
  const value = actor ?? "";
  if (value.startsWith("policy:") || value === "tool:stringer-policy") return { kind: "standard", name: policyName(value) };
  if (value.startsWith("human:")) return { kind: "person", name: value.slice(6) };
  if (value.startsWith("agent:")) return { kind: "agent", name: value.slice(6) };
  if (value.startsWith("tool:")) return { kind: "standard", name: value.slice(5) };
  return { kind: "unknown", name: value };
}

const HAND_ICON = { person: User, agent: Bot, standard: Ruler } as const;
const HAND_WORD = { person: "person", agent: "agent", standard: "standard" } as const;

/** Whose hand: a person, an agent or a standard, as a mark and a name; never colour alone. */
export function By({ by, className }: { by: string | null | undefined; className?: string }) {
  const hand = handOf(by);
  if (!hand.name) return <span className="text-muted-foreground">not recorded</span>;
  if (hand.kind === "unknown") return <span className={className}>{hand.name}</span>;
  const Icon = HAND_ICON[hand.kind];
  return (
    <span className={cn("inline-flex items-center gap-1 whitespace-nowrap", HAND_TONE[hand.kind], className)} title={by ?? undefined}>
      <Icon className="size-3 shrink-0" aria-hidden="true" />
      <span className="sr-only">{HAND_WORD[hand.kind]} </span>
      {hand.name}
    </span>
  );
}

// --- references ------------------------------------------------------------------------------

/** Where an id the reader cannot open is held: a notebook screen, with the id in the address. */
const SCREEN_FOR: Partial<Record<RefKind, string>> = {
  "reader question": "audience",
  audience: "audience",
  beat: "outline",
  projection: "outline",
  event: "chronology",
  person: "cast",
  organisation: "cast",
  relationship: "cast",
};

/** The address that holds an id the reader does not open, or null. */
export function refHref(slug: string, id: string, kind: RefKind = kindOf(id)): string | null {
  if (kind === "card") return href("runs", [id], { nb: slug });
  if (kind === "signal") return href("signals", [], { open: id });
  const screen = SCREEN_FOR[kind];
  return screen ? nbHref(slug, screen as never, [id]) : null;
}

const KIND_WORD: Record<RefKind, string> = {
  claim: "Claim",
  source: "Source",
  question: "Question",
  decision: "Decision",
  passage: "Transcript passage",
  extract: "Extracted passage",
  "reader question": "Reader question",
  audience: "Audience",
  beat: "Beat",
  projection: "Projection",
  card: "Board card",
  signal: "Signal",
  event: "Event",
  person: "Person",
  organisation: "Organisation",
  relationship: "Relationship",
  unknown: "Reference",
};

/** What a chip says to a screen reader and in its tooltip. */
function describe(id: string, kind: RefKind, status: RefStatus | null): string {
  if (!status) return READABLE.includes(kind) && kind !== "passage" && kind !== "extract" ? `${KIND_WORD[kind]} ${id}, not in this notebook` : `${KIND_WORD[kind]} ${id}`;
  switch (status.kind) {
    case "claim":
      return `Claim ${id}: ${standingSentence(status.standing)}`;
    case "source":
      return `Source ${id}, ${status.source.grade === "?" ? "not graded" : `grade ${status.source.grade}`}: ${status.source.title}${status.opened ? ". Opened by you" : ". Not opened by you"}`;
    case "question":
      return `Question ${id}, ${status.question.status}: ${status.question.text}`;
    case "decision":
      return `Decision ${id}: ${status.text}`;
  }
}

const chip =
  "inline-flex h-5 max-w-full shrink-0 items-center gap-1 rounded-sm border bg-background px-1 align-baseline font-mono text-[11px] leading-none font-medium whitespace-nowrap text-foreground hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

/**
 * An id chip. A claim shows its standing (mark and frame), a source its grade; the accessible
 * name and the tooltip say it in words. A claim, source, question, decision or passage opens
 * in the reader; a reader question, beat, projection or card links to the screen that holds it.
 */
export function Ref({ id, className }: { id: string; className?: string }) {
  const wb = useWorkbench();
  const kind = kindOf(id);
  const base = id.split("§")[0];
  const status = wb ? wb.statusOf(kind === "passage" || kind === "extract" ? id : base) : null;
  const label = describe(id, kind, status);
  const missing = wb && READABLE.includes(kind) && kind !== "passage" && kind !== "extract" && !status;
  const look = cn(
    chip,
    status?.kind === "claim" && STANDING_CHIP[status.standing.standing],
    missing && "border-dashed text-muted-foreground",
    className,
  );
  const inner = (
    <>
      {status?.kind === "claim" && <Mark standing={status.standing.standing} className="scale-90" />}
      <span>{id}</span>
      {status?.kind === "source" && <Grade grade={status.source.grade} className="size-3.5 border-0 text-[9px]" />}
    </>
  );
  if (!wb || missing) {
    return (
      <span className={look} title={label} aria-label={label} role="img">
        {inner}
      </span>
    );
  }
  if (!READABLE.includes(kind)) {
    const to = refHref(wb.slug, id, kind);
    return to ? (
      <a href={to} className={look} title={label} aria-label={label}>
        {inner}
      </a>
    ) : (
      <span className={look} title={label}>
        {inner}
      </span>
    );
  }
  return (
    <button
      type="button"
      className={look}
      title={label}
      aria-label={`${label}. Open`}
      onClick={(event) => {
        event.stopPropagation();
        wb.open({ kind: kind as "claim", id: kind === "passage" ? id : base });
      }}
    >
      {inner}
    </button>
  );
}

/** Several ids, or a plain note that there are none. */
export function Refs({ ids, none = "None" }: { ids: string[] | null | undefined; none?: string }) {
  if (!ids?.length) return <span className="text-xs text-muted-foreground">{none}</span>;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {ids.map((id) => (
        <Ref key={id} id={id} />
      ))}
    </span>
  );
}

// --- prose -----------------------------------------------------------------------------------

function NotebookLink({ href: link, children }: { href?: string; children?: React.ReactNode }) {
  const wb = useWorkbench();
  if (link?.startsWith("#ref-")) return <Ref id={decodeURIComponent(link.slice(5))} />;
  const passage = wb ? localPassage(link, location.href) : null;
  // A link written by the first version (`?nb=…&view=…`) opens the same thing at its new address.
  const legacy = link && /^\?|^\/\?/.test(link) ? fromLegacy(link.slice(link.indexOf("?"))) : null;
  const target = legacy ?? link;
  const local = target?.startsWith("#");
  return (
    <a
      href={target}
      {...(local ? {} : { target: "_blank", rel: "noreferrer noopener" })}
      onClick={(event) => {
        if (passage && wb && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
          event.preventDefault();
          wb.open(passage);
        }
      }}
    >
      {children}
    </a>
  );
}

const prose = cn(
  "font-serif text-[15px] leading-relaxed text-foreground [overflow-wrap:anywhere]",
  "[&_p]:my-2 [&_p:first-child]:mt-0 [&_p:last-child]:mb-0",
  "[&_h1]:mt-4 [&_h1]:mb-2 [&_h1]:font-sans [&_h1]:text-base [&_h1]:font-semibold [&_h2]:mt-4 [&_h2]:mb-1.5 [&_h2]:font-sans [&_h2]:text-sm [&_h2]:font-semibold [&_h3]:mt-3 [&_h3]:mb-1 [&_h3]:font-sans [&_h3]:text-sm [&_h3]:font-medium",
  "[&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-0.5",
  "[&_a]:underline [&_a]:underline-offset-2 [&_strong]:font-semibold",
  "[&_code]:rounded-sm [&_code]:bg-muted [&_code]:px-1 [&_code]:font-mono [&_code]:text-[0.8em] [&_pre]:my-2 [&_pre]:overflow-x-auto [&_pre]:rounded-md [&_pre]:bg-muted [&_pre]:p-2 [&_pre_code]:bg-transparent [&_pre_code]:p-0",
  "[&_blockquote]:my-2 [&_blockquote]:rounded-md [&_blockquote]:bg-muted/50 [&_blockquote]:px-3 [&_blockquote]:py-2",
  "[&_table]:my-2 [&_table]:w-full [&_table]:border-collapse [&_table]:font-sans [&_table]:text-xs [&_td]:border-b [&_td]:px-2 [&_td]:py-1 [&_th]:border-b [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_th]:font-medium",
  "[&_hr]:my-3",
);

/**
 * Notebook prose: Markdown where a bracketed id like [A3] or [C1, verified], or a bare id the
 * notebook holds, becomes a Ref. Set in the reading face. `inline` drops the paragraph margins
 * and the serif, for a reason or a note inside a table.
 */
export function Prose({ text, inline, className }: { text: string | null | undefined; inline?: boolean; className?: string }) {
  const wb = useWorkbench();
  if (!text?.trim()) return inline ? null : <p className="text-sm text-muted-foreground">Nothing written yet.</p>;
  const known = (id: string) => (wb ? wb.known(id) : false);
  return (
    <div className={cn(inline ? "inline font-sans text-[inherit] leading-[inherit] [&_p]:inline [&_a]:underline [&_code]:font-mono [&_code]:text-[0.9em]" : prose, className)}>
      <Markdown transforms={[notebookRefs({ known }) as never]} link={NotebookLink}>
        {text}
      </Markdown>
    </div>
  );
}

// --- quotations ------------------------------------------------------------------------------

export type QuoteMatch = "matches" | "differs" | "checking" | "unchecked";

const MATCH_WORDS: Record<QuoteMatch, string> = {
  matches: "Matches the held copy",
  differs: "Does not match the held copy",
  checking: "Checking against the held copy…",
  unchecked: "Not checked against the held copy",
};

/**
 * A quoted passage, set in the reading face, with its source and whether it was found word for
 * word in the held copy. `before` and `after` show the passage in its context.
 */
export function Quote({ text, source, reference, match = "unchecked", before, after, children }: { text: string; source?: string; reference?: string; match?: QuoteMatch; before?: string; after?: string; children?: React.ReactNode }) {
  const Icon = match === "matches" ? CircleCheck : match === "differs" ? CircleX : CircleDashed;
  const tone = match === "matches" ? CHECK_TONE.passed : match === "differs" ? CHECK_TONE.failed : CHECK_TONE.unrun;
  return (
    <figure className="space-y-1.5">
      <blockquote className="rounded-md bg-muted/50 px-3 py-2 font-serif text-[15px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
        {before && <span className="text-muted-foreground">{before}</span>}
        <mark className="bg-transparent text-foreground">{text}</mark>
        {after && <span className="text-muted-foreground">{after}</span>}
      </blockquote>
      <figcaption className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {source && <Ref id={source} />}
        {reference && <span>{reference}</span>}
        <span className={cn("inline-flex items-center gap-1", tone)}>
          <Icon className="size-3.5" aria-hidden="true" />
          {MATCH_WORDS[match]}
        </span>
        {children}
      </figcaption>
    </figure>
  );
}

/** Copy a passage and a link back to it, for pasting into a note. */
export function CopyCitation({ quote, reference }: { quote?: string; reference?: string }) {
  const [status, setStatus] = useState("");
  const [manual, setManual] = useState("");
  const copy = async () => {
    // A link inside the workbench is its hash route: it opens the same reader wherever it is pasted.
    const value = quote === undefined ? location.href : `${quotedMarkdown(quote)}\n\n[${reference}](<${location.hash}>)`;
    try {
      await navigator.clipboard.writeText(value);
      setManual("");
      setStatus("Copied");
    } catch {
      setManual(value);
      setStatus("Select and copy the text below.");
    }
  };
  return (
    <span className="inline-flex flex-wrap items-baseline gap-2">
      <button type="button" className="text-xs underline underline-offset-2 hover:no-underline" onClick={copy}>
        {quote === undefined ? "Copy link" : "Copy quotation and citation"}
      </button>
      <span role="status" className="text-xs text-muted-foreground">
        {status}
      </span>
      {manual && <textarea className="w-full rounded-md border p-2 font-mono text-xs" aria-label="Text to copy" readOnly value={manual} onFocus={(e) => e.target.select()} />}
    </span>
  );
}
