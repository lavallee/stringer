// Small parts the Overview, Review and Sources screens share: a titled part of a page (a heading
// and a rule, not a card), the one-line form that asks for a reason only when one is needed, and
// a hook for a person's act that reports its result in words.
import React, { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { useResource } from "@/lib/transport";
import { cn } from "@/lib/utils";
import type { Desk } from "@/logic/types";

/** A part of a page: a heading on a rule, an optional count and a line saying what it is. */
export function Part({ title, count, description, action, children, className, id }: { title: string; count?: React.ReactNode; description?: React.ReactNode; action?: React.ReactNode; children?: React.ReactNode; className?: string; id?: string }) {
  const auto = useId();
  const heading = `${id ?? auto}-h`;
  return (
    <section aria-labelledby={heading} id={id} className={cn("min-w-0 space-y-2", className)} tabIndex={id ? -1 : undefined}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b pb-1.5">
        <h2 id={heading} className="flex items-baseline gap-2 text-sm font-semibold">
          {title}
          {count !== undefined && <span className="text-xs font-normal text-muted-foreground tabular-nums">{count}</span>}
        </h2>
        {action}
      </div>
      {description && <p className="max-w-prose text-xs text-muted-foreground">{description}</p>}
      {children}
    </section>
  );
}

/** A person's act: run it, say "Working…" while it runs, and keep the server's refusal in words. */
export function useAct() {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const run = async (key: string, act: () => Promise<unknown>, said?: string) => {
    setBusy(key);
    setError("");
    setDone("");
    try {
      await act();
      if (said) setDone(said);
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not work.");
      return false;
    } finally {
      setBusy("");
    }
  };
  return { busy, error, done, run, clear: () => (setError(""), setDone("")) };
}

/**
 * Asks for a reason, and optionally a standing, then confirms. Used where a person goes against
 * what a rule derived, undoes a settlement, or disagrees with one.
 */
export function ReasonForm({
  label,
  confirm,
  placeholder,
  busy,
  onCancel,
  onSubmit,
  standings,
}: {
  label: string;
  confirm: string;
  placeholder?: string;
  busy?: boolean;
  onCancel: () => void;
  onSubmit: (reason: string, standing?: string) => void;
  standings?: { value: string; label: string }[];
}) {
  const id = useId();
  const [reason, setReason] = useState("");
  const [standing, setStanding] = useState(standings?.[0]?.value ?? "");
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (reason.trim() && !busy) onSubmit(reason.trim(), standings ? standing : undefined);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onCancel();
        }
      }}
    >
      <label htmlFor={`${id}-r`} className="grid min-w-0 flex-1 basis-60 gap-1 text-xs text-muted-foreground">
        {label}
        <Input id={`${id}-r`} className="h-8" autoFocus value={reason} placeholder={placeholder} onChange={(event) => setReason(event.target.value)} />
      </label>
      {standings && (
        <label className="grid gap-1 text-xs text-muted-foreground">
          Leave it as
          <NativeSelect size="sm" value={standing} onChange={(event) => setStanding(event.target.value)}>
            {standings.map((s) => (
              <NativeSelectOption key={s.value} value={s.value}>
                {s.label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
      )}
      <Button type="submit" size="sm" disabled={!reason.trim() || busy}>
        {busy ? "Working…" : confirm}
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={onCancel} disabled={busy}>
        Cancel
      </Button>
    </form>
  );
}

/** Who is signed in, and whether they may act as an editor. Null roles while the desk has not answered. */
export function usePerson(): { id: string; editor: boolean | null; reporter: boolean | null } {
  const { data } = useResource<Desk>("/api/desk", false);
  const roles = data ? (data.person?.roles ?? data.roles ?? []) : null;
  return {
    id: data?.person?.id ?? data?.actor ?? "you",
    editor: roles ? roles.includes("editor") || Boolean(data?.person?.owner) : null,
    reporter: roles ? roles.includes("reporter") || roles.includes("editor") || Boolean(data?.person?.owner) : null,
  };
}

/** A quiet line saying what just happened, or the server's refusal. */
export function ActStatus({ error, done }: { error?: string; done?: string }) {
  if (!error && !done) return null;
  return (
    <p role="status" className={cn("text-xs", error ? "text-destructive" : "text-muted-foreground")}>
      {error || done}
    </p>
  );
}

/** After a person's act on the standards: refetch the standards' reads now (they are not named in the stream's events). */
export function standardsReads(base: string): { invalidate: string[] } {
  return { invalidate: ["overview", "queue", "digest", "sample", "settlements", "standards", "board/digest", "page?path=story"].map((name) => `${base}/${name}`) };
}
