// Questions: the inquiry's reading surface. The list of questions (open first, each with one
// line on where it stands) beside one question, in three views of the same thing:
//
//   Reading    the question as asked and as it was asked before, its answer as reading prose
//              with its versions and what has changed since, and the evidence notes in order
//   Workbench  the same question as working material: notes and the manuscript on one side,
//              the claims, sources and reporting that bear on it on the other, and the few
//              acts that are a person's (add a note, record an exchange, revise or answer,
//              park, close, reopen, send the agent)
//   Linked     the reader questions it serves, the beats and claims that depend on its
//              answer, and the other questions in the notebook
//
// Address: `#nb/<slug>/questions[/<Q id>]?view=&note=&cites=&scope=&nq=&compare=&mode=&act=&quote=`.
// `note` scrolls to and focuses one note; `cites` filters the notes to one source; `quote`
// (from the reader's "use in a note") opens the note form with that passage quoted.
//
// Reads: the notebook's picture (snapshot questions, claims, sources, answers, draft; story
// audiences and outline), the standards' assessments, `/draft-version` and `/page`.
// Commands: `act` with question.add, question.evidence, question.exchange, question.report,
// question.assign (only to open a record for an exchange with someone new), question.revise,
// question.answer, question.park, question.close, question.reopen; and the agent's send.
import { useMemo } from "react";
import { Empty } from "@/components/shell";
import { ViewSwitch, useView, type ViewChoice } from "@/components/views";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { useWorkbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { AskQuestion, QuestionList, QuestionPicker } from "@/screens/questions/list";
import { QuestionHead } from "@/screens/questions/head";
import { ReadingView } from "@/screens/questions/reading";
import { WorkbenchView } from "@/screens/questions/workbench";
import { LinkedView } from "@/screens/questions/linked";
import { orderQuestions, questionStanding } from "@/screens/questions/logic";
import type { Address } from "@/screens/questions/address";

export { questionReaderActions } from "@/screens/questions/reader-actions";

const VIEWS: ViewChoice[] = [
  { key: "reading", label: "Reading", hint: "The question, its answer and its notes, to read" },
  { key: "workbench", label: "Workbench", hint: "Notes and manuscript beside what bears on them, with the acts that are yours" },
  { key: "linked", label: "Linked", hint: "What this question serves and what depends on its answer" },
];

/** The address parameters this screen keeps; everything else (the reader's trail) is carried untouched. */
const KEPT = ["view", "note", "cites", "scope", "nq", "compare", "mode", "act", "quote"] as const;

export function QuestionsScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const snap = live.picture!.snapshot;
  const p = route.params;
  const ordered = useMemo(() => orderQuestions(snap.questions), [snap.questions]);
  const asked = route.parts[2];
  const question = asked ? snap.questions.find((q) => q.id === asked) : ordered[0];
  const { view, remember } = useView("questions", VIEWS, p.get("view"));

  const standings = useMemo(() => new Map(snap.questions.map((q) => [q.id, questionStanding(q, snap, live.assessments, wb.known)])), [snap, live.assessments, wb.known]);

  // Links keep the reader's trail and this screen's parameters, changed as asked.
  const address: Address = useMemo(() => {
    const current: Record<string, string | undefined> = {};
    for (const key of KEPT) current[key] = p.get(key) ?? undefined;
    const reading = p.getAll("read");
    const link = (change: Record<string, string | undefined>, id = question?.id) => {
      const next = { ...current, ...change };
      if (next.view === "reading") next.view = undefined;
      return nbHref(wb.slug, "questions", id ? [id] : [], { ...next, read: reading.length ? reading : undefined, pin: p.get("pin") ?? undefined });
    };
    return {
      params: current,
      link,
      go: (change) => {
        location.hash = link(change);
      },
      replace: (change) => {
        history.replaceState(history.state, "", location.pathname + location.search + link(change));
        window.dispatchEvent(new HashChangeEvent("hashchange"));
      },
      question: (id) => nbHref(wb.slug, "questions", [id], view.key === "reading" ? {} : { view: view.key }),
    };
  }, [p, question?.id, wb.slug, view.key]);

  if (!snap.questions.length) {
    return (
      <div className="max-w-xl space-y-3">
        <Empty>No questions yet. A question gives the inquiry a direction: ask one, and the agent can be sent after it.</Empty>
        <AskQuestion />
      </div>
    );
  }

  const wide = view.key === "workbench";
  const switcher = <ViewSwitch views={VIEWS} view={view} to={(key) => address.link({ view: key, act: undefined, quote: undefined, compare: undefined, mode: undefined })} onPick={remember} />;

  return (
    <div className="@container/screen">
      <div className={cn("grid items-start gap-5", wide ? "@6xl/screen:grid-cols-[15rem_minmax(0,1fr)]" : "@3xl/screen:grid-cols-[14rem_minmax(0,1fr)]")}>
        <nav aria-label="Questions in this notebook" className={cn("hidden min-w-0 self-start", wide ? "@6xl/screen:sticky @6xl/screen:top-16 @6xl/screen:block" : "@3xl/screen:sticky @3xl/screen:top-16 @3xl/screen:block")}>
          <QuestionList questions={ordered} current={question?.id} standings={standings} address={address} />
        </nav>
        <div className="@container/main min-w-0 space-y-5">
          <div className={cn(wide ? "@6xl/screen:hidden" : "@3xl/screen:hidden")}>
            <QuestionPicker questions={ordered} current={question?.id} standings={standings} address={address} />
          </div>
          {!question ? (
            <Empty>
              This notebook has no question {asked}. <a className="underline" href={address.question(ordered[0].id)}>Open {ordered[0].id}</a>.
            </Empty>
          ) : (
            <article key={question.id} aria-labelledby="question-title" className="min-w-0 space-y-6">
              <QuestionHead question={question} standing={standings.get(question.id)!} switcher={switcher} />
              {view.key === "reading" && <ReadingView question={question} address={address} />}
              {view.key === "workbench" && <WorkbenchView question={question} address={address} />}
              {view.key === "linked" && <LinkedView question={question} address={address} standings={standings} />}
            </article>
          )}
        </div>
      </div>
    </div>
  );
}
