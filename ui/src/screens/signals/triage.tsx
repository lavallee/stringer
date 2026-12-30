// The eight triage dimensions side by side: the agent's draft and the person's own mark, each
// with its note. Any dimension can be edited in place. Nothing here adds them up.
import { useState } from "react";
import { Bot, Pencil, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Small } from "@/components/shell";
import { command } from "@/lib/transport";
import { By } from "@/workbench/evidence";
import { Input, MarkGlyph, useAct } from "@/screens/forms/parts";
import { ErrorBanner } from "@/components/shell";
import { MARKS, triageRows, type Mark, type Signal, type TriageRow } from "./logic";

export function TriageTable({ signal }: { signal: Signal }) {
  const rows = triageRows(signal);
  const hasDraft = Boolean(signal.draft);
  const [editing, setEditing] = useState<string | null>(null);
  return (
    <div role="table" aria-label="Triage on eight separate dimensions" className="rounded-md border">
      <div
        role="row"
        className={`hidden gap-3 border-b bg-muted/40 px-3 py-1.5 text-xs font-medium text-muted-foreground sm:grid ${hasDraft ? "sm:grid-cols-[10rem_1fr_1fr]" : "sm:grid-cols-[10rem_1fr]"}`}
      >
        <span role="columnheader">Dimension</span>
        {hasDraft && (
          <span role="columnheader" className="inline-flex items-center gap-1">
            <Bot className="size-3" aria-hidden="true" /> Agent's draft
          </span>
        )}
        <span role="columnheader" className="inline-flex items-center gap-1">
          <User className="size-3" aria-hidden="true" /> Yours
        </span>
      </div>
      <div className="divide-y">
        {rows.map((row) => (
          <Row key={row.id} row={row} signal={signal} hasDraft={hasDraft} editing={editing === row.id} onEdit={(on) => setEditing(on ? row.id : null)} />
        ))}
      </div>
    </div>
  );
}

function Cell({ mark, note, by, empty }: { mark?: Mark; note?: string; by?: string; empty: string }) {
  if (!mark) return <span className="text-xs text-muted-foreground">{empty}</span>;
  return (
    <div className="space-y-0.5">
      <MarkGlyph mark={mark} />
      {note && <p className="text-xs leading-snug">{note}</p>}
      {by && (
        <p className="text-[11px] text-muted-foreground">
          <By by={by} />
        </p>
      )}
    </div>
  );
}

function Row({ row, signal, hasDraft, editing, onEdit }: { row: TriageRow; signal: Signal; hasDraft: boolean; editing: boolean; onEdit: (on: boolean) => void }) {
  return (
    <div role="row" className={`grid gap-x-3 gap-y-1.5 px-3 py-2 ${hasDraft ? "sm:grid-cols-[10rem_1fr_1fr]" : "sm:grid-cols-[10rem_1fr]"}`}>
      <div role="rowheader">
        <p className="text-xs font-medium">{row.label}</p>
        <p className="text-[11px] leading-snug text-muted-foreground">{row.ask}</p>
      </div>
      {hasDraft && (
        <div role="cell">
          <p className="mb-0.5 text-[11px] text-muted-foreground sm:hidden">Agent's draft</p>
          <Cell mark={row.draft?.mark} note={row.draft?.note} empty="The agent gave no mark" />
        </div>
      )}
      <div role="cell">
        <p className="mb-0.5 text-[11px] text-muted-foreground sm:hidden">Yours</p>
        {editing ? (
          <Editor row={row} signal={signal} done={() => onEdit(false)} />
        ) : (
          <div className="flex items-start justify-between gap-2">
            <Cell mark={row.mine?.mark} note={row.mine?.note} by={row.mine ? row.mine.by : undefined} empty="Not marked yet" />
            <Button size="xs" variant="ghost" onClick={() => onEdit(true)} aria-label={`${row.mine ? "Edit" : "Mark"} ${row.label}`}>
              <Pencil aria-hidden="true" /> {row.mine ? "Edit" : "Mark"}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

function Editor({ row, signal, done }: { row: TriageRow; signal: Signal; done: () => void }) {
  const start = row.mine ?? row.draft;
  const [mark, setMark] = useState<Mark>(start?.mark ?? "unknown");
  const [note, setNote] = useState(start?.note ?? "");
  const { busy, error, run } = useAct();
  return (
    <form
      className="space-y-1.5"
      onSubmit={async (event) => {
        event.preventDefault();
        const ok = await run("save", () => command("signal-triage", { id: signal.id, dimension: row.id, mark, note }));
        if (ok) done();
      }}
    >
      <label className="sr-only" htmlFor={`m-${signal.id}-${row.id}`}>
        Mark for {row.label}
      </label>
      <NativeSelect size="sm" id={`m-${signal.id}-${row.id}`} value={mark} onChange={(event) => setMark(event.target.value as Mark)}>
        {MARKS.map((m) => (
          <NativeSelectOption key={m} value={m}>
            {m}
          </NativeSelectOption>
        ))}
      </NativeSelect>
      <label className="sr-only" htmlFor={`n-${signal.id}-${row.id}`}>
        Note for {row.label}
      </label>
      <Input id={`n-${signal.id}-${row.id}`} className="h-7 text-xs" placeholder="One plain sentence (optional)" value={note} onChange={(event) => setNote(event.target.value)} />
      <ErrorBanner message={error} />
      <div className="flex gap-1.5">
        <Button type="submit" size="xs" disabled={Boolean(busy)}>
          {busy ? "Saving…" : "Save"}
        </Button>
        <Button type="button" size="xs" variant="outline" disabled={Boolean(busy)} onClick={done}>
          Cancel
        </Button>
      </div>
      {!row.mine && row.draft && <Small>Started from the agent's draft. Saving makes it your mark.</Small>}
    </form>
  );
}
