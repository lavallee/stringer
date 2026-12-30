// Rights, no longer a per-source chore: the suggested rules first (one decision for every source
// a rule covers, with the licence and basis shown), then the sources no rule covers as a short
// list, one decision each; what is decided is folded away with an undo. Figure rows follow.
import { useState } from "react";
import { Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Empty, ErrorBanner, Small, day } from "@/components/shell";
import type { Live } from "@/logic/notebook";
import { By, Ref, Refs } from "@/workbench/evidence";
import { Field, TextArea, useAct } from "@/screens/forms/parts";
import { remaining, type FigureRow, type Rule, type SourceRow } from "@/screens/publish/logic";

const RULE_NAME: Record<string, string> = { "us-federal-works": "US federal works" };

export function RightsPart({ live, sources, rules, figures, canWrite }: { live: Live; sources: SourceRow[]; rules: Rule[]; figures: FigureRow[]; canWrite: boolean }) {
  const act = useAct();
  const left = remaining(sources, rules);
  const decided = sources.filter((s) => s.rights.decided);
  const decide = (body: Record<string, unknown>, what: string) => act.run(what, () => live.run("package-rights", body));
  return (
    <div className="space-y-4">
      <ErrorBanner message={act.error} />
      {rules
        .filter((r) => r.sources.length)
        .map((r) => (
          <section key={r.id} aria-label={`Rule: ${RULE_NAME[r.id] ?? r.id}`} className="space-y-2 rounded-md border px-3 py-3">
            <p className="text-sm font-medium">
              {r.sources.length} source{r.sources.length === 1 ? " is a" : "s are"} {RULE_NAME[r.id] ?? r.id}: clear {r.sources.length === 1 ? "it" : "them all"} in one decision.
            </p>
            <p className="text-sm">{r.says}</p>
            <dl className="grid gap-x-3 gap-y-0.5 text-xs sm:grid-cols-[6rem_1fr]">
              <dt className="text-muted-foreground">Licence</dt>
              <dd>{r.licence}</dd>
              <dt className="text-muted-foreground">Basis</dt>
              <dd>Each source's own: the federal site it was published on, and 17 U.S.C. §105. Recorded with you as the decider and this rule as its basis.</dd>
              <dt className="text-muted-foreground">Sources</dt>
              <dd>
                <Refs ids={r.sources} />
              </dd>
            </dl>
            <Small>Check that none carries third-party material (a quoted image, a reprinted study): clear those one by one instead.</Small>
            {canWrite && (
              <Button size="sm" disabled={Boolean(act.busy)} onClick={() => decide({ rule: r.id, redistribute: true }, r.id)}>
                {act.busy === r.id ? "Clearing…" : `Clear all ${r.sources.length} for publishing`}
              </Button>
            )}
          </section>
        ))}

      <div className="space-y-1.5">
        <h3 className="text-sm font-semibold">
          Still to decide <span className="font-normal text-muted-foreground tabular-nums">{left.length}</span>
        </h3>
        {left.length === 0 ? (
          <Small>{rules.some((r) => r.sources.length) ? "Every other source is decided. The rule above covers the rest." : "Every source the piece cites has a rights decision."}</Small>
        ) : (
          <ul className="divide-y">
            {left.map((s) => (
              <Undecided key={s.id} s={s} live={live} canWrite={canWrite} />
            ))}
          </ul>
        )}
      </div>

      {decided.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
            {decided.length} decided ({decided.filter((s) => s.rights.publish).length} published in full, {decided.filter((s) => !s.rights.publish).length} as a pointer)
          </summary>
          <ul className="mt-1 divide-y">
            {decided.map((s) => (
              <li key={s.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-1.5">
                <Ref id={s.id} />
                <span className="min-w-0 flex-1 text-xs">
                  <span className="font-medium">{s.rights.publish ? "Published in full" : "A pointer only"}</span>
                  {s.rights.licence ? ` · ${s.rights.licence}` : ""}
                  {s.rights.basis && <span className="block text-muted-foreground">{s.rights.basis}</span>}
                  <span className="inline-flex flex-wrap items-center gap-1 text-muted-foreground">
                    {s.rights.by && (
                      <>
                        by <By by={s.rights.by} />
                      </>
                    )}
                    {s.rights.at && `, ${day(s.rights.at)}`}
                  </span>
                </span>
                {canWrite && (
                  <Button size="xs" variant="ghost" disabled={Boolean(act.busy)} onClick={() => decide({ source: s.id, redistribute: null }, `undo-${s.id}`)}>
                    Undo
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}

      {figures.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-sm font-semibold">Figure rows</h3>
          <Small>A figure's rows are published with it unless withheld; they need the rights of the sources they come from.</Small>
          <ul className="divide-y">
            {figures.map((f) => (
              <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5 text-sm">
                <label className="flex items-center gap-2">
                  <input type="checkbox" className="size-3.5 accent-foreground" checked={f.include} disabled={!canWrite || Boolean(act.busy) || Boolean(f.error)} onChange={(e) => decide({ figure: f.id, rows: e.target.checked ? "include" : "withhold" }, `fig-${f.id}`)} />
                  Publish the {f.rows.toLocaleString("en-US")} rows of “{f.title}”
                </label>
                <span className="text-xs text-muted-foreground">
                  from <Refs ids={f.sources} none="no recorded source" />
                  {f.error ? ` · ${f.error}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!sources.length && !figures.length && <Empty>The piece cites no sources yet, so there is nothing to decide.</Empty>}
    </div>
  );
}

function Undecided({ s, live, canWrite }: { s: SourceRow; live: Live; canWrite: boolean }) {
  const [open, setOpen] = useState(false);
  const [licence, setLicence] = useState(s.suggestion?.licence ?? "");
  const [basis, setBasis] = useState(s.suggestion?.redistribute ? s.suggestion.basis : "");
  const act = useAct();
  const decide = (body: Record<string, unknown>) => act.run("rights", () => live.run("package-rights", { source: s.id, ...body }));
  return (
    <li className="space-y-1.5 py-2">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
        <span className="flex min-w-0 flex-1 items-start gap-1.5 text-sm">
          <Ref id={s.id} />
          <span className="min-w-0">
            <span className="block [overflow-wrap:anywhere]">{s.title}</span>
            <span className="block text-xs text-muted-foreground">
              {[s.dataset && "a dataset", ...s.figure.map((f) => `figure ${f}`), !s.held && "no held copy"].filter(Boolean).join(", ") || "cited"}
              {s.suggestion?.basis ? ` · ${s.suggestion.basis}` : ""}
            </span>
          </span>
        </span>
        {canWrite && (
          <span className="flex gap-1.5">
            <Button size="xs" variant={open ? "secondary" : "outline"} aria-expanded={open} onClick={() => setOpen(!open)}>
              Publish in full…
            </Button>
            <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={() => decide({ redistribute: false, basis: "Not cleared for republication; published as a pointer." })}>
              Pointer only
            </Button>
          </span>
        )}
      </div>
      {open && (
        <div className="grid max-w-2xl gap-2 rounded-md border px-3 py-2">
          <Field label="Licence or status" hint="Optional.">
            {(p) => <Input {...p} value={licence} onChange={(e) => setLicence(e.target.value)} />}
          </Field>
          <Field label="Why it may be republished">{(p) => <TextArea {...p} value={basis} onChange={(e) => setBasis(e.target.value)} />}</Field>
          <Button size="sm" className="justify-self-start" disabled={!basis.trim() || Boolean(act.busy)} onClick={() => decide({ redistribute: true, licence: licence || undefined, basis })}>
            <Check aria-hidden="true" /> Clear {s.id} for publishing
          </Button>
        </div>
      )}
      <ErrorBanner message={act.error} />
    </li>
  );
}
