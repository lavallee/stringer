// The head every view of a question shares: its id and state, the question in the reading
// face, one line on where it stands, and the small control that switches the view.
import React from "react";
import { day } from "@/components/shell";
import type { Question } from "@/logic/types";
import { By, Prose } from "@/workbench/evidence";
import { statusWord, type QuestionStanding } from "@/screens/questions/logic";

export function QuestionHead({ question, standing, switcher }: { question: Question; standing: QuestionStanding; switcher: React.ReactNode }) {
  const why = question.status === "dormant" ? "Parked" : question.status === "closed" ? "Closed" : question.status_note ? "Reopened" : "";
  return (
    <header className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <p className="flex flex-wrap items-baseline gap-x-2 text-xs text-muted-foreground">
          <span className="font-mono">{question.id}</span>
          <span className="font-medium text-foreground">{statusWord(question.status)}</span>
          {question.at && (
            <span className="inline-flex flex-wrap gap-x-1">
              asked {day(question.at)} by <By by={question.by} />
            </span>
          )}
          {question.answered_at && <span>· answered {day(question.answered_at)}</span>}
          {question.review_by && <span>· look again on {day(question.review_by)}</span>}
        </p>
        {switcher}
      </div>
      <h2 id="question-title" tabIndex={-1} className="max-w-[46rem] font-serif text-xl leading-snug [overflow-wrap:anywhere] focus:outline-none md:text-2xl">
        {question.text}
      </h2>
      <p className="text-xs text-muted-foreground">
        {standing.line}
        {standing.provisional && standing.claims > 0 && " (read from flip's status; the standards are not available)"}.
      </p>
      {why && (question.status_note || question.closed_reason) && (
        <div className="max-w-prose rounded-md bg-muted/50 px-3 py-2 text-sm">
          <span className="font-medium">{why}{question.closed_reason ? ` as ${question.closed_reason.replace(/-/g, " ")}` : ""}. </span>
          {question.status_note && <Prose text={question.status_note} inline />}
        </div>
      )}
    </header>
  );
}
