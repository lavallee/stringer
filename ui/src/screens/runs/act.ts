// One person's act on a screen: busy while it runs, its refusal kept to show beside the button.
import { useCallback, useState } from "react";

export function useAct() {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const run = useCallback(async <T,>(what: string, fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(what);
    setError("");
    try {
      return await fn();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That did not work.");
      return undefined;
    } finally {
      setBusy("");
    }
  }, []);
  return { busy, error, run, clear: () => setError("") };
}
