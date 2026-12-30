// Signals whose triage the agent is drafting in the background, remembered for this tab so the
// screen can say so and read the desk again soon. A draft never blocks anything: it arrives on
// the signals read when it is ready, and with no agent it never does.
import { useEffect, useState } from "react";

const WAIT_MS = 3 * 60 * 1000;
const started = new Map<string, number>();
const listeners = new Set<() => void>();

export function markDrafting(id: string): void {
  started.set(id, Date.now());
  for (const l of listeners) l();
}

/** The ids still being drafted: not yet drafted and not given up on. */
export function useDrafting(drafted: (id: string) => boolean): Set<string> {
  const [, tick] = useState(0);
  useEffect(() => {
    const again = () => tick((n) => n + 1);
    listeners.add(again);
    const timer = window.setInterval(again, 4000);
    return () => {
      listeners.delete(again);
      window.clearInterval(timer);
    };
  }, []);
  const out = new Set<string>();
  for (const [id, at] of started) {
    if (drafted(id) || Date.now() - at > WAIT_MS) started.delete(id);
    else out.add(id);
  }
  return out;
}
