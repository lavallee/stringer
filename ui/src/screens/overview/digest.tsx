// The digest: what was settled, assigned and done since this person last looked, grouped by way
// and rule with counts, each group opening to its items. Every claim a standard settled has an
// undo, which asks why (the record keeps both). A source's grade is flip's record: it is
// regraded in the reader, not undone here.
import React, { useState } from "react";
import { ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, stamp } from "@/components/shell";
import { cn } from "@/lib/utils";
import { useWorkbench } from "@/workbench/context";
import { By, Grade, Prose, Ref, Way } from "@/workbench/evidence";
import type { Settled } from "@/logic/standing";
import { digestGroups, ruleWords, type DigestGroup } from "@/screens/overview/logic";
import type { BoardDigestRead, DigestRead, SettlementRow } from "@/screens/overview/reads";
import { ActStatus, ReasonForm, useAct, standardsReads } from "@/screens/overview/parts";

const WAY: Record<string, Settled> = { standard: "standard", default: "default", sample: "sample", person: "person" };

export function DigestBody({ rows, since, digest, board }: { rows: SettlementRow[]; since: string; digest: DigestRead | null; board: BoardDigestRead | null }) {
  const d = digestGroups(rows, since);
  const runs = board ? boardLines(board) : [];
  const nothing = !d.total && !d.refused.length && !runs.length;
  if (nothing) return <Empty>{since ? "Nothing was settled, ruled on or run since then." : "Nothing has been settled, ruled on or run in this notebook yet."} When the standards settle an item or the agent finishes a run, it is listed here with a way to undo it.</Empty>;
  return (
    <div className="space-y-3">
      {d.settled.length > 0 && (
        <ul className="divide-y rounded-md border">
          {d.settled.map((g) => (
            <SettledGroup key={g.key} group={g} />
          ))}
        </ul>
      )}
      {d.ruled.length > 0 && (
        <Lines title={`Ruled by a person · ${d.ruled.length}`}>
          {d.ruled.map((r) => (
            <li key={r.id} className="text-xs">
              <Ref id={r.item} /> {r.standing ?? "ruled"} by <By by={r.by} />, {stamp(r.at)}
              {r.reason && <span className="block text-muted-foreground">{r.reason}</span>}
            </li>
          ))}
        </Lines>
      )}
      {d.reopened.length > 0 && (
        <Lines title={`Reopened · ${d.reopened.length}`}>
          {d.reopened.map((r) => (
            <li key={r.id} className="text-xs">
              <Ref id={r.item} /> <span className="text-muted-foreground">{r.why}</span>
            </li>
          ))}
        </Lines>
      )}
      {d.audits.length > 0 && (
        <p className="text-xs">
          <span className="font-medium">Audited · {d.audits.length}</span>{" "}
          <span className="text-muted-foreground">
            {d.audits.filter((r) => r.result === "agree").length} agreed, {d.audits.filter((r) => r.result === "disagree").length} disagreed.
          </span>
        </p>
      )}
      {d.refused.length > 0 && (
        <Lines title={`flip refused · ${d.refused.length}`}>
          {d.refused.map((r) => (
            <li key={r.id} className="text-xs">
              <Ref id={r.item} /> <span className="text-muted-foreground">{r.error}</span>
            </li>
          ))}
        </Lines>
      )}
      {runs.length > 0 && (
        <Lines title="The agent's runs">
          {runs.map((line) => (
            <li key={line.key} className="text-xs">
              <span className="font-medium">{line.label}</span> <span className="text-muted-foreground">{line.detail}</span>
            </li>
          ))}
        </Lines>
      )}
      {digest && digest.glance.length > 0 && (
        <Lines title="Worth a glance">
          {digest.glance.map((g) => (
            <li key={g.item} className="text-xs">
              <Ref id={g.item} /> <span className="text-muted-foreground">{g.why}</span>
            </li>
          ))}
        </Lines>
      )}
    </div>
  );
}

function Lines({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <h3 className="text-xs font-medium">{title}</h3>
      <ul className="space-y-1">{children}</ul>
    </div>
  );
}

/** One way-and-rule group: a count that opens to its items. */
function SettledGroup({ group }: { group: DigestGroup }) {
  const [open, setOpen] = useState(false);
  const id = `digest-${group.key.replace(/[^a-z0-9]+/gi, "-")}`;
  const claims = group.rows.filter((r) => r.item_type === "claim").length;
  const undone = group.rows.filter((r) => !r.inForce).length;
  return (
    <li>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)} className="flex w-full items-start gap-2 px-2.5 py-2 text-left text-sm hover:bg-muted/50 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <ChevronRight className={cn("mt-0.5 size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="font-medium tabular-nums">{group.rows.length}</span> {ruleWords(group.rule)}
          <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            <Way settled={WAY[group.way] ?? "unknown"} />
            {group.rule && <code className="font-mono">{group.rule}</code>}
            {claims > 0 && claims < group.rows.length && <span>{claims} claims, {group.rows.length - claims} sources</span>}
            {undone > 0 && <span>{undone} since undone or reopened</span>}
          </span>
        </span>
      </button>
      {open && (
        <ul id={id} className="divide-y border-t bg-muted/20">
          {group.rows.map((r) => (
            <SettledItem key={r.id} row={r} />
          ))}
        </ul>
      )}
    </li>
  );
}

function SettledItem({ row }: { row: SettlementRow & { inForce: boolean } }) {
  const wb = useWorkbench()!;
  const act = useAct();
  const [undoing, setUndoing] = useState(false);
  const claim = row.item_type === "claim" ? wb.live.picture?.snapshot.claims.find((c) => c.id === row.item) : undefined;
  const source = row.item_type === "source" ? wb.live.picture?.snapshot.sources.find((s) => s.id === row.item) : undefined;
  return (
    <li className="space-y-1 px-2.5 py-2 text-xs">
      <div className="flex items-start gap-2">
        <Ref id={row.item} />
        <span className="min-w-0 flex-1">
          <span className="line-clamp-2 text-sm">{claim?.text ?? source?.title ?? "Not in the notebook any more."}</span>
          <span className="mt-0.5 block text-muted-foreground">
            {row.item_type === "source" ? (
              <span className="inline-flex items-center gap-1">
                Grade <Grade grade={row.grade} /> stands.
              </span>
            ) : (
              <>{row.standing ? `${row.standing[0].toUpperCase()}${row.standing.slice(1)}.` : ""}</>
            )}{" "}
            {row.reasons?.[0] && <Prose text={row.reasons[0]} inline />} <span className="whitespace-nowrap">{stamp(row.at)}</span>
          </span>
        </span>
        {row.item_type === "claim" && row.inForce && !undoing && (
          <Button size="xs" variant="outline" onClick={() => setUndoing(true)} aria-label={`Undo the settlement of ${row.item}`}>
            Undo
          </Button>
        )}
        {row.item_type === "source" && (
          <Button size="xs" variant="ghost" onClick={() => wb.open({ kind: "source", id: row.item })} aria-label={`Open ${row.item} to regrade it`}>
            Regrade
          </Button>
        )}
        {!row.inForce && <span className="text-muted-foreground">No longer in force</span>}
      </div>
      {undoing && (
        <ReasonForm
          label={`Why undo ${row.item}? flip's status goes back, and the record keeps both.`}
          confirm="Undo the settlement"
          placeholder="What is wrong with it"
          busy={Boolean(act.busy)}
          standings={[
            { value: "not established", label: "Not established" },
            { value: "probable", label: "Probable" },
            { value: "contested", label: "Contested" },
          ]}
          onCancel={() => setUndoing(false)}
          onSubmit={async (reason, standing) => {
            if (await act.run("undo", () => wb.live.run("settlement-undo", { id: row.id, reason, standing }, standardsReads(wb.live.base)), `Undid the settlement of ${row.item}.`)) setUndoing(false);
          }}
        />
      )}
      <ActStatus error={act.error} done={act.done} />
    </li>
  );
}

type BoardLine = { key: string; label: string; detail: string };

/** The board's digest as a few lines: what was assigned, run, reported and closed, and by whom. */
export function boardLines(b: BoardDigestRead): BoardLine[] {
  const out: BoardLine[] = [];
  const policy = (list: { by_policy?: boolean }[]) => list.filter((x) => x.by_policy).length;
  const ids = (list: { id: string }[]) => list.map((x) => x.id).join(", ");
  if (b.assigned.length) out.push({ key: "assigned", label: `${b.assigned.length} assigned`, detail: `${policy(b.assigned) ? `${policy(b.assigned)} by policy inside the commission; ` : ""}${ids(b.assigned)}` });
  if (b.started.length) out.push({ key: "started", label: `${b.started.length} started`, detail: ids(b.started) });
  if (b.reported.length) out.push({ key: "reported", label: `${b.reported.length} reported`, detail: b.reported.map((r) => `${r.id}${r.first_paragraph ? `: ${r.first_paragraph.slice(0, 140)}` : ""}`).join(" · ") });
  if (b.stopped.length) out.push({ key: "stopped", label: `${b.stopped.length} stopped`, detail: b.stopped.map((r) => `${r.id}${r.reason ? ` (${r.reason})` : ""}`).join(", ") });
  if (b.closed.length) out.push({ key: "closed", label: `${b.closed.length} closed`, detail: `${policy(b.closed) ? `${policy(b.closed)} by policy; ` : ""}${ids(b.closed)}` });
  if (b.exceptions.length) out.push({ key: "exceptions", label: `${b.exceptions.length} waiting on a person`, detail: ids(b.exceptions) });
  return out;
}

export function sinceWords(since: string): string {
  return since ? `since ${stamp(since)}` : "ever";
}

