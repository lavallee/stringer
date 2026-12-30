// The leads tray: addresses the agent or a person noted and nobody has captured yet. Capturing
// one makes it a source with a held copy (flip's add-source); dismissing is in bulk, because
// most leads are passed over together.
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Empty, stamp } from "@/components/shell";
import type { Lead } from "@/logic/types";
import type { Workbench } from "@/workbench/context";
import { By } from "@/workbench/evidence";
import { ActStatus, useAct } from "@/screens/overview/parts";
import { domain } from "@/screens/sources/logic";

export function LeadsTray({ leads, wb }: { leads: Lead[]; wb: Workbench }) {
  const act = useAct();
  const [picked, setPicked] = useState<Set<string>>(() => new Set());
  const [reason, setReason] = useState("");
  const [capturing, setCapturing] = useState("");
  const live = new Set(leads.map((l) => l.url));
  const chosen = [...picked].filter((url) => live.has(url));
  const toggle = (url: string) =>
    setPicked((current) => {
      const next = new Set(current);
      if (next.has(url)) next.delete(url);
      else next.add(url);
      return next;
    });
  if (!leads.length) return <Empty>No leads waiting. When the agent finds an address worth reading and does not capture it, it is listed here to capture or pass over.</Empty>;
  const dismiss = () =>
    act.run(
      "dismiss",
      async () => {
        for (const url of chosen) await wb.live.act("lead.dismiss", { url, ...(reason.trim() ? { reason: reason.trim() } : {}) });
        setPicked(new Set());
        setReason("");
      },
      `Dismissed ${chosen.length} lead${chosen.length === 1 ? "" : "s"}.`,
    );
  const capture = (url: string) => {
    setCapturing(url);
    act.run("capture", () => wb.live.act("source.add", { url }), "Captured. It is a source now, with a held copy, and the standards grade it.").finally(() => setCapturing(""));
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <label className="inline-flex items-center gap-1.5">
          <input
            type="checkbox"
            className="size-3.5 accent-foreground"
            checked={chosen.length === leads.length}
            ref={(el) => {
              if (el) el.indeterminate = chosen.length > 0 && chosen.length < leads.length;
            }}
            onChange={(event) => setPicked(event.target.checked ? new Set(leads.map((l) => l.url)) : new Set())}
          />
          Select all
        </label>
        {chosen.length > 0 && (
          <>
            <Input className="h-7 w-56 text-xs" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Why (optional)" aria-label="Why these are dismissed" />
            <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={dismiss}>
              {act.busy === "dismiss" ? "Dismissing…" : `Dismiss ${chosen.length}`}
            </Button>
          </>
        )}
      </div>
      <ul className="divide-y">
        {leads.map((lead) => (
          <li key={lead.url} className="flex items-start gap-2 py-2 text-sm">
            <input type="checkbox" className="mt-1 size-3.5 shrink-0 accent-foreground" checked={picked.has(lead.url)} onChange={() => toggle(lead.url)} aria-label={`Select ${lead.title || lead.url}`} />
            <span className="min-w-0 flex-1">
              <a href={lead.url} target="_blank" rel="noreferrer noopener" className="line-clamp-2 hover:underline">
                {lead.title || lead.url}
              </a>
              <span className="mt-0.5 block text-xs text-muted-foreground">
                {[domain(lead.url), lead.query && `found searching “${lead.query}”`].filter(Boolean).join(" · ")}
                {lead.by && (
                  <>
                    {" · "}
                    <By by={lead.by} />
                  </>
                )}
                {lead.at && ` · ${stamp(lead.at)}`}
              </span>
              {lead.snippet && <span className="mt-0.5 line-clamp-2 text-xs">{lead.snippet}</span>}
            </span>
            <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={() => capture(lead.url)} aria-label={`Capture ${lead.title || lead.url}`}>
              {capturing === lead.url ? "Capturing…" : "Capture"}
            </Button>
          </li>
        ))}
      </ul>
      <ActStatus error={act.error} done={act.done} />
    </div>
  );
}
