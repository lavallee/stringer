// Structured extraction tables across the notebook's sources: define columns, record rows with
// source IDs and verbatim passages checked against the held copy, and export any table as CSV.
import React, { useState } from "react";
import { CheckCircle2, Download, Plus, Sparkles, Trash2, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Empty, ErrorBanner, Loading, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { useLive } from "@/logic/live";
import { useWorkbench } from "@/workbench/context";
import { By, Ref } from "@/workbench/evidence";
import { ActStatus, Part, useAct } from "@/screens/overview/parts";

type Column = { id: string; label: string; kind: string };
type Cell = { value: string; passage?: string; verified?: boolean };
type Row = { id: string; source?: string | null; cells: Record<string, Cell>; by?: string; at?: string };
type ExtractionTable = { id: string; title: string; description?: string; columns: Column[]; rows: Row[]; by?: string; at?: string };

const PRESETS: { label: string; title: string; description: string; columns: string }[] = [
  { label: "Document comparison", title: "Source comparison", description: "Compare key details across held documents.", columns: "Document, Key finding, Date, Caveat" },
  { label: "Contracts & spend", title: "Contracts and awards", description: "Track vendors, amounts and dates from official records.", columns: "Vendor, Amount, Date, Purpose" },
  { label: "Study matrix", title: "Evidence matrix", description: "Extract sample size, method and outcome across studies.", columns: "Study, Method, Sample, Outcome" },
];

export function TablesScreen({ route }: { route: Route }) {
  void route;
  const wb = useWorkbench()!;
  const live = wb.live;
  const read = useLive<{ tables: ExtractionTable[] }>(`${live.base}/tables`);
  const act = useAct();
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [columnsText, setColumnsText] = useState("");
  const [selectedId, setSelectedId] = useState<string>("");

  const tables = read.data?.tables ?? [];
  const active = tables.find((t) => t.id === selectedId) ?? tables[0] ?? null;

  const createTable = (event: React.FormEvent) => {
    event.preventDefault();
    const cols = columnsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .map((label) => ({ label, kind: "text" }));
    if (!title.trim() || !cols.length) return;
    act.run(
      "create",
      async () => {
        const res = (await live.run("table-new", { title: title.trim(), description: description.trim(), columns: cols })) as { table?: ExtractionTable };
        setTitle("");
        setDescription("");
        setColumnsText("");
        setCreating(false);
        if (res.table?.id) setSelectedId(res.table.id);
        read.refetch();
      },
      "Extraction table created.",
    );
  };

  if (!read.data && read.loading) return <Loading what="extraction tables" />;

  return (
    <div className="space-y-6">
      <ErrorBanner message={read.error} onRetry={read.refetch} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-prose text-sm">
          Extract structured rows across your sources. Each cell can carry a verbatim passage checked against the source&apos;s held copy, and any table exports to CSV.
        </p>
        <Button size="sm" variant="outline" onClick={() => setCreating((v) => !v)}>
          <Plus className="mr-1.5 size-3.5" aria-hidden="true" />
          New table
        </Button>
      </div>

      {creating && (
        <form onSubmit={createTable} className="rounded-md border p-3.5 space-y-3">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Table presets">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setTitle(p.title);
                  setDescription(p.description);
                  setColumnsText(p.columns);
                }}
                className="rounded-md border border-input px-2 py-1 text-xs hover:bg-muted"
              >
                {p.label}
              </button>
            ))}
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="grid gap-1 text-xs text-muted-foreground">
              Title
              <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Municipal contracts" required />
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">
              Columns (comma-separated)
              <Input value={columnsText} onChange={(e) => setColumnsText(e.target.value)} placeholder="Vendor, Amount, Date, Purpose" required />
            </label>
          </div>
          <label className="grid gap-1 text-xs text-muted-foreground">
            Description (optional)
            <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What each row represents" />
          </label>
          <div className="flex items-center gap-2">
            <Button type="submit" size="sm" disabled={!title.trim() || !columnsText.trim() || Boolean(act.busy)}>
              {act.busy === "create" ? "Creating…" : "Create table"}
            </Button>
            <button type="button" className="text-xs text-muted-foreground underline underline-offset-2" onClick={() => setCreating(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}

      <ActStatus error={act.error} done={act.done} />

      {tables.length === 0 ? (
        <Empty>No extraction tables yet. Create one above to pull comparable facts out of your sources into a verified matrix.</Empty>
      ) : (
        <div className="space-y-4">
          {tables.length > 1 && (
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Extraction tables">
              {tables.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={active?.id === t.id}
                  onClick={() => setSelectedId(t.id)}
                  className={`rounded-md border px-2.5 py-1 text-xs transition-colors ${active?.id === t.id ? "border-foreground bg-foreground text-background" : "border-input hover:bg-muted"}`}
                >
                  {t.title} ({t.rows.length})
                </button>
              ))}
            </div>
          )}

          {active && <ActiveTable table={active} onChange={read.refetch} />}
        </div>
      )}
    </div>
  );
}

function ActiveTable({ table, onChange }: { table: ExtractionTable; onChange: () => void }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const sources = live.picture?.snapshot.sources ?? [];
  const act = useAct();
  const [source, setSource] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [passages, setPassages] = useState<Record<string, string>>({});

  const addRow = (event: React.FormEvent) => {
    event.preventDefault();
    const cells: Record<string, { value: string; passage?: string }> = {};
    for (const col of table.columns) {
      const value = (values[col.id] ?? "").trim();
      const passage = (passages[col.id] ?? "").trim();
      if (value || passage) cells[col.id] = { value, ...(passage ? { passage } : {}) };
    }
    if (!Object.keys(cells).length) return;
    act.run(
      "add-row",
      async () => {
        await live.run("table-row-add", { table: table.id, ...(source ? { source } : {}), cells });
        setValues({});
        setPassages({});
        onChange();
      },
      "Row added.",
    );
  };

  const removeRow = (rowId: string) => {
    act.run(
      `del-${rowId}`,
      async () => {
        await live.run("table-row-delete", { table: table.id, row: rowId });
        onChange();
      },
      "Row removed.",
    );
  };

  const extractRows = () => {
    act.run(
      "extract",
      async () => {
        const res = (await live.run("table-extract", { table: table.id })) as { added?: number };
        onChange();
        if (!res.added) throw new Error("No matching rows were found in the held sources.");
      },
      "Extracted rows from held sources (check passage marks).",
    );
  };

  return (
    <Part
      title={table.title}
      count={table.rows.length}
      description={table.description || undefined}
      action={
        <div className="flex flex-wrap items-center gap-1.5">
          <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={extractRows}>
            <Sparkles className="mr-1 size-3.5" aria-hidden="true" />
            {act.busy === "extract" ? "Extracting…" : "Extract rows from sources"}
          </Button>
          <a
            href={`${live.base}/tables/${table.id}/csv`}
            className="inline-flex items-center gap-1 rounded-md border border-input px-2.5 py-1 text-xs hover:bg-muted"
            download
          >
            <Download className="size-3.5" aria-hidden="true" />
            Download CSV
          </a>
        </div>
      }
    >
      {table.rows.length === 0 ? (
        <Small>No rows yet. Add one below, or ask the agent to extract rows into {table.id}.</Small>
      ) : (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-20">Source</TableHead>
                {table.columns.map((col) => (
                  <TableHead key={col.id}>{col.label}</TableHead>
                ))}
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {table.rows.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="align-top text-xs">
                    {row.source ? <Ref id={row.source} /> : <span className="text-muted-foreground">—</span>}
                    {row.by && (
                      <div className="mt-1">
                        <By by={row.by} />
                      </div>
                    )}
                  </TableCell>
                  {table.columns.map((col) => {
                    const cell = row.cells[col.id];
                    return (
                      <TableCell key={col.id} className="align-top whitespace-normal text-sm">
                        {cell ? (
                          <div className="space-y-0.5">
                            <div className="flex items-center gap-1">
                              <span>{cell.value}</span>
                              {cell.verified === true && <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" aria-label="Passage matched held copy" />}
                              {cell.verified === false && <XCircle className="size-3.5 shrink-0 text-destructive" aria-label="Passage did not match held copy" />}
                            </div>
                            {cell.passage && <p className="text-xs italic text-muted-foreground">“{cell.passage}”</p>}
                          </div>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </TableCell>
                    );
                  })}
                  <TableCell className="align-top text-right">
                    <button
                      type="button"
                      onClick={() => removeRow(row.id)}
                      className="text-muted-foreground hover:text-destructive"
                      aria-label={`Remove row ${row.id}`}
                    >
                      <Trash2 className="size-3.5" aria-hidden="true" />
                    </button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      <form onSubmit={addRow} className="mt-4 rounded-md border border-dashed p-3 space-y-2.5">
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-xs text-muted-foreground">
            Source (optional)
            <NativeSelect size="sm" value={source} onChange={(e) => setSource(e.target.value)}>
              <NativeSelectOption value="">None</NativeSelectOption>
              {sources.map((s) => (
                <NativeSelectOption key={s.id} value={s.id}>
                  {s.id} — {(s.title || s.url || "").slice(0, 48)}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        </div>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {table.columns.map((col) => (
            <div key={col.id} className="space-y-1">
              <label className="grid gap-1 text-xs text-muted-foreground">
                {col.label}
                <Input
                  value={values[col.id] ?? ""}
                  onChange={(e) => setValues((cur) => ({ ...cur, [col.id]: e.target.value }))}
                  placeholder={`Value for ${col.label}`}
                />
              </label>
              <Input
                className="h-7 text-xs"
                value={passages[col.id] ?? ""}
                onChange={(e) => setPassages((cur) => ({ ...cur, [col.id]: e.target.value }))}
                placeholder="Exact quote from source (optional)"
                aria-label={`Exact quote for ${col.label}`}
              />
            </div>
          ))}
        </div>
        <Button type="submit" size="sm" disabled={Boolean(act.busy)}>
          {act.busy === "add-row" ? "Adding…" : "Add row"}
        </Button>
        <ActStatus error={act.error} done={act.done} />
      </form>
    </Part>
  );
}
