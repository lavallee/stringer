// Recognize the explicit three-band answer form produced by flip pursuit notebooks.
// If the structure is ambiguous the reader gets the complete original answer.

export type AnswerBands = { direct: string; adjacent: string; unresolved: string; qualifications: string };

export function answerBands(answer: string | null | undefined): AnswerBands | null {
  if (!answer || !/^\s*Banded\.\s+DIRECT\b/.test(answer)) return null;
  const markers = [...answer.matchAll(/(?:^|\s)(DIRECT|ADJACENT|UNRESOLVED)(?:\s+(\([^()\n]+\)))?\s*:\s*/g)];
  if (markers.map((match) => match[1]).join(",") !== "DIRECT,ADJACENT,UNRESOLVED") return null;
  const extract = (index: number) => {
    const marker = markers[index];
    const start = marker.index! + marker[0].length;
    const body = answer.slice(start, markers[index + 1]?.index).trim();
    return (marker[2] ? marker[2] + ": " : "") + body;
  };
  const direct = extract(0);
  const adjacent = extract(1);
  const last = extract(2);
  // Confidence and coverage qualify the recorded finding. Keep them available verbatim.
  const qualifiers = /(?:^|\s)Confidence:\s/.exec(last);
  const unresolved = (qualifiers ? last.slice(0, qualifiers.index) : last).trim();
  if (!direct || !adjacent || !unresolved) return null;
  return { direct, adjacent, unresolved, qualifications: qualifiers ? last.slice(qualifiers.index).trim() : "" };
}

type NoteScope = { zero_yield?: string | null; answers?: string | null };

/** Report the investigator's recorded scope at the time of each note. */
export function questionCoverage(question: { evidence?: NoteScope[] }): string {
  const notes = question.evidence;
  if (!Array.isArray(notes)) return "";
  if (!notes.length) return "No evidence notes recorded";
  const counts = { direct: 0, narrower: 0, related: 0, empty: 0, unclassified: 0 };
  for (const note of notes) {
    if (note.zero_yield) counts.empty++;
    else if (note.answers === "as-worded") counts.direct++;
    else if (note.answers === "narrower") counts.narrower++;
    else if (note.answers === "adjacent") counts.related++;
    else counts.unclassified++;
  }
  const pieces = [
    counts.direct && counts.direct + " as worded",
    counts.narrower && counts.narrower + " narrower",
    counts.related && counts.related + " related",
    counts.empty && counts.empty + (counts.empty === 1 ? " empty probe" : " empty probes"),
    counts.unclassified && counts.unclassified + " without a recorded scope",
  ].filter(Boolean);
  return "Recorded notes · " + pieces.join(" · ");
}
