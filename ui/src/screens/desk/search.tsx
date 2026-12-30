// Search across every notebook on the desk: claims, sources, questions, and extraction tables.
import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Small } from "@/components/shell";
import { nbHref, type ScreenId } from "@/workbench/routes";

type SearchHit = {
  slug: string;
  notebook: string;
  kind: "notebook" | "claim" | "question" | "source" | "table";
  id: string;
  title: string;
  snippet: string;
  screen: ScreenId;
};

const KIND_LABEL: Record<SearchHit["kind"], string> = {
  notebook: "Notebook",
  claim: "Claim",
  question: "Question",
  source: "Source",
  table: "Table",
};

function hitHref(hit: SearchHit): string {
  if (hit.kind === "claim") return nbHref(hit.slug, "claims", [], { q: hit.id });
  if (hit.kind === "source") return nbHref(hit.slug, "sources", [], { q: hit.id });
  if (hit.kind === "question") return nbHref(hit.slug, "questions", [hit.id]);
  if (hit.kind === "table") return nbHref(hit.slug, "tables");
  return nbHref(hit.slug, "overview");
}

export function DeskSearch() {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setHits([]);
      setBusy(false);
      return;
    }
    let cancelled = false;
    setBusy(true);
    const timer = window.setTimeout(async () => {
      try {
        const res = await fetch(`/api/desk/search?q=${encodeURIComponent(q)}&limit=25`, { credentials: "same-origin" });
        if (!res.ok || cancelled) return;
        const data = (await res.json()) as { hits?: SearchHit[] };
        if (!cancelled) setHits(data.hits ?? []);
      } catch {
        if (!cancelled) setHits([]);
      } finally {
        if (!cancelled) setBusy(false);
      }
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

  const active = query.trim().length >= 2;

  return (
    <div className="space-y-2">
      <label className="relative block max-w-md">
        <span className="sr-only">Search across all notebooks</span>
        <Search className="pointer-events-none absolute left-2.5 top-2.5 size-3.5 text-muted-foreground" aria-hidden="true" />
        <Input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search claims, sources, questions & tables across all notebooks…"
          className="h-8 pl-8 text-xs"
        />
      </label>
      {active && (
        <div className="rounded-md border p-2.5 space-y-1.5">
          {busy ? (
            <Small>Searching across notebooks…</Small>
          ) : hits.length === 0 ? (
            <Small>No matching items across your notebooks.</Small>
          ) : (
            <ul className="divide-y text-xs">
              {hits.map((hit, idx) => (
                <li key={`${hit.slug}-${hit.kind}-${hit.id}-${idx}`} className="py-1.5 first:pt-0 last:pb-0">
                  <a href={hitHref(hit)} className="block hover:underline">
                    <span className="font-mono text-[11px] text-muted-foreground">{KIND_LABEL[hit.kind]} · {hit.id}</span>{" "}
                    <span className="font-medium text-foreground">{hit.title}</span>{" "}
                    <span className="text-muted-foreground">in {hit.notebook}</span>
                  </a>
                  {hit.snippet && <p className="mt-0.5 line-clamp-2 text-muted-foreground">{hit.snippet}</p>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
