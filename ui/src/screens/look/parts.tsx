// Parts the three ways of looking share: a field's spread in one small picture, what a chart form
// shows and hides, its honesty notes, a CSV the server holds as a table, and talking to the agent.
import { useCallback, useEffect, useState } from "react";
import { CircleCheck, CircleDashed } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Small } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { fmt, type ChartNote, type ChartWords, type Field } from "@/screens/look/logic";

/** Send the agent a message, or queue it when it is busy. Returns what happened, in words. */
export function useTalk(live: Live) {
  const [said, setSaid] = useState("");
  const talk = useCallback(
    async (prompt: string, label: string) => {
      const busy = live.agentStore.get().busy;
      try {
        await (busy ? live.agentCommands.queue : live.agentCommands.send)(prompt, "quick", label);
        setSaid(busy ? "Queued for the agent: it starts when its current work finishes. Its answer shows in the agent panel." : "Sent to the agent. Its answer shows in the agent panel.");
      } catch (e) {
        setSaid(e instanceof Error ? e.message : "The agent could not be reached.");
      }
    },
    [live],
  );
  return { talk, said, clear: () => setSaid("") };
}

/** A field's spread: a box for a measure, the top values for a category. Drawn in theme tokens. */
export function Spark({ f }: { f: Field }) {
  const s = f.summary;
  if (s && s.min !== null && s.max !== null && s.max > s.min) {
    const x = (v: number | null) => (v === null ? null : 4 + ((v - s.min!) / (s.max! - s.min!)) * 112);
    const [q1, q3, med] = [x(s.q1), x(s.q3), x(s.median)];
    return (
      <svg width="120" height="16" role="img" aria-label={`${f.label}: from ${fmt(s.min)} to ${fmt(s.max)}, median ${fmt(s.median)}`} className="text-muted-foreground">
        <line x1="4" x2="116" y1="8" y2="8" stroke="currentColor" />
        {q1 !== null && q3 !== null && <rect x={q1} y="3" width={Math.max(1, q3 - q1)} height="10" className="fill-muted stroke-muted-foreground" />}
        {med !== null && <line x1={med} x2={med} y1="2" y2="14" className="stroke-foreground" strokeWidth="2" />}
      </svg>
    );
  }
  if (f.top.length) {
    const total = f.top.reduce((a, t) => a + (t.n ?? 0), 0) || 1;
    let at = 0;
    const shades = ["fill-chart-5", "fill-chart-4", "fill-chart-3", "fill-chart-2", "fill-chart-1", "fill-muted"];
    return (
      <svg width="120" height="16" role="img" aria-label={`${f.label}: most common ${f.top.slice(0, 3).map((t) => `${t.value} (${t.n})`).join(", ")}`}>
        {f.top.slice(0, 6).map((t, i) => {
          const w = ((t.n ?? 0) / total) * 116;
          const r = (
            <rect key={i} x={2 + at} y="3" width={Math.max(1, w - 1)} height="10" className={shades[i]}>
              <title>
                {t.value}: {t.n}
              </title>
            </rect>
          );
          at += w;
          return r;
        })}
      </svg>
    );
  }
  return null;
}

export function Words({ words }: { words: ChartWords | null }) {
  if (!words || (!words.subtitle && !words.source)) return null;
  return (
    <div className="text-sm [overflow-wrap:anywhere]">
      {words.subtitle && <p className="text-muted-foreground">{words.subtitle}</p>}
      {words.source && <p className="text-xs text-muted-foreground">Source: {words.source}</p>}
    </div>
  );
}

/** What a form shows well, what it hides, and the mistakes it invites. */
export function Qualities({ shows, hides, mistakes }: { shows: string; hides: string; mistakes: string[] }) {
  if (!shows && !hides && !mistakes.length) return null;
  return (
    <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[9rem_1fr]">
      {shows && (
        <>
          <dt className="text-xs font-medium text-muted-foreground">Shows well</dt>
          <dd>{shows}</dd>
        </>
      )}
      {hides && (
        <>
          <dt className="text-xs font-medium text-muted-foreground">Hides</dt>
          <dd>{hides}</dd>
        </>
      )}
      {mistakes.length > 0 && (
        <>
          <dt className="text-xs font-medium text-muted-foreground">Mistakes it invites</dt>
          <dd>
            <ul className="list-disc space-y-0.5 pl-4">
              {mistakes.map((m, i) => (
                <li key={i}>{m}</li>
              ))}
            </ul>
          </dd>
        </>
      )}
    </dl>
  );
}

/** Each honesty note: what a reader could misread, the fix, and whether it is already in the figure. */
export function HonestyNotes({ notes }: { notes: ChartNote[] }) {
  if (!notes.length) return <Small>The chart tool has no honesty notes for this form.</Small>;
  return (
    <div className="space-y-1">
      <h4 className="text-xs font-medium">What a reader could misread</h4>
      <ul className="space-y-1.5 text-sm">
        {notes.map((n, i) => (
          <li key={i} className="flex items-start gap-1.5">
            {n.applied ? <CircleCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" /> : <CircleDashed className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />}
            <span>
              <span className={cn("mr-1 text-xs font-medium", n.applied ? "text-foreground" : "text-muted-foreground")}>{n.applied ? "Fixed in the figure:" : "Not fixed, up to you:"}</span>
              {n.misread} {n.fix && <span className="text-muted-foreground">{n.applied ? "Done: " : "Fix: "}{n.fix}</span>}
              {n.detail && <span className="block text-xs text-muted-foreground">{n.detail}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Split CSV text into rows (quoted fields, doubled quotes, newlines inside quotes). */
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(cell);
      cell = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows.filter((r) => r.length > 1 || r[0]);
}

/** A CSV the server holds, shown as a table (its first rows), with a download. */
export function CsvTable({ url, limit = 40 }: { url: string; limit?: number }) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let on = true;
    fetch(url, { credentials: "same-origin" })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`The table could not be read (the server answered ${r.status}).`))))
      .then(
        (t) => on && setText(t),
        (e) => on && setError(e.message),
      );
    return () => {
      on = false;
    };
  }, [url]);
  if (error) return <p className="text-xs text-destructive">{error}</p>;
  if (text === null) return <Small>Reading the table…</Small>;
  const [header = [], ...rows] = parseCsv(text);
  const numeric = header.map((_, k) => rows.length > 0 && rows.every((r) => r[k] === "" || r[k] === undefined || !isNaN(Number(r[k]))));
  return (
    <div className="space-y-1">
      <div className="max-h-80 overflow-auto rounded-md border">
        <table className="w-full text-xs">
          <thead>
            <tr>
              {header.map((h, k) => (
                <th key={k} className={cn("sticky top-0 border-b bg-background px-2 py-1 font-medium", numeric[k] ? "text-right" : "text-left")}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, limit).map((r, i) => (
              <tr key={i} className="border-b last:border-0">
                {header.map((_, k) => (
                  <td key={k} className={cn("px-2 py-0.5", numeric[k] && "text-right tabular-nums")}>
                    {r[k]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="flex flex-wrap items-baseline gap-2 text-xs text-muted-foreground">
        {rows.length > limit ? `The first ${limit} of ${rows.length} rows.` : `${rows.length} rows.`}
        <Button asChild size="xs" variant="ghost">
          <a href={`${url}?download=1`}>Download the CSV</a>
        </Button>
      </p>
    </div>
  );
}
