// The list of questions: a rail at desktop width, a picker on a phone. Open questions first,
// each with one line on where it stands. Asking a new question is one field.
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Question } from "@/logic/types";
import { useWorkbench } from "@/workbench/context";
import type { Address } from "@/screens/questions/address";
import { statusWord, type QuestionStanding } from "@/screens/questions/logic";

const GROUPS: [string, string][] = [
  ["open", "Open"],
  ["dormant", "Parked"],
  ["answered", "Answered"],
  ["closed", "Closed"],
];

export function QuestionList({ questions, current, standings, address }: { questions: Question[]; current?: string; standings: Map<string, QuestionStanding>; address: Address }) {
  const known = new Set(GROUPS.map(([s]) => s));
  const groups = [...GROUPS, ["other", "Other"] as [string, string]]
    .map(([status, label]) => ({ label, items: questions.filter((q) => (status === "other" ? !known.has(q.status) : q.status === status)) }))
    .filter((g) => g.items.length);
  return (
    <div className="space-y-4">
      {groups.map((group) => (
        <section key={group.label} aria-label={`${group.label} questions`}>
          <h2 className="mb-1 text-xs font-medium text-muted-foreground">
            {group.label} <span className="tabular-nums">{group.items.length}</span>
          </h2>
          <ul className="space-y-0.5">
            {group.items.map((q) => {
              const here = q.id === current;
              return (
                <li key={q.id}>
                  <a
                    href={address.question(q.id)}
                    aria-current={here ? "page" : undefined}
                    className={cn("block rounded-md px-2 py-1.5 text-sm hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", here && "bg-muted")}
                  >
                    <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{q.id}</span>
                    <span className={cn("line-clamp-3", here && "font-medium")}>{q.text}</span>
                    <span className="mt-0.5 block text-xs text-muted-foreground">{standings.get(q.id)?.line}</span>
                  </a>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      <AskQuestion />
    </div>
  );
}

export function QuestionPicker({ questions, current, standings, address }: { questions: Question[]; current?: string; standings: Map<string, QuestionStanding>; address: Address }) {
  const [asking, setAsking] = useState(false);
  return (
    <div className="space-y-2">
      <div className="flex items-end gap-2">
        <label className="grid min-w-0 flex-1 gap-1 text-xs text-muted-foreground [&_select]:text-foreground">
          Question
          <NativeSelect className="w-full" value={current ?? ""} onChange={(event) => (location.hash = address.question(event.target.value))}>
            {questions.map((q) => (
              <NativeSelectOption key={q.id} value={q.id}>
                {q.id} · {statusWord(q.status)} · {q.text.length > 70 ? q.text.slice(0, 68) + "…" : q.text}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <Button size="sm" variant="outline" aria-expanded={asking} onClick={() => setAsking(!asking)}>
          Ask a new one
        </Button>
      </div>
      {asking && <AskQuestion />}
    </div>
  );
}

/** One field: the question as the reporter would put it. flip numbers it. */
export function AskQuestion() {
  const wb = useWorkbench()!;
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  return (
    <form
      className="space-y-1.5"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!text.trim() || busy) return;
        setBusy(true);
        setError("");
        try {
          const out = await wb.live.act("question.add", { text: text.trim() });
          const id = /\bQ\d+\b/.exec(String(out.output ?? ""))?.[0];
          setText("");
          setDone(id ? `Asked as ${id}.` : "Asked.");
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : "The question could not be added.");
        } finally {
          setBusy(false);
        }
      }}
    >
      <label className="grid gap-1 text-xs text-muted-foreground [&_input]:text-foreground">
        Ask a new question
        <span className="flex gap-1.5">
          <Input className="h-8" value={text} onChange={(event) => { setText(event.target.value); setDone(""); }} placeholder="What do you want to find out?" />
          <Button type="submit" size="sm" disabled={busy || !text.trim()}>
            {busy ? "Asking…" : "Ask"}
          </Button>
        </span>
      </label>
      <p role="status" className="text-xs text-muted-foreground">{done}</p>
      <ErrorBanner message={error} />
    </form>
  );
}
