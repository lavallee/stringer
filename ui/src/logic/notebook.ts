// One notebook, live. Its shared picture, this person's part (`mine`) and the standards'
// assessments are ETag reads that poll every 15 seconds; the notebook's one event stream
// refetches exactly the reads a `rev` event names, at once (conditionally: an unchanged read
// answers 304 and nothing re-renders). The same stream carries the agent: the desk
// conversation and each assignment run, reduced by `NotebookEvents` into a small store that
// only the agent's parts subscribe to, so streaming text does not re-render the screens.
//
// Commands go through `act` (one flip action), `run` (a notebook command) and the agent's
// verbs. None of them refetches anything itself: the server's change arrives as a `rev` on the
// stream, or by the poll when the stream is down.
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { command, useStream, type CommandOptions, type Json, type StreamState } from "@/lib/transport";
import { refresh, useLive } from "@/logic/live";
import { NotebookEvents, type ConversationView, type Job, type RunView } from "@/logic/events";
import { indexAssessments } from "@/logic/standing";
import type { Assessment, Mine, Picture } from "@/logic/types";

export type Mode = "quick" | "thorough";

export type AgentView = ConversationView & { runs: RunView[]; queued: string[] };

export type AgentCommands = {
  send: (text: string, mode: Mode, label?: string) => Promise<Json>;
  queue: (text: string, mode: Mode, label?: string) => Promise<Json>;
  unqueue: (index: number) => Promise<Json>;
  interrupt: () => Promise<Json>;
  startOver: () => Promise<Json>;
  approve: (key: string, decision: "accept" | "decline") => Promise<Json>;
};

export type Agent = AgentView & AgentCommands;

/** The agent's state as a store: the dock subscribes; nothing else re-renders as text streams in. */
export type AgentStore = { get: () => AgentView; subscribe: (listener: () => void) => () => void };

export type Live = {
  slug: string;
  base: string;
  picture: Picture | null;
  error: string;
  missing: boolean;
  /** True only while there is nothing to show yet; a refresh behind shown data is not loading. */
  loading: boolean;
  refetch: () => void;
  mine: Mine | null;
  /** The standards' assessments by item id; null while unavailable. */
  assessments: Map<string, Assessment> | null;
  /** True when the assessments read answered 404: the standards are not available on this server. */
  standardsMissing: boolean;
  stream: StreamState;
  notice: string;
  clearNotice: () => void;
  jobs: Job[];
  agentStore: AgentStore;
  agentCommands: AgentCommands;
  act: (action: string, params: Record<string, unknown>) => Promise<Json>;
  /** A notebook command (`POST /api/commands/<name>` with the slug added); refetches nothing by default. */
  run: (name: string, body?: Json, options?: CommandOptions) => Promise<Json>;
};

const EMPTY: AgentView = { messages: [], busy: false, runs: [], queued: [] };

function agentStore(): AgentStore & { set: (view: AgentView) => void } {
  let view = EMPTY;
  const listeners = new Set<() => void>();
  return {
    get: () => view,
    set: (next) => {
      view = next;
      for (const listener of listeners) listener();
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

/** One notebook live, or null when `slug` is null (outside a notebook nothing is read). */
export function useNotebook(slug: string | null): Live | null {
  const base = slug ? `/api/nb/${encodeURIComponent(slug)}` : "";
  const picture = useLive<Picture>(slug && `${base}/picture`);
  const mine = useLive<Mine>(slug && `${base}/mine`);
  const assessed = useLive<unknown>(slug && `${base}/assessments`);

  const events = useRef(new NotebookEvents());
  const store = useMemo(() => agentStore(), [slug]); // eslint-disable-line react-hooks/exhaustive-deps
  const [jobs, setJobs] = useState<Job[]>([]);
  const [notice, setNotice] = useState("");
  const frame = useRef(0);

  useEffect(() => {
    events.current = new NotebookEvents();
    setJobs([]);
    setNotice("");
    return () => {
      cancelAnimationFrame(frame.current);
      frame.current = 0;
    };
  }, [slug]);

  const onEvent = useCallback(
    (message: { id: string; data: string }) => {
      const e = events.current;
      const applied = e.apply(message.id, message.data);
      if (applied.rev) refresh(applied.rev.map((name) => `${base}/${name}`));
      if (applied.notice) setNotice(e.notice);
      if (applied.jobs) setJobs([...e.jobs.values()]);
      // Streaming text arrives many times a second; one update per frame is enough.
      if ((applied.agent || applied.queue) && !frame.current)
        frame.current = requestAnimationFrame(() => {
          frame.current = 0;
          store.set({ ...e.conversation(), runs: e.runList(), queued: e.queued });
        });
    },
    [base, store],
  );

  const { state } = useStream(slug && `${base}/events`, { onEvent });

  const assessments = useMemo(() => indexAssessments(assessed.data), [assessed.data]);

  const agentCommands = useMemo<AgentCommands>(() => {
    const quiet = { invalidate: false as const };
    const say = (name: string) => (text: string, mode: Mode, label?: string) => command(name, { slug, text, mode, ...(label ? { label } : {}) }, quiet);
    return {
      send: say("agent-send"),
      queue: say("agent-queue"),
      unqueue: (index) => command("agent-unqueue", { slug, index }, quiet),
      interrupt: () => command("agent-interrupt", { slug }, quiet),
      startOver: () => command("agent-new", { slug }, quiet),
      approve: (key, decision) => command("agent-approve", { slug, key, decision }, quiet),
    };
  }, [slug]);

  const loading = picture.loading && !picture.data;
  return useMemo<Live | null>(
    () =>
      slug
        ? {
            slug,
            base,
            picture: picture.data,
            error: picture.error,
            missing: picture.missing,
            loading,
            refetch: picture.refetch,
            mine: mine.data,
            assessments,
            standardsMissing: assessed.missing,
            stream: state,
            notice,
            clearNotice: () => setNotice(""),
            jobs,
            agentStore: store,
            agentCommands,
            act: (action, params) => command("act", { slug, action, params }, { invalidate: false }),
            run: (name, body = {}, options = { invalidate: false }) => command(name, { slug, ...body }, options),
          }
        : null,
    [slug, base, picture.data, picture.error, picture.missing, loading, picture.refetch, mine.data, assessments, assessed.missing, state, notice, jobs, store, agentCommands],
  );
}

/** The agent's live state and verbs, for the parts that show it. */
export function useAgent(live: Live): Agent {
  const view = useSyncExternalStore(live.agentStore.subscribe, live.agentStore.get, live.agentStore.get);
  return useMemo(() => ({ ...view, ...live.agentCommands }), [view, live.agentCommands]);
}
