// One run's own conversation, as it arrives on the notebook's stream: the plan, the report, and
// the steps as a log in plain words (each opens to its command and output). The steps are the
// agent dock's own (`Step`, `PlanView` from the dock).
import { Small, stamp } from "@/components/shell";
import type { RunView } from "@/logic/events";
import type { ChatMessage, ChatPart } from "@/logic/codex-messages";
import { plain } from "@/logic/plain";
import { PlanView, Step, digest } from "@/workbench/agent";

type TextPart = Extract<ChatPart, { type: "text" }>;

/** The last thing the agent wrote in a finished turn: its report. */
export function reportOf(messages: ChatMessage[]): string {
  const work = [...messages].reverse().find((m) => m.role === "assistant");
  const texts = (work?.parts ?? []).filter((p): p is TextPart => p.type === "text" && Boolean(p.text.trim()));
  return texts.at(-1)?.text ?? "";
}

/** What the run is doing now, in a line. */
export function doingNow(run: RunView | undefined): string {
  if (!run) return "";
  const work = [...run.messages].reverse().find((m) => m.role === "assistant");
  const parts = work?.parts ?? [];
  const now = [...parts].reverse().find((p) => (p.type === "reasoning" && p.text) || p.type === "tool-runCommand" || p.type === "tool-call");
  if (!now) return run.busy ? "Getting oriented" : "";
  if (now.type === "reasoning") return (now.text.split("\n").at(-1) ?? "").replace(/\*\*/g, "");
  if (now.type === "tool-runCommand") return plain(now.input.command).text;
  if (now.type === "tool-call") return now.input.title;
  return "";
}

/** The run's transcript: who asked what, then the agent's steps as a log, oldest first. */
export function Transcript({ run }: { run: RunView | undefined }) {
  if (!run || !run.messages.length)
    return <Small>Nothing from this run has reached this page. A run's steps stream here while it works; after a restart only what it recorded in the notebook remains.</Small>;
  return (
    <ol className="space-y-3 text-xs" aria-label="The run's conversation">
      {run.messages.map((m) => (
        <li key={m.id}>
          {m.role === "user" ? (
            <p className="text-muted-foreground">
              <span className="font-medium text-foreground">{m.steer ? "Steered" : "Asked"}</span>
              {m.at && <> · {stamp(m.at)}</>}
              <span className="mt-0.5 block text-sm whitespace-pre-wrap text-foreground [overflow-wrap:anywhere]">{m.parts.map((p) => (p.type === "text" ? p.text : "")).join("")}</span>
            </p>
          ) : (
            <Steps message={m} />
          )}
        </li>
      ))}
    </ol>
  );
}

function Steps({ message }: { message: ChatMessage }) {
  const plan = [...message.parts].reverse().find((p): p is Extract<ChatPart, { type: "data-plan" }> => p.type === "data-plan");
  const bits = digest(message.parts);
  return (
    <div className="space-y-2">
      {plan && <PlanView steps={plan.data.steps} />}
      {bits.length > 0 && <p className="text-muted-foreground">{bits.join(", ")}</p>}
      <ol className="max-h-[60svh] overflow-y-auto rounded-md border bg-muted/30 px-2.5 py-1.5" aria-label="Steps">
        {message.parts.map((part, i) =>
          part.type === "data-plan" ? null : (
            <li key={i}>
              <Step part={part} />
            </li>
          ),
        )}
      </ol>
    </div>
  );
}
