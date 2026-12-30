import { diffLines, diffWordsWithSpace } from "diff";
import type { DiffPart } from "@/logic/edit-passages";

export type Comparison = { unit: "word" | "line" | "document"; parts: DiffPart[] };

// Fixed work limits make edit coordinates repeatable across machines.
// Large manuscripts start at lines to bound token allocation on a phone.
export function compareText(before: string, after: string): Comparison {
  if (before === after) return { unit: "word", parts: [{ value: before }] };
  if (before.length + after.length <= 140_000) {
    const words = diffWordsWithSpace(before, after, { maxEditLength: 2200 });
    if (words) return { unit: "word", parts: words };
  }
  const lines = diffLines(before, after, { maxEditLength: 3000 });
  if (lines) return { unit: "line", parts: lines };
  return {
    unit: "document",
    parts: [...(before ? [{ removed: true, value: before }] : []), ...(after ? [{ added: true, value: after }] : [])],
  };
}
