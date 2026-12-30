// Review: the sampled audit of what the standards settled, and the standards themselves. First
// the current sample, a short list a person can clear in a minute (agree, or disagree with a
// note, which reopens the item). Then how each rule is doing: how many items it settled, its
// audits and escapes, its sample rate and whether that is normal, tightened or relaxed, and
// why. Then the desk's standards in their own words, with what this pursuit's commission
// tightened and what it tried to loosen and was refused. Last, "how was this settled?" for any
// claim.
//
// Reads: /sample, /standards, /settlements, /page?path=story/passages.json, /escape?claim=.
// Commands: audit-record, sample-draw.
import { useMemo, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Loading, Small, stamp } from "@/components/shell";
import type { Route } from "@/lib/route";
import { readJSON, NotFound } from "@/lib/transport";
import { cn } from "@/lib/utils";
import { useWorkbench } from "@/workbench/context";
import { By, Prose, Ref } from "@/workbench/evidence";
import { activeSettlements, ruleWords } from "@/screens/overview/logic";
import { ActStatus, Part, useAct, standardsReads } from "@/screens/overview/parts";
import { useNotebookRead, type EscapeRead, type SampleRead, type SettlementsRead, type StandardsChange, type StandardsRead } from "@/screens/overview/reads";
import { MODE_WORDS, claimId, rateWords, whyRate } from "@/screens/review/logic";
import { SampleItem } from "@/screens/review/sample";

export function ReviewScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const sample = useNotebookRead<SampleRead>(live, "/sample");
  const standards = useNotebookRead<StandardsRead>(live, "/standards");
  const rows = useNotebookRead<SettlementsRead>(live, "/settlements?limit=1000");
  const passages = useNotebookRead<{ text: string }>(live, "/page?path=story/passages.json");
  if (sample.missing || standards.missing) return <Empty>This server does not run the desk's standards, so there is nothing to review yet.</Empty>;
  return (
    <div className="max-w-5xl space-y-8">
      <ErrorBanner message={sample.error || standards.error || rows.error} onRetry={() => (sample.refetch(), standards.refetch(), rows.refetch())} />
      <SamplePart sample={sample.data} rows={rows.data?.items ?? null} passages={passages.data?.text ?? null} loading={sample.loading} />
      <RulesPart sample={sample.data} standards={standards.data} />
      <StandardsPart standards={standards.data} loading={standards.loading} />
      <LookupPart initial={route.params.get("claim") ?? ""} />
    </div>
  );
}

function SamplePart({ sample, rows, passages, loading }: { sample: SampleRead | null; rows: SettlementsRead["items"] | null; passages: string | null; loading: boolean }) {
  const wb = useWorkbench()!;
  const act = useAct();
  const active = useMemo(() => activeSettlements(rows ?? []), [rows]);
  const waiting = sample?.waiting ?? [];
  const settledCount = active.size;
  const draw = () =>
    act.run("draw", async () => {
      const out = await wb.live.run("sample-draw", {}, standardsReads(wb.live.base));
      if (!Array.isArray(out.chosen) || !out.chosen.length) throw new Error(String(out.note ?? "Nothing settled by standard is waiting to be drawn."));
    });
  return (
    <Part
      title="The sample"
      count={waiting.length ? `${waiting.length} to check` : undefined}
      description="Items drawn at random from what the standards settled, so a person checks the rules without checking everything. Read each against what the rule relied on; agree, or disagree with a note, which reopens it."
    >
      {!sample ? (
        loading ? <Loading what="the sample" /> : null
      ) : waiting.length ? (
        <>
          <ol className="divide-y">
            {waiting.map((d) => (
              <SampleItem key={d.id} drawn={d} settled={active.get(d.item)} passages={passages} />
            ))}
          </ol>
          <Small>
            Drawn {sample.drawn_at ? stamp(sample.drawn_at) : ""}
            {sample.drawn_by && (
              <>
                {" "}
                by <By by={sample.drawn_by} />
              </>
            )}
            {sample.seed && (
              <>
                {" "}
                from seed <code className="font-mono">{sample.seed}</code>, so anyone can recompute the draw
              </>
            )}
            .
          </Small>
        </>
      ) : (
        <div className="space-y-2">
          <Empty>
            {settledCount
              ? `Nothing is waiting to be checked. ${settledCount} item${settledCount === 1 ? " is" : "s are"} settled by standard; draw a sample to check the rules against them.`
              : "Nothing is waiting to be checked, and nothing is settled by standard yet. Once the standards settle items here, a sample of them can be drawn."}
          </Empty>
          {settledCount > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" disabled={Boolean(act.busy)} onClick={draw}>
                {act.busy ? "Drawing…" : "Draw a sample"}
              </Button>
              <Small>
                Picks items at each rule's current rate ({rateWords(sample.standard?.rate)} to start), at least {sample.standard?.minimum ?? 3}, from a recorded seed.
              </Small>
            </div>
          )}
          <ActStatus error={act.error} />
        </div>
      )}
    </Part>
  );
}

function RulesPart({ sample, standards }: { sample: SampleRead | null; standards: StandardsRead | null }) {
  const names = useMemo(() => {
    const set = new Set<string>([...(standards?.rules ?? []).map((r) => r.rule), ...Object.keys(sample?.record ?? {}), ...Object.keys(sample?.rules ?? {})]);
    return [...set];
  }, [standards, sample]);
  if (!sample || !standards) return null;
  const escapes = Object.values(sample.record).reduce((n, r) => n + (r.escapes ?? 0), 0);
  return (
    <Part
      title="How each rule is doing"
      description={`Each rule is sampled at its own rate, which moves with what audits find: tightened when they find errors, relaxed when they keep agreeing. ${escapes ? `${escapes} later correction${escapes === 1 ? " was" : "s were"} traced back to a rule.` : "No later correction has been traced back to a rule."}`}
    >
      <div className="hidden md:block">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Rule</TableHead>
              <TableHead className="w-20 text-right">Settled</TableHead>
              <TableHead className="w-28 text-right">Audited</TableHead>
              <TableHead className="w-20 text-right">Escapes</TableHead>
              <TableHead className="w-[34%]">Sample rate</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {names.map((rule) => {
              const rec = sample.record[rule];
              const st = sample.rules[rule];
              const def = standards.rules.find((r) => r.rule === rule);
              const mode = def?.suspended ? "suspended" : (st?.mode ?? rec?.mode ?? "normal");
              return (
                <TableRow key={rule} className="align-top">
                  <TableCell className="py-2 whitespace-normal">
                    <span className="block text-sm">{ruleWords(rule)}</span>
                    <code className="font-mono text-xs text-muted-foreground">{rule}</code>
                    {def && def.enabled === false && <span className="ml-2 text-xs text-muted-foreground">switched off</span>}
                  </TableCell>
                  <TableCell className="py-2 text-right tabular-nums">{rec?.settled ?? 0}</TableCell>
                  <TableCell className="py-2 text-right text-xs tabular-nums whitespace-normal">
                    {rec?.audited ? (
                      <>
                        {rec.audited}
                        <span className="block text-muted-foreground">
                          {rec.agreed} agreed, {rec.disagreed} not
                        </span>
                      </>
                    ) : (
                      <span className="text-muted-foreground">none yet</span>
                    )}
                  </TableCell>
                  <TableCell className="py-2 text-right tabular-nums">{rec?.escapes ?? 0}</TableCell>
                  <TableCell className="py-2 text-xs whitespace-normal">
                    <span className={cn("font-medium", mode === "suspended" && "text-destructive")}>
                      {MODE_WORDS[mode] ?? mode}, {rateWords(st?.rate ?? (mode === "normal" ? standards.sample?.rate : undefined))}
                    </span>
                    <span className="block text-muted-foreground">{whyRate(st, rec)}</span>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
      <ul className="divide-y md:hidden">
        {names.map((rule) => {
          const rec = sample.record[rule];
          const st = sample.rules[rule];
          const mode = st?.mode ?? rec?.mode ?? "normal";
          return (
            <li key={rule} className="space-y-0.5 py-2 text-sm">
              <p>
                {ruleWords(rule)} <code className="font-mono text-xs text-muted-foreground">{rule}</code>
              </p>
              <p className="text-xs text-muted-foreground tabular-nums">
                {rec?.settled ?? 0} settled · {rec?.audited ?? 0} audited{rec?.disagreed ? ` (${rec.disagreed} disagreed)` : ""} · {rec?.escapes ?? 0} escapes
              </p>
              <p className="text-xs">
                <span className="font-medium">
                  {MODE_WORDS[mode] ?? mode}, {rateWords(st?.rate ?? (mode === "normal" ? standards.sample?.rate : undefined))}.
                </span>{" "}
                <span className="text-muted-foreground">{whyRate(st, rec)}</span>
              </p>
            </li>
          );
        })}
      </ul>
    </Part>
  );
}

function Change({ c, refused }: { c: StandardsChange; refused?: boolean }) {
  return (
    <li className="text-sm">
      <code className="font-mono text-xs">{c.param}</code> {refused ? "asked for" : "set to"} <code className="font-mono text-xs">{JSON.stringify(c.value)}</code>
      {c.desk !== undefined && <span className="text-muted-foreground"> (the desk's: {JSON.stringify(c.desk)})</span>}
      {refused && c.why && <span className="block text-xs text-muted-foreground">Refused: {c.why}</span>}
    </li>
  );
}

function StandardsPart({ standards, loading }: { standards: StandardsRead | null; loading: boolean }) {
  if (!standards) return loading ? <Loading what="the standards" /> : null;
  const s = standards;
  const tightened = s.tightened ?? [];
  const refused = s.refused ?? [];
  return (
    <Part
      title="The standards"
      count={s.id ? `${s.id} v${s.version}` : undefined}
      description={`What settles an item here, in the words the desk's set carries. ${s.desk?.from === "built in" ? "This is the built-in set; the desk has not adopted its own." : s.desk?.from ? `Adopted from ${s.desk.from}.` : ""}`}
    >
      {s.problems && s.problems.length > 0 && <ErrorBanner message={`The standards cannot be applied as set: ${s.problems.join("; ")}`} />}
      <ol className="space-y-2.5">
        {s.rules.map((r) => (
          <li key={r.rule} className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[11rem_minmax(0,1fr)]">
            <span className="text-sm font-medium">
              {ruleWords(r.rule)}
              <code className="block font-mono text-xs font-normal text-muted-foreground">
                {r.rule}
                {r.suspended ? " · suspended" : r.enabled === false ? " · switched off" : ""}
              </code>
            </span>
            <p className="max-w-prose text-sm">{r.says}</p>
          </li>
        ))}
        {s.load_bearing && (
          <li className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[11rem_minmax(0,1fr)]">
            <span className="text-sm font-medium">Load-bearing</span>
            <p className="max-w-prose text-sm">{s.load_bearing.replace(/^Load-bearing:\s*/, "")}</p>
          </li>
        )}
        {s.always_person && (
          <li className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[11rem_minmax(0,1fr)]">
            <span className="text-sm font-medium">Always a person's</span>
            <p className="max-w-prose text-sm">{s.always_person.replace(/^Always a person's:\s*/, "")}</p>
          </li>
        )}
        <li className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[11rem_minmax(0,1fr)]">
          <span className="text-sm font-medium">The queue and the sample</span>
          <p className="max-w-prose text-sm">
            At most {s.queue_cap ?? 10} items wait on a person at once. The sample starts at {rateWords(s.sample?.rate)} of what the standards settle, with at least {s.sample?.minimum ?? 3} per pursuit; {rateWords(s.sample?.tightened)} when tightened, {rateWords(s.sample?.reduced)} when relaxed.
            {s.thin_evidence && ` Thin evidence goes to ${s.thin_evidence === "exception" ? "the queue" : "the agent, by default"}.`}
          </p>
        </li>
      </ol>
      <div className="grid gap-4 pt-2 sm:grid-cols-2">
        <div className="space-y-1">
          <h3 className="text-xs font-medium">What this pursuit's commission tightened</h3>
          {tightened.length ? <ul className="space-y-1">{tightened.map((c, i) => <Change key={i} c={c} />)}</ul> : <Small>Nothing: it uses the desk's standards as they are.</Small>}
          {s.commission?.answer_standard && (
            <p className="text-xs">
              <span className="text-muted-foreground">Its own answer standard, for people to read (not run): </span>
              {s.commission.answer_standard}
            </p>
          )}
          {s.parties && s.parties.length > 0 && <p className="text-xs text-muted-foreground">Parties named by the commission: {s.parties.join(", ")}.</p>}
        </div>
        <div className="space-y-1">
          <h3 className="text-xs font-medium">What it tried to loosen, and was refused</h3>
          {refused.length ? <ul className="space-y-1">{refused.map((c, i) => <Change key={i} c={c} refused />)}</ul> : <Small>Nothing. A commission can only make the desk's standards stricter.</Small>}
        </div>
      </div>
    </Part>
  );
}

/** "How was this settled?" for any claim: its rule and standard version, whether it was sampled and what the audit said, or who ruled. */
function LookupPart({ initial }: { initial: string }) {
  const wb = useWorkbench()!;
  const [typed, setTyped] = useState(initial);
  const [result, setResult] = useState<EscapeRead | null>(null);
  const act = useAct();
  const look = (event: FormEvent) => {
    event.preventDefault();
    const id = claimId(typed);
    setResult(null);
    if (!id) {
      act.run("look", async () => {
        throw new Error("Type a claim id, such as C3.");
      });
      return;
    }
    act.run("look", async () => {
      try {
        setResult(await readJSON<EscapeRead>(`${wb.live.base}/escape?claim=${encodeURIComponent(id)}`));
      } catch (reason) {
        throw reason instanceof NotFound ? new Error(`${id} is not a claim in this notebook.`) : reason;
      }
    });
  };
  return (
    <Part title="How was this settled?" description="For a claim that turned out wrong, or one you want to be sure of: the rule and standard version that settled it, whether it was sampled and what the audit said, or which person ruled.">
      <form className="flex flex-wrap items-end gap-2" onSubmit={look}>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Claim
          <Input className="h-8 w-28 font-mono" value={typed} onChange={(event) => setTyped(event.target.value)} placeholder="C3" />
        </label>
        <Button type="submit" size="sm" variant="outline" disabled={Boolean(act.busy)}>
          {act.busy ? "Looking…" : "Look it up"}
        </Button>
      </form>
      <ActStatus error={act.error} />
      {result && (
        <div className="space-y-1 rounded-md bg-muted/40 px-3 py-2 text-sm" role="status">
          <div className="flex flex-wrap items-baseline gap-1.5">
            <Ref id={result.item} />
            <Prose text={result.summary} inline />
          </div>
          {result.audit?.note && <p className="text-xs text-muted-foreground">The audit's note: {result.audit.note}</p>}
          {result.settled?.reason && <p className="text-xs text-muted-foreground">Their reason: {result.settled.reason}</p>}
        </div>
      )}
    </Part>
  );
}
