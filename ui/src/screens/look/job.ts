// Following a background job. A slow command (an exploration, a set of chart options, bringing a
// dataset in, a package preview) answers at once with a job record; the work's progress and its
// result arrive on the notebook's stream as `{type: "job", …}` events (`live.jobs`), and the same
// record can be read at `GET /api/jobs/{id}`. This hook holds one job at a time: it takes the
// newest record from the stream, and while the job runs it also reads the record every few
// seconds, so a stream that is down or reconnecting does not leave the screen waiting forever.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { readJSON } from "@/lib/transport";
import type { Live } from "@/logic/notebook";

export type JobState = "running" | "done" | "failed";

export type JobRecord = {
  id: string;
  name?: string;
  state: JobState;
  slug?: string | null;
  by?: string | null;
  started?: string;
  ended?: string;
  progress?: unknown;
  result?: unknown;
  error?: string;
};

/** Is this a job record (what a slow command answers with)? */
export function isJob(value: unknown): value is JobRecord {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  return typeof v.id === "string" && v.id.startsWith("job-") && (v.state === "running" || v.state === "done" || v.state === "failed");
}

/** The newer of two records of one job: a finished record always wins over a running one. */
export function newer(a: JobRecord | null, b: JobRecord | null): JobRecord | null {
  if (!a) return b;
  if (!b || b.id !== a.id) return a;
  if (a.state !== "running") return a;
  if (b.state !== "running") return b;
  return b.progress !== undefined ? b : a;
}

const POLL = 2500;

export type Follow<T> = {
  job: JobRecord | null;
  running: boolean;
  result: T | null;
  error: string;
  /** Follow this record (the command's answer). */
  follow: (record: JobRecord) => void;
  /** Forget the job (its result stays on the server for an hour). */
  clear: () => void;
};

/**
 * Follow one job. `resume` names a job kind (`figures-explore`, `package-preview`, …): on mount,
 * a job of that kind this notebook is already running is picked up, so leaving a screen and
 * coming back does not lose it.
 */
export function useJob<T = unknown>(live: Live, resume?: string): Follow<T> {
  const [held, setHeld] = useState<JobRecord | null>(() => (resume ? (live.jobs.find((j) => j.name === resume && j.state === "running") as JobRecord | undefined) ?? null : null));
  const id = held?.id ?? null;
  const streamed = useMemo(() => (id ? ((live.jobs.find((j) => j.id === id) as JobRecord | undefined) ?? null) : null), [live.jobs, id]);
  const job = newer(held, streamed);
  const running = job?.state === "running";
  const latest = useRef(job);
  latest.current = job;

  useEffect(() => {
    if (!id || !running) return;
    let stop = false;
    const timer = window.setInterval(async () => {
      try {
        const record = await readJSON<JobRecord>(`/api/jobs/${encodeURIComponent(id)}`);
        if (!stop && record && record.id === id) setHeld((current) => newer(current, record) ?? current);
      } catch {
        /* the stream may still bring it; a job that ended over an hour ago is gone */
      }
    }, POLL);
    return () => {
      stop = true;
      window.clearInterval(timer);
    };
  }, [id, running]);

  const follow = useCallback((record: JobRecord) => setHeld(record), []);
  const clear = useCallback(() => setHeld(null), []);
  return {
    job,
    running,
    result: job?.state === "done" ? ((job.result ?? null) as T | null) : null,
    error: job?.state === "failed" ? job.error || "The job stopped without saying why." : "",
    follow,
    clear,
  };
}

/** The step a job last reported (`progress: {step}`), or "". */
export function stepOf(job: JobRecord | null): string {
  const p = job?.progress as { step?: unknown } | undefined;
  return typeof p?.step === "string" ? p.step : "";
}
