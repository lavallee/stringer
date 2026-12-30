// What the reader offers while the Questions screen is open: a passage (an extracted one, or a
// pinned transcript passage) can be taken into a note on the question being read. The link
// opens that question's Workbench with the note form open and the passage quoted; the form reads
// the passage again and checks it is still what was chosen.
//
// For the notebook route to pass to `<Reader actions>` when this screen is showing.
import { hashParts, type Target } from "@/logic/reading";
import type { Workbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { orderQuestions } from "@/screens/questions/logic";

/** The question a quoted passage should go to: the one open on the screen, else the first open one. */
export function questionInView(wb: Workbench, hash = location.hash): string | null {
  const parts = hashParts(hash).path.split("/");
  const snap = wb.live.picture?.snapshot;
  if (!snap?.questions.length) return null;
  const named = parts[2] === "questions" && parts[3] ? decodeURIComponent(parts[3]) : null;
  if (named && snap.questions.some((q) => q.id === named)) return named;
  return orderQuestions(snap.questions)[0].id;
}

export function questionReaderActions(target: Target, wb: Workbench) {
  if (target.kind !== "extract" && target.kind !== "passage") return null;
  const qid = questionInView(wb);
  if (!qid) return null;
  const to = nbHref(wb.slug, "questions", [qid], { view: "workbench", act: "note", quote: `${target.kind}:${target.id}` });
  return (
    <a href={to} className="inline-flex w-fit items-center rounded-md border px-2 py-1 text-xs font-medium hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
      Use in a note on {qid}
    </a>
  );
}
