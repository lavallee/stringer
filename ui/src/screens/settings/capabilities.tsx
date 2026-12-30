// What this desk can do: one row per capability the server checks for, its state, what is lost
// when it is missing, and the fix as text to copy. The UI never runs the fix.
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CopyLine, ErrorBanner, Loading, Section, Small, stamp } from "@/components/shell";
import { command, useResource } from "@/lib/transport";
import { cn } from "@/lib/utils";
import { useAct } from "@/screens/forms/parts";
import { describeState, sortStates, type RoleState, type RolesRead } from "./logic";

function StateMark({ kind, word }: { kind: "ready" | "problem" | "absent"; word: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs whitespace-nowrap", kind === "problem" && "font-medium text-destructive", kind === "absent" && "text-muted-foreground")}>
      {kind === "ready" ? (
        <span aria-hidden="true" className="size-2 rounded-full bg-foreground" />
      ) : kind === "problem" ? (
        <span aria-hidden="true" className="size-[7px] rotate-45 bg-destructive" />
      ) : (
        <span aria-hidden="true" className="size-2 rounded-full border border-dashed border-muted-foreground" />
      )}
      {word}
    </span>
  );
}

export function Capabilities() {
  const roles = useResource<RolesRead & { llm?: { provider: string; preferExternal: boolean; workloadHeader: string } }>("/api/roles");
  const { busy, error, run } = useAct();
  const states = roles.data?.states;
  const llm = roles.data?.llm;
  const checking = Boolean(busy) || roles.data?.checking;
  return (
    <Section
      title="What this desk can do"
      description={
        roles.data?.checkedAt
          ? `Checked ${stamp(roles.data.checkedAt)}. The check runs when the server starts and when you ask; nothing is checked on every request.`
          : "The check has not finished yet."
      }
      action={
        <Button size="xs" variant="outline" disabled={Boolean(checking)} onClick={() => run("check", () => command("roles-check", {}))}>
          <RefreshCw className={cn(checking && "animate-spin")} aria-hidden="true" /> {checking ? "Checking…" : "Check again"}
        </Button>
      }
    >
      <div className="space-y-3">
        <ErrorBanner message={error || roles.error} onRetry={roles.refetch} />
        {llm && (
          <div className="rounded-md border px-3 py-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">One-shot AI routing:</span>{" "}
            <span className="font-mono">{llm.provider}</span>
            {llm.preferExternal ? " (primary)" : llm.provider === "codex-only" ? " (Codex CLI only; set somm, STRINGER_LLM_COMMAND, or an API key for fallback)" : " (fallback when Codex is unavailable)"}
            {llm.workloadHeader ? <> · workload header <span className="font-mono">{llm.workloadHeader}</span></> : null}
          </div>
        )}
        {!states ? (
          roles.loading || roles.data ? (
            <Loading what="what this desk can do" />
          ) : null
        ) : (
          <ul className="divide-y rounded-md border" aria-label="Capabilities">
            {sortStates(states).map((s) => (
              <Row key={s.id} s={s} />
            ))}
          </ul>
        )}
      </div>
    </Section>
  );
}

function Row({ s }: { s: RoleState }) {
  const d = describeState(s);
  return (
    <li className="grid gap-x-4 gap-y-1 px-3 py-2 sm:grid-cols-[13rem_9rem_1fr]">
      <div>
        <p className="text-sm font-medium">{s.title ?? s.id}</p>
        {s.required && <p className="text-[11px] text-muted-foreground">Needed for anything to work</p>}
      </div>
      <div>
        <StateMark kind={d.kind} word={d.word} />
      </div>
      <div className="min-w-0 space-y-1.5 text-sm">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-0.5">
          {s.purpose && <p className="max-w-prose text-muted-foreground">{s.purpose}</p>}
          {d.kind === "ready" && s.detail && (
            <details className="text-xs text-muted-foreground">
              <summary className="cursor-pointer">What was found</summary>
              <p className="mt-1">{s.detail}</p>
            </details>
          )}
        </div>
        {d.kind !== "ready" && (
          <>
            {s.detail && <p className="max-w-prose">{s.detail}</p>}
            {s.without && (
              <p className="max-w-prose">
                <span className="font-medium">What is lost: </span>
                {s.without}
              </p>
            )}
            {s.fix ? (
              <div className="space-y-1">
                <Small>To fix it, run this yourself:</Small>
                <CopyLine value={s.fix} label={`Copy the fix for ${s.title ?? s.id}`} />
              </div>
            ) : (
              <Small>No fix is suggested. Check the server's own log.</Small>
            )}
          </>
        )}
      </div>
    </li>
  );
}
