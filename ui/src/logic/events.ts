// One notebook's event stream, reduced. The server sends JSON told apart by `type`:
//
//   rev      {rev, changed: [names]}   these reads changed (picture, trail, mine, standing,
//                                      story/<feature>, …); the caller refetches exactly those
//   history  {events, run?}            a conversation's kept events; replaces what is held
//   queue    {items}                   messages held until the current turn ends
//   run      {run, state, error?}      where an assignment run stands
//   job      {id, state, …}            a background job's latest record
//   notice   {message}                 the notebook could not be read
//   anything else is the agent's (user, turn, item, delta, …), for the desk conversation or,
//   when it carries `run`, for that run's own transcript.
//
// Kept agent events carry the notebook's one sequence number as the event id. An event whose
// id is not past the last one seen is a duplicate (a replay after a reconnect) and is dropped.
// Streaming deltas carry no id and always apply.
import { CodexTranscript, type ChatMessage, type ServerEvent } from "@/logic/codex-messages";

export type RunState = { transcript: CodexTranscript; state: string; error?: string; order: number };
export type Job = { id: string; state?: string; [key: string]: unknown };

export type ConversationView = { messages: ChatMessage[]; busy: boolean };
export type RunView = ConversationView & { id: string; state: string; error?: string };

export type Applied = { rev?: string[]; agent?: boolean; queue?: boolean; jobs?: boolean; notice?: boolean };

export class NotebookEvents {
  desk = new CodexTranscript();
  runs = new Map<string, RunState>();
  queued: string[] = [];
  jobs = new Map<string, Job>();
  notice = "";
  /** The last sequence id applied; -1 before anything. */
  last = -1;

  private run(id: string): RunState {
    let r = this.runs.get(id);
    if (!r) this.runs.set(id, (r = { transcript: new CodexTranscript(), state: "running", order: this.runs.size }));
    return r;
  }

  /** Apply one stream message (`id` is its event id, empty when it has none). */
  apply(id: string, data: string): Applied {
    let event: ServerEvent;
    try {
      event = JSON.parse(data);
    } catch {
      return {};
    }
    if (!event || typeof event !== "object" || typeof event.type !== "string") return {};
    const seq = /^\d+$/.test(id) ? Number(id) : null;

    switch (event.type) {
      case "rev":
        return { rev: Array.isArray(event.changed) ? event.changed.filter((x: unknown): x is string => typeof x === "string") : [] };
      case "queue":
        this.queued = Array.isArray(event.items) ? event.items.map(String) : [];
        return { queue: true };
      case "job":
        if (typeof event.id === "string") this.jobs.set(event.id, event as unknown as Job);
        return { jobs: true };
      case "notice":
        this.notice = String(event.message ?? "");
        return { notice: true };
      case "history":
        // A history replaces what is held; the position it was cut at is the new baseline.
        if (typeof event.run === "string") this.run(event.run).transcript.apply(event);
        else {
          this.desk.apply(event);
          if (seq !== null) this.last = seq;
        }
        return { agent: true };
    }

    if (seq !== null) {
      if (seq <= this.last) return {};
      this.last = seq;
    }
    if (typeof event.run === "string") {
      const r = this.run(event.run);
      if (event.type === "run") Object.assign(r, { state: String(event.state ?? r.state), error: event.error ? String(event.error) : undefined });
      else r.transcript.apply(event);
      return { agent: true };
    }
    this.desk.apply(event);
    return { agent: true };
  }

  conversation(): ConversationView {
    return this.desk.snapshot();
  }

  runList(): RunView[] {
    return [...this.runs.entries()]
      .sort((a, b) => a[1].order - b[1].order)
      .map(([id, r]) => ({ id, state: r.state, error: r.error, ...r.transcript.snapshot() }));
  }
}
