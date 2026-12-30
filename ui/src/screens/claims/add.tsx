// Record a claim directly from the Claims screen, citing one or more held sources via flip's
// `claim.add` action so anyone can build an evidence table without touching the CLI.
import React, { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Workbench } from "@/workbench/context";
import { ActStatus, useAct } from "@/screens/overview/parts";

export function AddClaimPanel({ wb }: { wb: Workbench }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [notes, setNotes] = useState("");
  const [picked, setPicked] = useState<Set<string>>(() => new Set());
  const [loadBearing, setLoadBearing] = useState(false);
  const act = useAct();
  const sources = wb.live.picture?.snapshot.sources ?? [];

  if (!open) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
          <Plus className="mr-1.5 size-3.5" aria-hidden="true" />
          Add a claim
        </Button>
        <span className="text-xs text-muted-foreground">Record a factual claim and link it to the sources that support it.</span>
      </div>
    );
  }

  const toggleSource = (id: string) =>
    setPicked((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    act.run(
      "claim-add",
      async () => {
        await wb.live.act("claim.add", {
          text: text.trim(),
          sources: [...picked],
          ...(loadBearing ? { load_bearing: true } : {}),
          ...(notes.trim() ? { notes: notes.trim() } : {}),
        });
        setText("");
        setNotes("");
        setPicked(new Set());
        setLoadBearing(false);
      },
      "Claim recorded.",
    );
  };

  return (
    <form onSubmit={submit} className="rounded-md border p-3.5 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium">New claim</span>
        <button type="button" className="text-xs text-muted-foreground underline underline-offset-2" onClick={() => setOpen(false)}>
          Close
        </button>
      </div>
      <label className="grid gap-1 text-xs text-muted-foreground">
        Claim statement
        <textarea
          rows={2}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="State one specific, checkable fact…"
          className="w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
          required
        />
      </label>
      {sources.length > 0 && (
        <fieldset className="space-y-1">
          <legend className="text-xs text-muted-foreground">Supporting sources (optional)</legend>
          <div className="flex flex-wrap gap-1.5">
            {sources.map((s) => {
              const on = picked.has(s.id);
              return (
                <button
                  key={s.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggleSource(s.id)}
                  className={`rounded-md border px-2 py-0.5 text-xs transition-colors ${on ? "border-foreground bg-foreground text-background" : "border-input hover:bg-muted"}`}
                  title={s.title || s.url || s.id}
                >
                  <span className="font-mono">{s.id}</span>
                  {s.title ? ` · ${s.title.slice(0, 28)}` : ""}
                </button>
              );
            })}
          </div>
        </fieldset>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid flex-1 min-w-[14rem] gap-1 text-xs text-muted-foreground">
          Note or context (optional)
          <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Caveats, page number, or why it matters" />
        </label>
        <label className="flex h-9 items-center gap-1.5 text-xs">
          <input
            type="checkbox"
            className="size-3.5 accent-foreground"
            checked={loadBearing}
            onChange={(e) => setLoadBearing(e.target.checked)}
          />
          Load-bearing claim
        </label>
        <Button type="submit" size="sm" disabled={!text.trim() || Boolean(act.busy)}>
          {act.busy === "claim-add" ? "Recording…" : "Record claim"}
        </Button>
      </div>
      <ActStatus error={act.error} done={act.done} />
    </form>
  );
}
