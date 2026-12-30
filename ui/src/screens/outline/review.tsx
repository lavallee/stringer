// The review and the sign-off. The truth check comes first and blocks: each problem names the
// sentence and what is wrong with it. Then the few findings that need a person's ruling
// (publishability), accepted or dismissed. Then warnings, counted and folded: they never block
// and need nothing. No score. The sign-off is an editor's: the conditions with which are met, the
// lede's claims as a short checklist, and the record of who signed which manuscript.
import { useEffect, useId, useState } from "react";
import { ChevronRight, CircleCheck, CircleDashed, CircleX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorBanner, Loading, Section, Small, stamp } from "@/components/shell";
import { cn } from "@/lib/utils";
import { standingOf } from "@/logic/standing";
import type { Assessment } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Ref, Refs, StandingLabel } from "@/workbench/evidence";
import { CHECK_TONE } from "@/workbench/tones";
import { useAct } from "@/screens/runs/act";
import { ruledByPerson, signoffConditions, splitReview, type Critique, type Finding, type Projection } from "@/screens/outline/logic";

type Split = ReturnType<typeof splitReview>;

const KIND_WORDS: Record<string, string> = {
  uncited: "Cites no claim",
  "invented-number": "A number no cited claim states",
  "altered-quotation": "A quotation that does not match word for word",
  "outside-packet": "Cites something outside the packet",
  "not-established": "Cites a claim that is not established",
  "not-a-claim": "Cites something that is not a claim",
  "unknown-reference": "Cites an id the notebook does not hold",
  "connective-asserts": "A connective beat states a fact",
};

export function Review({ p, critique, review, error, closed }: { p: Projection; critique: Critique | null; review: Split | null; error: string; closed: boolean }) {
  return (
    <Section title="Review" description="The truth check is mechanical and blocks until it passes. A person rules only on publishability. Everything else is a warning.">
      <ErrorBanner message={error} />
      {!critique || !review ? (
        <Loading what="the review" />
      ) : (
        <div className="space-y-4">
          <Truth p={p} findings={review.truth} />
          <Rulings p={p} review={review} closed={closed} />
          <Warnings review={review} />
        </div>
      )}
    </Section>
  );
}

function Truth({ p, findings }: { p: Projection; findings: Finding[] }) {
  const sentences = p.gate?.sentences ?? 0;
  const hasText = p.beats.some((b) => b.draft?.trim());
  return (
    <section aria-labelledby={`truth-${p.id}`} className="space-y-1.5">
      <h3 id={`truth-${p.id}`} className={cn("flex items-center gap-1.5 text-sm font-medium", findings.length ? CHECK_TONE.failed : hasText ? CHECK_TONE.passed : CHECK_TONE.unrun)}>
        {findings.length ? <CircleX className="size-4" aria-hidden="true" /> : hasText ? <CircleCheck className="size-4" aria-hidden="true" /> : <CircleDashed className="size-4" aria-hidden="true" />}
        {findings.length ? `The truth check finds ${findings.length} problem${findings.length === 1 ? "" : "s"}` : hasText ? `The truth check passes: ${sentences} sentence${sentences === 1 ? "" : "s"}, each held to the packet` : "The truth check runs once the beats have text"}
      </h3>
      {findings.length > 0 && (
        <ol className="divide-y rounded-md border">
          {findings.map((f) => (
            <li key={f.key} className="grid gap-x-3 gap-y-0.5 px-3 py-2 text-sm sm:grid-cols-[3rem_minmax(0,1fr)]">
              <span className="font-mono text-[11px] text-muted-foreground">{f.beat ?? "—"}</span>
              <div className="min-w-0 space-y-0.5">
                {f.quote && <blockquote className="font-serif text-[15px] leading-snug">{f.quote}</blockquote>}
                <p className="text-xs">
                  <span className="font-medium text-destructive">{KIND_WORDS[f.kind] ?? f.kind}. </span>
                  {f.message}
                </p>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function Rulings({ p, review, closed }: { p: Projection; review: Split; closed: boolean }) {
  const wb = useWorkbench()!;
  const act = useAct();
  const rule = (f: Finding, ruling: "accepted" | "dismissed" | "clear") =>
    act.run(f.key, () => wb.live.run("outline-finding", { projection: p.id, key: f.key, ruling, ...(f.quote ? { quote: f.quote } : {}), message: f.message }));
  return (
    <section aria-labelledby={`rulings-${p.id}`} className="space-y-1.5">
      <h3 id={`rulings-${p.id}`} className="text-sm font-medium">
        Needs a ruling{review.rulings.length ? ` (${review.open.length} open of ${review.rulings.length})` : ""}
      </h3>
      {review.held ? (
        <Small>{review.held} Publishability is read once the truth check passes.</Small>
      ) : review.rulings.length === 0 ? (
        <Small>Nothing needs a ruling: no claim here reads as adverse to anyone, and no recorded harm applies.</Small>
      ) : (
        <ul className="divide-y rounded-md border">
          {review.rulings.map((f) => (
            <li key={f.key} className="space-y-1 px-3 py-2 text-sm">
              <p>
                <Prose text={f.message} inline /> {f.ids && <Refs ids={f.ids} />}
              </p>
              {f.ruling ? (
                <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                  {f.ruling.ruling === "accepted" ? "Accepted" : "Dismissed"} by <By by={f.ruling.by} /> {stamp(f.ruling.at)}
                  {!closed && (
                    <button type="button" className="underline underline-offset-2" onClick={() => rule(f, "clear")}>
                      Undo
                    </button>
                  )}
                </p>
              ) : (
                !closed && (
                  <div className="flex gap-1.5">
                    <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={() => rule(f, "accepted")} title="It stands: the piece will handle it">
                      Accept
                    </Button>
                    <Button size="xs" variant="ghost" disabled={Boolean(act.busy)} onClick={() => rule(f, "dismissed")} title="It does not apply here">
                      Dismiss
                    </Button>
                  </div>
                )
              )}
            </li>
          ))}
        </ul>
      )}
      <ErrorBanner message={act.error} />
    </section>
  );
}

function Warnings({ review }: { review: Split }) {
  const [open, setOpen] = useState(false);
  const counts = review.warningLayers.filter((l) => l.findings.length).map((l) => `${l.label.toLowerCase()} ${l.findings.length}`);
  if (!review.warnings) return <Small>No warnings on evidence, completeness, structure or copy.</Small>;
  return (
    <section className="space-y-1.5">
      <h3>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-baseline gap-1.5 text-sm font-medium focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <ChevronRight className={cn("size-3.5 self-center transition-transform", open && "rotate-90")} aria-hidden="true" />
          {review.warnings} warning{review.warnings === 1 ? "" : "s"}
          <span className="text-xs font-normal text-muted-foreground">{counts.join(" · ")} · never block, need nothing</span>
        </button>
      </h3>
      {open && (
        <div className="space-y-2 pl-5">
          {review.warningLayers
            .filter((l) => l.findings.length)
            .map((l) => (
              <div key={l.id}>
                <h4 className="text-xs text-muted-foreground">{l.label}</h4>
                <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-xs">
                  {l.findings.map((f) => (
                    <li key={f.key}>
                      {f.beat && <span className="font-mono text-muted-foreground">{f.beat} </span>}
                      <Prose text={f.message} inline />
                    </li>
                  ))}
                </ul>
              </div>
            ))}
        </div>
      )}
    </section>
  );
}

// --- the manuscript and the sign-off --------------------------------------------------------------

export function SignOff({ p, review, assessments, closed }: { p: Projection; review: Split | null; assessments: Map<string, Assessment> | null; closed: boolean }) {
  const wb = useWorkbench()!;
  const [acknowledged, setAcknowledged] = useState<Set<string>>(() => new Set());
  useEffect(() => setAcknowledged(new Set()), [p.manuscript?.version]);
  const { conditions, lede } = signoffConditions(p, review, assessments, acknowledged);
  const act = useAct();
  const allDrafted = p.beats.length > 0 && p.beats.every((b) => b.draft?.trim());
  const ready = conditions.every((c) => c.met);
  const claims = new Map((wb.live.picture?.snapshot.claims ?? []).map((c) => [c.id, c]));
  const allLede = [...new Set(p.beats[0]?.claims ?? [])];
  const early = !p.signoff && !p.manuscript && !allDrafted;
  return (
    <Section title="Manuscript and sign-off" description="Assembling saves the beats as a manuscript version in the notebook. Signing off is an editor's act and records who signed which version.">
      {early ? (
        <Small>Once every beat has its text, assemble the beats into a manuscript; then the piece goes to verification and an editor signs it off here.</Small>
      ) : (
      <div className="space-y-4">
        <Assemble p={p} allDrafted={allDrafted} closed={closed} />
        {p.signoff ? (
          <p className="text-sm">
            <CircleCheck className="mr-1 inline size-4 align-[-3px]" aria-hidden="true" />
            Signed off by <By by={p.signoff.by} /> on {stamp(p.signoff.at)}, manuscript {p.signoff.version}
            {p.signoff.sha256 && <span className="font-mono text-xs text-muted-foreground"> · {p.signoff.sha256.slice(0, 12)}</span>}
            {p.signoff.acknowledged_lede?.length ? <>; the lede's {p.signoff.acknowledged_lede.join(", ")} acknowledged as read.</> : "."}
          </p>
        ) : (
          <>
            <ul className="space-y-1 text-sm" aria-label="Conditions for signing off">
              {conditions.map((c) => (
                <li key={c.id} className="flex items-start gap-1.5">
                  {c.met ? <CircleCheck className={cn("mt-0.5 size-3.5 shrink-0", CHECK_TONE.passed)} aria-hidden="true" /> : <CircleDashed className={cn("mt-0.5 size-3.5 shrink-0", CHECK_TONE.unrun)} aria-hidden="true" />}
                  <span>
                    <span className={cn(!c.met && "text-muted-foreground")}>{c.label}</span>
                    <span className="sr-only">{c.met ? " (met)" : " (not yet)"}</span>
                    {c.detail && <span className="text-xs text-muted-foreground"> · {c.detail}</span>}
                  </span>
                </li>
              ))}
              <li className="flex items-start gap-1.5 text-xs text-muted-foreground">
                <CircleDashed className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                Rights the piece relies on are checked when you sign off; they are recorded on Publish.
              </li>
            </ul>
            {allLede.length > 0 && (p.state === "verification" || p.state === "drafted") && (
              <fieldset className="space-y-1.5 rounded-md border p-3">
                <legend className="px-1 text-xs text-muted-foreground">The lede ({p.beats[0].id}) rests on these claims. Read each before signing.</legend>
                {allLede.map((id) => {
                  const claim = claims.get(id);
                  const view = claim ? standingOf(claim, assessments) : null;
                  const byPerson = ruledByPerson(assessments?.get(id));
                  return (
                    <div key={id} className="flex items-start gap-2 text-sm">
                      <input
                        type="checkbox"
                        id={`lede-${p.id}-${id}`}
                        className="mt-1 size-3.5 accent-foreground"
                        checked={byPerson || acknowledged.has(id)}
                        disabled={byPerson || closed || p.state !== "verification"}
                        onChange={(e) =>
                          setAcknowledged((now) => {
                            const next = new Set(now);
                            if (e.target.checked) next.add(id);
                            else next.delete(id);
                            return next;
                          })
                        }
                      />
                      <label htmlFor={`lede-${p.id}-${id}`} className="min-w-0 flex-1 space-y-0.5">
                        <span className="flex flex-wrap items-center gap-x-2">
                          <Ref id={id} />
                          {view && <StandingLabel view={view} className="text-xs" />}
                          {byPerson && <span className="text-xs text-muted-foreground">already ruled by a person</span>}
                        </span>
                        <span className="block text-xs">{claim?.text ?? "Not in the notebook."}</span>
                      </label>
                    </div>
                  );
                })}
                <Small>Open a claim's chip to read its sources and checks.</Small>
              </fieldset>
            )}
            <ErrorBanner message={act.error} />
            {!closed && (
              <Button
                size="sm"
                disabled={!ready || Boolean(act.busy)}
                onClick={() => act.run("sign", () => wb.live.run("outline-signoff", { projection: p.id, acknowledged_lede: [...acknowledged].filter((c) => lede.includes(c)) }))}
              >
                {act.busy ? "Signing off…" : p.manuscript ? `Sign off manuscript ${p.manuscript.version}` : "Sign off"}
              </Button>
            )}
          </>
        )}
      </div>
      )}
    </Section>
  );
}

function Assemble({ p, allDrafted, closed }: { p: Projection; allDrafted: boolean; closed: boolean }) {
  const wb = useWorkbench()!;
  const id = useId();
  const [because, setBecause] = useState("");
  const act = useAct();
  if (closed) return null;
  if (p.manuscriptCurrent && p.manuscript)
    return (
      <Small>
        The beats are saved as manuscript {p.manuscript.version}, {stamp(p.manuscript.at)} by <By by={p.manuscript.by} />. Changing a beat makes it out of date.
      </Small>
    );
  return (
    <form
      className="flex flex-wrap items-end gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (!because.trim()) return;
        act.run("assemble", async () => {
          await wb.live.run("outline-assemble", { projection: p.id, because: because.trim() });
          setBecause("");
        });
      }}
    >
      <label htmlFor={id} className="grid min-w-56 flex-1 gap-1 text-xs text-muted-foreground">
        {p.manuscript ? `Manuscript ${p.manuscript.version} no longer matches the beats. What changed in this version?` : "Save the beats as a manuscript. What is this version?"}
        <Input id={id} className="text-foreground h-7" value={because} onChange={(e) => setBecause(e.target.value)} placeholder={allDrafted ? "e.g. first full draft from the packet" : "Every beat needs its text first"} disabled={!allDrafted} />
      </label>
      <Button size="sm" variant="outline" type="submit" disabled={!allDrafted || !because.trim() || Boolean(act.busy)}>
        {act.busy ? "Saving…" : "Assemble the manuscript"}
      </Button>
      <div className="basis-full">
        <ErrorBanner message={act.error} />
      </div>
    </form>
  );
}
