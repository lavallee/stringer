// Small form parts the signals, commission, audience and settings screens share.
import { useCallback, useId, useRef, useState } from "react";
import { Bot } from "lucide-react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const area =
  "field-sizing-content min-h-14 w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-1.5 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive disabled:opacity-50";

/** A labelled field: the label, a hint under it, the control, and an error beside it. */
export function Field({
  label,
  hint,
  error,
  children,
  className,
}: {
  label: React.ReactNode;
  hint?: React.ReactNode;
  error?: React.ReactNode;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => React.ReactNode;
  className?: string;
}) {
  const id = useId();
  const described = [hint ? `${id}-hint` : "", error ? `${id}-error` : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div className={cn("grid content-start gap-1", className)}>
      <label htmlFor={id} className="text-xs font-medium">
        {label}
      </label>
      {children({ id, "aria-describedby": described, ...(error ? { "aria-invalid": true } : {}) })}
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

export function TextArea({ className, serif, ...props }: React.ComponentProps<"textarea"> & { serif?: boolean }) {
  return <textarea className={cn(area, serif && "font-serif text-[15px]", className)} {...props} />;
}

export { Input };

/** Run an async act with a busy flag and the message of whatever stopped it. */
export function useAct() {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const running = useRef(false);
  const run = useCallback(async <T,>(what: string, fn: () => Promise<T>): Promise<T | undefined> => {
    if (running.current) return undefined;
    running.current = true;
    setBusy(what);
    setError("");
    try {
      return await fn();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not work.");
      return undefined;
    } finally {
      running.current = false;
      setBusy("");
    }
  }, []);
  return { busy, error, run, setError };
}

/** What the agent drafted is a proposal: say so, and that nothing is saved yet. */
export function DraftNote({ by, why, saved }: { by: string; why?: string; saved?: boolean }) {
  if (by === "none")
    return (
      <p role="status" className="flex items-start gap-1.5 rounded-md border border-dashed px-2.5 py-1.5 text-xs text-muted-foreground">
        <Bot className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
        <span>{why || "The agent could not draft this. Write it yourself; nothing was saved."}</span>
      </p>
    );
  return (
    <p role="status" className="flex items-start gap-1.5 rounded-md border border-dashed px-2.5 py-1.5 text-xs text-muted-foreground">
      <Bot className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      <span>The agent drafted these. {saved ? "" : "Nothing is saved until you save. "}Read each one and change what is wrong.</span>
    </p>
  );
}

/** A mark with a shape and a word: three bars filled by how strong, so it never rests on colour. */
export function MarkGlyph({ mark }: { mark: "strong" | "some" | "weak" | "unknown" }) {
  const filled = mark === "strong" ? 3 : mark === "some" ? 2 : mark === "weak" ? 1 : 0;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs whitespace-nowrap">
      {mark === "unknown" ? (
        <span aria-hidden="true" className="inline-grid size-3.5 place-items-center rounded-sm border border-dashed border-muted-foreground font-mono text-[9px] leading-none text-muted-foreground">
          ?
        </span>
      ) : (
        <span aria-hidden="true" className="inline-flex items-end gap-px">
          {[1, 2, 3].map((n) => (
            <span key={n} className={cn("w-[3px] rounded-[1px]", n === 1 ? "h-1.5" : n === 2 ? "h-2" : "h-2.5", n <= filled ? "bg-foreground" : "bg-border")} />
          ))}
        </span>
      )}
      <span className={mark === "unknown" ? "text-muted-foreground" : undefined}>{mark}</span>
    </span>
  );
}
