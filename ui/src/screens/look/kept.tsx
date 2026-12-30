// Kept charts: what a person kept from "Show for the story", listed, and one opened in place with
// what it supports, what it shows and hides, its honesty notes and the dataset caveats recorded
// with it. Reads `GET /figures/kept/{id}` and its files.
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, ErrorBanner, Loading, day } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { useLive } from "@/logic/live";
import { By, Refs } from "@/workbench/evidence";
import { DataNotes } from "@/screens/datasets/notes";
import type { Caveat } from "@/screens/datasets/logic";
import type { ChartNote, ChartWords, KeptSummary } from "@/screens/look/logic";
import { HonestyNotes, Qualities, Words } from "@/screens/look/parts";

type Kept = {
  id: string;
  title: string;
  form: string;
  variant: string | null;
  reason: string;
  shows: string;
  hides: string;
  mistakes: string[];
  words: ChartWords | null;
  notes: ChartNote[];
  serves: { text: string; claim: string | null; reader_question: string | null };
  claims: string[];
  sources: string[];
  from: { id: string; title: string; rows: number | null } | null;
  rendering: string | null;
  table?: string | null;
  text?: string | null;
  kept_by: string;
  kept_at: string;
  dataset_caveats: Caveat[];
};

export function KeptList({ charts, open, at }: { charts: KeptSummary[]; open: (id: string) => void; at: string }) {
  if (!charts.length) return <Empty>No chart is kept yet. In “Show for the story”, choose a claim, ask how to show it, and keep the option that serves it: it is recorded with the claims it supports and the dataset caveats in force.</Empty>;
  return (
    <ul className="divide-y" aria-label="Kept charts">
      {charts.map((c) => (
        <li key={c.id}>
          <button type="button" onClick={() => open(c.id === at ? "" : c.id)} aria-expanded={c.id === at} className={cn("flex w-full flex-wrap items-baseline gap-x-3 gap-y-1 px-1 py-2 text-left hover:bg-muted/40 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", c.id === at && "bg-muted/40")}>
            <span className="min-w-0 flex-1 text-sm font-medium">{c.title}</span>
            <span className="text-xs text-muted-foreground">{c.error ? `Cannot be read: ${c.error}` : c.form}</span>
            <span className="text-xs text-muted-foreground">{c.claims.length ? `supports ${c.claims.join(", ")}` : "supports no claim"}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function KeptView({ live, id }: { live: Live; id: string }) {
  const read = useLive<Kept>(`${live.base}/figures/kept/${encodeURIComponent(id)}`, false);
  const c = read.data;
  if (read.error) return <ErrorBanner message={read.error} onRetry={read.refetch} />;
  if (read.missing) return <Empty>That chart is no longer kept in this notebook.</Empty>;
  if (!c) return <Loading what="the chart" />;
  const file = (f: string) => `${live.base}/figures/kept/${encodeURIComponent(id)}/${f}`;
  return (
    <article aria-label={c.title} className="space-y-3 rounded-md border p-3 sm:p-4">
      <div className="space-y-0.5">
        <h3 className="text-base font-medium">{c.title}</h3>
        <p className="flex flex-wrap items-center gap-x-1 text-xs text-muted-foreground">
          {c.form}
          {c.variant ? ` (${c.variant})` : ""} · kept {day(c.kept_at)} by <By by={c.kept_by} />
          {c.from ? ` · from ${c.from.title}${c.from.rows !== null ? `, ${c.from.rows.toLocaleString("en-US")} rows` : ""}` : ""}
        </p>
      </div>
      {c.rendering && <img src={file("chart.svg")} alt={[c.words?.title, c.words?.subtitle].filter(Boolean).join(". ") || c.title} className="w-full max-w-[860px] rounded-sm bg-white" />}
      {c.text && <blockquote className="max-w-prose rounded-md bg-muted/50 px-3 py-2 font-serif text-lg leading-relaxed">{c.text}</blockquote>}
      <Words words={c.words} />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-xs text-muted-foreground">Supports</span>
        <Refs ids={c.claims} none="no claim" />
        {c.serves.reader_question && <span className="font-mono text-xs">{c.serves.reader_question}</span>}
      </div>
      {c.dataset_caveats.length > 0 && <DataNotes caveats={c.dataset_caveats} compact={false} />}
      <Qualities shows={c.shows} hides={c.hides} mistakes={c.mistakes} />
      <HonestyNotes notes={c.notes} />
      <div className="flex flex-wrap gap-2">
        {c.rendering && (
          <Button asChild size="xs" variant="outline">
            <a href={`${file("chart.svg")}?download=1`}>
              <Download aria-hidden="true" /> The chart (SVG)
            </a>
          </Button>
        )}
        <Button asChild size="xs" variant="outline">
          <a href={`${file("rows.csv")}?download=1`}>
            <Download aria-hidden="true" /> Its rows (CSV)
          </a>
        </Button>
        <Button asChild size="xs" variant="outline">
          <a href={`${file("chart.json")}?download=1`}>
            <Download aria-hidden="true" /> Its record (JSON)
          </a>
        </Button>
      </div>
      {c.sources.length > 0 && (
        <p className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
          Drawn from <Refs ids={c.sources} />
        </p>
      )}
    </article>
  );
}
