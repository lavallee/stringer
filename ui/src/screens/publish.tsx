// Publish: the pre-flight as a checklist in the order a person would fix things.
//
//   What blocks release     one line per thing, with what would clear it and where (the queue on
//                           the overview for what only a person can rule on)
//   How each fact was settled  per cited claim: its standing and the standard, sample or person
//                           that settled it
//   Published as a pointer  which sources go out only as a pointer, and why
//   Rights                  the suggested rules first, then the few sources left, one decision each
//   Preview and check       built as a job; opens in its own tab (the server forbids framing); the
//                           reproduce table with its coverage line
//   Release                 a person's act, confirmed, naming the release id and where it is written
//                           (both from the server's `next`: the default location is the only one);
//                           after a release, a correction
//
// Reads: GET /api/nb/{slug}/package, /package/preview/{id}/. Commands: package-rights,
// package-preview (job), package-release (job).
//
// The pre-flight reads the whole piece and runs the standards (seconds on a large notebook), so
// it is refetched only when something it reads changes (`preflightKey`), not on every tick of the
// notebook's picture; the server caches it per revision as well.
import { useEffect, useMemo, useRef, useState } from "react";
import { CircleCheck, CircleX, Copy, Download, ExternalLink, Eye, Hourglass, Loader2, Ruler, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Empty, ErrorBanner, Loading, Small, stamp } from "@/components/shell";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { STANDING_LABEL, type Settled as Way } from "@/logic/standing";
import { useWorkbench } from "@/workbench/context";
import { By, Mark, Prose, Ref, Way as WayLabel } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { useDesk } from "@/screens/forms/desk";
import { TextArea } from "@/screens/forms/parts";
import { Part } from "@/screens/overview/parts";
import { useLive } from "@/logic/live";
import type { Live } from "@/logic/notebook";
import { isJob, stepOf, useJob } from "@/screens/look/job";
import { RightsPart } from "@/screens/publish/rights";
import { PIECE, checklist, coverageLine, resultTone, settledOrder, type Last, type PackageRead, type Settled } from "@/screens/publish/logic";

const STEP_WORD: Record<string, string> = { collect: "Collecting the piece and its evidence", build: "Building the package", reproduce: "Checking it with reproduce" };

function wayOf(r: Settled): Way {
  if (r.way === "exception") return "waiting";
  if (r.way === "person" && r.standing !== "established") return "waiting";
  return (r.way as Way | null) ?? "unknown";
}

type StandingWord = "established" | "probable" | "contested" | "not established";
const standingWord = (s: string | null): StandingWord => (s === "established" || s === "probable" || s === "contested" ? s : "not established");

/** What the pre-flight reads from the live picture: a change here refetches it, anything else does not. */
function preflightKey(live: Live): string {
  const p = live.picture;
  if (!p) return "";
  const s = p.snapshot;
  const { people: _people, ...story } = p.story ?? {};
  void _people;
  return JSON.stringify([s.claims, s.sources, s.questions, s.decisions, s.answers, s.draft?.version ?? null, s.draft?.at ?? null, story]);
}

function usePreflight(live: Live) {
  const read = useLive<PackageRead>(`${live.base}/package`);
  // The key reads only the picture.
  const key = useMemo(() => preflightKey(live), [live.picture]);
  const seen = useRef(key);
  const { refetch } = read;
  useEffect(() => {
    if (seen.current === key) return;
    seen.current = key;
    refetch();
  }, [key, refetch]);
  return read;
}

export function PublishScreen({ route }: { route: Route }) {
  void route;
  const wb = useWorkbench()!;
  const live = wb.live;
  const read = usePreflight(live);
  const { reporter } = useDesk();
  const preview = useJob<Last>(live, "package-preview");
  const release = useJob<{ out: string; release: { id: string }; reproduce: Last["reproduce"] }>(live, "package-release");
  const [refused, setRefused] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [correct, setCorrect] = useState("");
  const [copiedFormat, setCopiedFormat] = useState<"" | "cms" | "markdown" | "receipt">("");
  const [exportPreview, setExportPreview] = useState<"" | "html" | "markdown">("");
  const [exportBody, setExportBody] = useState("");
  const [exportBusy, setExportBusy] = useState(false);
  const [hookBusy, setHookBusy] = useState(false);
  const [hookMsg, setHookMsg] = useState("");
  const [hookUrl, setHookUrl] = useState("");
  const [hookErr, setHookErr] = useState("");
  const runPublishHook = async () => {
    setHookBusy(true);
    setHookErr("");
    setHookMsg("");
    setHookUrl("");
    try {
      const res = (await live.run("package-publish-hook", { format: "html", confirm: true })) as { url?: string; output?: string };
      setHookUrl(String(res.url ?? ""));
      setHookMsg(res.url ? "Published via configured hook." : String(res.output || "Published via configured hook."));
    } catch (e) {
      setHookErr(e instanceof Error ? e.message : "Publish hook failed.");
    } finally {
      setHookBusy(false);
    }
  };
  const copyExport = async (fmt: "cms" | "markdown" | "receipt") => {
    try {
      const res = await fetch(`${live.base}/package/export?format=${fmt}`, { credentials: "same-origin" });
      if (!res.ok) return;
      await navigator.clipboard.writeText(await res.text());
      setCopiedFormat(fmt);
      window.setTimeout(() => setCopiedFormat(""), 2000);
    } catch {
      // Ignore clipboard failures.
    }
  };
  const toggleExportPreview = async (fmt: "html" | "markdown") => {
    if (exportPreview === fmt) {
      setExportPreview("");
      return;
    }
    setExportPreview(fmt);
    setExportBusy(true);
    try {
      const res = await fetch(`${live.base}/package/export?format=${fmt}`, { credentials: "same-origin" });
      setExportBody(res.ok ? await res.text() : "Could not load export preview.");
    } catch {
      setExportBody("Could not load export preview.");
    } finally {
      setExportBusy(false);
    }
  };
  const d = read.data;
  const blockers = useMemo(() => (d ? checklist(d.preflight.blocks) : []), [d]);
  if (!d) return read.error ? <ErrorBanner message={read.error} onRetry={read.refetch} /> : <Loading what="the pre-flight (it reads the whole piece)" />;
  const p = d.preflight;
  const last = preview.result ?? d.last;
  const pointers = p.sources.filter((s) => !s.rights.publish);
  const settled = settledOrder(d.settled);
  const nextId = d.next.id;
  const place = d.next.dir;
  const correcting = d.next.corrects !== null || d.releases.length > 0;
  const waiting = blockers.filter((b) => b.where === "queue").length;
  const build = () => {
    setRefused("");
    live
      .run("package-preview", {})
      .then((out) => (isJob(out) ? preview.follow(out) : setRefused("The preview did not start.")))
      .catch((e) => setRefused(e instanceof Error ? e.message : "The preview could not start."));
  };
  const doRelease = async () => {
    const out = await live.run("package-release", { confirm: true, ...(correcting ? { correct } : {}) });
    if (isJob(out)) release.follow(out);
  };
  const n = p.numbers;

  return (
    <div className="space-y-8">
      <ErrorBanner message={read.error} onRetry={read.refetch} />
      <p className="max-w-prose text-sm">
        The package is {PIECE[p.piece.kind] ?? p.piece.kind}
        {p.piece.title ? <> (“{p.piece.title}”)</> : null}, with its evidence, data, figures and method, as one static folder anyone can check.{" "}
        <span className="text-muted-foreground">
          {p.leftOut.claims} claim{p.leftOut.claims === 1 ? "" : "s"} and {p.leftOut.sources} source{p.leftOut.sources === 1 ? "" : "s"} the piece does not use {p.leftOut.claims + p.leftOut.sources === 1 ? "is" : "are"} left out.
        </span>
      </p>

      <Part title="What blocks release" count={blockers.length || undefined} description={blockers.length ? "In the order to fix them: what only a person can rule on first." : undefined}>
        {waiting > 0 && (
          <p className="text-sm">
            {waiting === 1 ? "One item waits" : `${waiting} items wait`} on a person.{" "}
            <a className="underline underline-offset-2" href={nbHref(wb.slug, "overview", [], { at: "queue" })}>
              Rule on {waiting === 1 ? "it" : "them"} in the queue
            </a>
            .
          </p>
        )}
        {blockers.length === 0 ? (
          <p className="flex items-center gap-1.5 text-sm">
            <CircleCheck className="size-4" aria-hidden="true" /> Nothing blocks a release.
          </p>
        ) : (
          <ol className="divide-y">
            {blockers.map((b, i) => (
              <li key={i} className="grid gap-x-3 gap-y-1 py-2 sm:grid-cols-[5rem_1fr_11rem]">
                <span className="flex items-start gap-1.5">
                  {b.kind === "person" ? <Hourglass className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" /> : <CircleX className="mt-0.5 size-3.5 shrink-0 text-destructive" aria-hidden="true" />}
                  {b.ref && /^[A-Z]{1,2}\d+$/.test(b.ref) ? <Ref id={b.ref} /> : <span className="font-mono text-xs">{b.ref ?? ""}</span>}
                </span>
                <span className="min-w-0 space-y-0.5 text-sm">
                  <span className="block">
                    <Prose text={b.texts[b.texts.length - 1]} inline />
                  </span>
                  <span className="block text-xs text-muted-foreground">{b.clear}</span>
                </span>
                <span className="sm:text-right">
                  {b.where === "queue" ? (
                    <a className="text-xs underline underline-offset-2" href={nbHref(wb.slug, "overview", [], { at: "queue" })}>
                      The queue, on the overview
                    </a>
                  ) : b.where === "claims" && b.ref ? (
                    <a className="text-xs underline underline-offset-2" href={nbHref(wb.slug, "claims", [], { q: b.ref })}>
                      {b.ref} in Claims
                    </a>
                  ) : b.where === "rights" ? (
                    <a className="text-xs underline underline-offset-2" href="#rights" onClick={(e) => (e.preventDefault(), document.getElementById("rights")?.scrollIntoView({ behavior: "smooth" }))}>
                      Rights, below
                    </a>
                  ) : b.where === "outline" ? (
                    <a className="text-xs underline underline-offset-2" href={nbHref(wb.slug, "outline")}>
                      The outline
                    </a>
                  ) : null}
                </span>
              </li>
            ))}
          </ol>
        )}
        {p.warnings.length > 0 && (
          <ul className="space-y-1 pt-1">
            {p.warnings.map((w, i) => (
              <li key={i} className="flex items-start gap-1.5 text-xs text-muted-foreground">
                <TriangleAlert className="mt-px size-3.5 shrink-0" aria-hidden="true" />
                {w.text}
              </li>
            ))}
          </ul>
        )}
      </Part>

      <Part
        title="How each fact was settled"
        count={settled.length}
        description="What the method page will say for every claim the piece relies on: its standing, and the standard, sample or person that settled it. Open items first."
      >
        {settled.length === 0 ? (
          <Empty>The piece cites no claims yet.</Empty>
        ) : (
          <ul className="divide-y">
            {settled.map((r) => (
              <li key={r.id} className="grid gap-x-3 gap-y-1 py-2 sm:grid-cols-[3.5rem_10rem_1fr]">
                <span>
                  <Ref id={r.id} />
                </span>
                <span className="space-y-0.5 text-xs">
                  <span className="flex items-center gap-1.5 font-medium">
                    <Mark standing={standingWord(r.standing)} />
                    {STANDING_LABEL[standingWord(r.standing)]}
                  </span>
                  <WayLabel settled={wayOf(r)} />
                </span>
                <span className="min-w-0 text-sm">
                  <span className="line-clamp-2 text-muted-foreground" title={r.text}>
                    {r.text}
                  </span>
                  <span className="flex flex-wrap items-center gap-x-1.5 text-xs">
                    {r.rule && (
                      <span className="inline-flex items-center gap-1">
                        <Ruler className="size-3" aria-hidden="true" />
                        <code className="font-mono">{r.rule}</code>
                        {r.standards?.id ? ` (${r.standards.id} v${r.standards.version})` : ""}
                      </span>
                    )}
                    {r.by && !r.by.startsWith("tool:") && <By by={r.by} />}
                    <span className={cn(r.standing === "established" ? "text-foreground" : "text-muted-foreground")}>{r.how}</span>
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Part>

      <Part title="Published only as a pointer" count={pointers.length} description="The package carries each one's title, address, hash and retrieval date so a reader can find and check it, but not its bytes.">
        {pointers.length === 0 ? (
          <Small>Every source the piece cites is cleared for publishing in full.</Small>
        ) : (
          <details>
            <summary className="cursor-pointer text-sm">
              {pointers.length} source{pointers.length === 1 ? "" : "s"}: {pointers.filter((s) => !s.rights.decided).length} undecided, {pointers.filter((s) => s.rights.decided).length} decided as a pointer
            </summary>
            <ul className="mt-1 space-y-1">
              {pointers.map((s) => (
                <li key={s.id} className="flex flex-wrap items-start gap-2 text-xs">
                  <Ref id={s.id} />
                  <span className="min-w-0 flex-1 text-muted-foreground">{s.rights.reason ?? "redistribution not cleared"}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </Part>

      <Part id="rights" title="Rights" description="A source's bytes are published only when a person clears them. Rules first: one decision covers every source they fit.">
        <RightsPart live={live} sources={p.sources} rules={d.rules} figures={p.figures} canWrite={reporter} />
      </Part>

      <Part title="Preview and check" description="Build the package as it stands, marked as a preview, and run reproduce on it. It opens in its own tab.">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={preview.running} onClick={build}>
            {preview.running ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
            {preview.running ? STEP_WORD[stepOf(preview.job)] ?? "Building…" : last ? "Build a new preview" : "Build a preview"}
          </Button>
          {last && (
            <Button asChild size="sm" variant="outline">
              <a href={`${live.base}/package/preview/${encodeURIComponent(last.id)}/`} target="_blank" rel="noreferrer noopener">
                Open the preview <ExternalLink aria-hidden="true" />
              </a>
            </Button>
          )}
        </div>
        <ErrorBanner message={refused || preview.error} />
        {!last ? <Small>No preview yet. Build one to read the package as a stranger would, and to see which of its numbers reproduce.</Small> : <Reproduce last={last} />}
      </Part>

      <Part
        title="Export for publication"
        description="Download the piece ready to share, print to PDF, or paste into a newsletter or CMS—with footnotes tied to claims and sources."
      >
        <div className="flex flex-wrap gap-2">
          {([
            ["html", "Interactive Reader (.html)"],
            ["markdown", "Markdown with footnotes (.md)"],
            ["cms", "Substack / CMS HTML (.html)"],
            ["docx", "Word document (.docx)"],
            ["bibtex", "BibTeX (.bib)"],
            ["ris", "RIS (.ris)"],
          ] as const).map(([fmt, label]) => (
            <Button key={fmt} size="sm" variant="outline" asChild>
              <a href={`${live.base}/package/export?format=${fmt}`} download>
                <Download aria-hidden="true" />
                {label}
              </a>
            </Button>
          ))}
          <Button size="sm" variant="outline" onClick={() => copyExport("cms")}>
            <Copy aria-hidden="true" />
            {copiedFormat === "cms" ? "Copied CMS HTML" : "Copy CMS HTML"}
          </Button>
          <Button size="sm" variant="outline" onClick={() => copyExport("markdown")}>
            <Copy aria-hidden="true" />
            {copiedFormat === "markdown" ? "Copied Markdown" : "Copy Markdown"}
          </Button>
          <Button size="sm" variant="outline" onClick={() => copyExport("receipt")}>
            <Copy aria-hidden="true" />
            {copiedFormat === "receipt" ? "Copied Verification Receipt" : "Copy Verification Receipt"}
          </Button>
          {(d as PackageRead & { publishHook?: boolean }).publishHook && (
            <Button size="sm" disabled={!reporter || hookBusy} onClick={runPublishHook}>
              <ExternalLink aria-hidden="true" />
              {hookBusy ? "Publishing…" : "Deploy via publish hook"}
            </Button>
          )}
        </div>
        <ErrorBanner message={hookErr} />
        {hookMsg && (
          <p role="status" className="text-xs text-muted-foreground">
            {hookMsg}{" "}
            {hookUrl && (
              <a className="underline" href={hookUrl} target="_blank" rel="noreferrer noopener">
                {hookUrl}
              </a>
            )}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-xs text-muted-foreground">Inline preview:</span>
          <Button size="xs" variant={exportPreview === "html" ? "default" : "outline"} onClick={() => toggleExportPreview("html")}>
            <Eye aria-hidden="true" />
            {exportPreview === "html" ? "Hide Reader preview" : "Preview Reader HTML"}
          </Button>
          <Button size="xs" variant={exportPreview === "markdown" ? "default" : "outline"} onClick={() => toggleExportPreview("markdown")}>
            <Eye aria-hidden="true" />
            {exportPreview === "markdown" ? "Hide Markdown preview" : "Preview Markdown"}
          </Button>
        </div>
        {exportPreview && (
          <div className="rounded-md border overflow-hidden">
            {exportBusy ? (
              <div className="p-4">
                <Small>Loading preview…</Small>
              </div>
            ) : exportPreview === "html" ? (
              <iframe
                title="Interactive Reader export preview"
                srcDoc={exportBody}
                sandbox="allow-scripts"
                className="h-[65vh] w-full bg-white"
              />
            ) : (
              <pre className="max-h-[65vh] overflow-auto p-3 text-xs leading-relaxed whitespace-pre-wrap">{exportBody}</pre>
            )}
          </div>
        )}
        {!p.ok && <Small>Exports are marked as draft previews until every release blocker above clears.</Small>}
      </Part>

      {(d as PackageRead & { custody?: { counts: { complete: number; partial: number; pointer_only: number; total: number }; shared_origins: { kind: string; label: string; sources: string[] }[] } }).custody && (() => {
        const custody = (d as PackageRead & { custody: { counts: { complete: number; partial: number; pointer_only: number; total: number }; shared_origins: { kind: string; label: string; sources: string[] }[] } }).custody;
        return (
          <Part
            title="Custody & independence audit"
            description="Checked deterministically against the Berkeley Protocol minimum capture set (address, held copy, SHA-256 hash, timestamp, collector, method, extracted text)."
          >
            <p className="text-sm">
              {custody.counts.total} source{custody.counts.total === 1 ? "" : "s"}:{" "}
              <span className="font-medium">{custody.counts.complete} complete</span>, {custody.counts.partial} partial, {custody.counts.pointer_only} pointer-only.
            </p>
            {custody.shared_origins.length > 0 && (
              <div className="space-y-1 text-xs text-muted-foreground">
                <p className="font-medium text-foreground">Shared-origin sources (counted once for independence):</p>
                <ul className="list-disc pl-4 space-y-0.5">
                  {custody.shared_origins.map((c, idx) => (
                    <li key={idx}>
                      {c.sources.map((id, i) => (
                        <span key={id}>
                          {i > 0 ? ", " : ""}
                          <Ref id={id} />
                        </span>
                      ))}{" "}
                      — {c.label}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Part>
        );
      })()}

      <Part title={correcting ? "Release a correction" : "Release"} description="A release is permanent: it is never edited, only corrected by a later release. It is a person's act.">
        {d.releases.length > 0 && <Small>Earlier releases: {d.releases.map((r) => r.id).join(", ")}.</Small>}
        {!p.ok && <Small>Clear what blocks release first; the release stays unavailable until then.</Small>}
        {correcting && (
          <label className="grid max-w-2xl gap-1 text-xs font-medium">
            What this release corrects
            <TextArea value={correct} onChange={(e) => setCorrect(e.target.value)} placeholder="What changed, and why, in a sentence or two. It is printed on the corrected release." />
          </label>
        )}
        <Button size="sm" disabled={!reporter || !p.ok || release.running || (correcting && !correct.trim())} onClick={() => setConfirm(true)}>
          {release.running ? "Releasing…" : correcting ? "Release the correction…" : "Release…"}
        </Button>
        {!reporter && <Small>Releasing is a reporter's act.</Small>}
        <ErrorBanner message={release.error} />
        {release.result && (
          <p role="status" className="text-sm">
            Released {release.result.release.id}. {release.result.reproduce.ok ? "Reproduce passed." : "Reproduce found problems; see the table above after a new preview."}
          </p>
        )}
        <ConfirmDialog
          open={confirm}
          onOpenChange={setConfirm}
          title={`Release ${nextId}?`}
          consequence={
            <div className="space-y-2">
              <p>
                This publishes {PIECE[p.piece.kind] ?? "the piece"} as release <span className="font-mono">{nextId}</span>, written to <span className="font-mono">{place}</span> inside this notebook.
              </p>
              <p>It is permanent: it is never edited, only corrected by a later release. {last ? `The last preview was built ${stamp(last.at)}.` : "No preview has been built: read one first."}</p>
              {correcting && <p>It corrects {d.next.corrects ?? d.releases.at(-1)?.id}: “{correct.trim()}”.</p>}
            </div>
          }
          confirmLabel={`Release ${nextId}`}
          onConfirm={doRelease}
        />
      </Part>
    </div>
  );
}

function Reproduce({ last }: { last: Last }) {
  const r = last.reproduce;
  const failed = r.rows.filter((x) => resultTone(x.result) === "failed").length;
  return (
    <div className="space-y-2">
      <p className="text-sm">
        Preview built {stamp(last.at)} by <By by={last.by} />.{" "}
        {r.ok ? (
          "Every check passed."
        ) : (
          <span className="font-medium text-destructive">
            {failed || "Some"} check{failed === 1 ? "" : "s"} failed.
          </span>
        )}{" "}
        {r.files} files checked against the manifest.
      </p>
      <p className="text-sm font-medium">{coverageLine(r.coverage)}</p>
      {r.rows.length > 0 && (
        <div className="max-h-[60vh] overflow-auto rounded-md border">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-background text-muted-foreground">
              <tr className="border-b">
                <th className="px-2 py-1 font-medium">Check</th>
                <th className="px-2 py-1 font-medium">Item</th>
                <th className="px-2 py-1 font-medium">Result</th>
                <th className="px-2 py-1 font-medium">Detail</th>
              </tr>
            </thead>
            <tbody>
              {r.rows.map((row, i) => {
                const tone = resultTone(row.result);
                return (
                  <tr key={i} className="border-b align-top last:border-0">
                    <td className="px-2 py-1 whitespace-nowrap text-muted-foreground">{row.check}</td>
                    <td className="px-2 py-1 font-mono whitespace-nowrap">{row.item}</td>
                    <td className={cn("px-2 py-1 whitespace-nowrap", tone === "failed" ? "font-medium text-destructive" : tone === "passed" ? "text-foreground" : "text-muted-foreground")}>
                      {tone === "failed" ? <CircleX className="mr-1 inline size-3" aria-hidden="true" /> : tone === "passed" ? <CircleCheck className="mr-1 inline size-3" aria-hidden="true" /> : null}
                      {row.result}
                    </td>
                    <td className="px-2 py-1 text-muted-foreground [overflow-wrap:anywhere]">{row.detail}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
