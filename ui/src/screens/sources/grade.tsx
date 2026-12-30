// The reader's actions for a source: overruling its grade, for the cases where a person wants
// to. Grades are settled by the desk's rubric and checked by sample, so this is folded away
// under the heading, not a column of buttons. The letter follows from the tuple flip records
// (independence and basis); the grade's own reasons are shown in the reader below.
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import type { Target } from "@/logic/reading";
import type { Source } from "@/logic/types";
import type { Workbench } from "@/workbench/context";
import { ActStatus, useAct } from "@/screens/overview/parts";

export const INDEPENDENCE = ["independent", "corroborated", "self-reported", "derivative"];
export const BASIS = ["official-record", "platform-data", "measured", "survey", "panel", "single-operator", "synthesis", "spoken-management-remarks"];

const words = (v: string) => v.replace(/-/g, " ");

/** For the reader's `actions` slot: a source opens with a way to overrule its grade. */
export function sourceReaderActions(target: Target, wb: Workbench) {
  if (target.kind !== "source") return null;
  const source = wb.live.picture?.snapshot.sources.find((s) => s.id === target.id);
  if (!source) return null;
  return <GradeOverrule key={source.id} source={source} wb={wb} />;
}

function GradeOverrule({ source, wb }: { source: Source; wb: Workbench }) {
  const act = useAct();
  const [independence, setIndependence] = useState(source.independence && INDEPENDENCE.includes(source.independence) ? source.independence : "");
  const [basis, setBasis] = useState(typeof source.support?.basis === "string" && BASIS.includes(source.support.basis) ? source.support.basis : "");
  const [notes, setNotes] = useState("");
  const assessment = wb.live.assessments?.get(source.id);
  const unchanged = independence === (source.independence ?? "") && basis === (source.support?.basis ?? "");
  return (
    <details className="text-xs">
      <summary className="w-fit cursor-pointer text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
        {assessment?.way === "exception" ? "Check or overrule the grade" : "Overrule the grade"}
      </summary>
      <form
        className="mt-2 space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (!independence || !basis) return;
          act.run(
            "grade",
            () => wb.live.act("source.grade", { id: source.id, base: source.assessment_key, independence, basis, ...(notes.trim() ? { notes: notes.trim() } : {}) }),
            "Regraded. flip derives the letter from what you recorded; the standards read it again.",
          );
        }}
      >
        <p className="text-muted-foreground">The letter follows from these two judgments. Change one only where the rubric's reading is wrong, and say why.</p>
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-muted-foreground">
            Independence
            <NativeSelect size="sm" value={independence} onChange={(event) => setIndependence(event.target.value)}>
              <NativeSelectOption value="">Choose</NativeSelectOption>
              {INDEPENDENCE.map((v) => (
                <NativeSelectOption key={v} value={v}>
                  {words(v)}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
          <label className="grid gap-1 text-muted-foreground">
            Basis
            <NativeSelect size="sm" value={basis} onChange={(event) => setBasis(event.target.value)}>
              <NativeSelectOption value="">Choose</NativeSelectOption>
              {BASIS.map((v) => (
                <NativeSelectOption key={v} value={v}>
                  {words(v)}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        </div>
        <label className="grid gap-1 text-muted-foreground">
          Why
          <Input className="h-8" value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="What the rubric's reading missed" />
        </label>
        <Button type="submit" size="sm" disabled={!independence || !basis || unchanged || !notes.trim() || Boolean(act.busy)}>
          {act.busy ? "Regrading…" : "Regrade"}
        </Button>
        <ActStatus error={act.error} done={act.done} />
      </form>
    </details>
  );
}
