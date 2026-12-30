// What the chronology and the cast add to the reader: with a passage open (an extract of a held
// source, picked by selecting text or by finding it), a person adds it to the chronology as an
// event in one line, its date read from the passage, or adds a person or organisation it names.
// The passage is the source's own words, so the server's word-for-word check passes.
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { readJSON } from "@/lib/transport";
import { parseExtract, type Target } from "@/logic/reading";
import type { Workbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { datesIn } from "./model";

export function chronologyReaderActions(target: Target, wb: Workbench) {
  if (target.kind !== "extract") return null;
  const pin = parseExtract(target.id);
  if (!pin) return null;
  return <AddFromPassage key={target.id} wb={wb} source={pin.source} start={pin.start} end={pin.end} />;
}

function usePassage(wb: Workbench, source: string, start: number, end: number): string | null {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    const s = wb.live.picture?.snapshot.sources.find((x) => x.id === source);
    let live = true;
    readJSON<{ text: string; truncated?: boolean }>(`${wb.live.base}/page?path=${encodeURIComponent(s?.text ?? `sources/text/${source}.txt`)}`)
      .then((page) => {
        const body = page.truncated ? page.text.replace(/\n\n…$/, "") : page.text;
        if (live) setText(body.slice(start, end).replace(/\s+/g, " ").trim());
      })
      .catch(() => live && setText(null));
    return () => {
      live = false;
    };
  }, [wb.live.base, wb.live.picture, source, start, end]);
  return text;
}

function AddFromPassage({ wb, source, start, end }: { wb: Workbench; source: string; start: number; end: number }) {
  const passage = usePassage(wb, source, start, end);
  const dates = useMemo(() => (passage ? datesIn(passage) : []), [passage]);
  const [mode, setMode] = useState<"event" | "cast">("event");
  const [what, setWhat] = useState("");
  const [dateIndex, setDateIndex] = useState(0);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"person" | "organisation">("organisation");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  if (!passage) return null;
  const tooLong = passage.length > 2000;
  const run = async (name_: string, body: Record<string, unknown>) => {
    setBusy(true);
    setStatus("");
    try {
      const out = (await wb.live.run(name_, body, { invalidate: [`${wb.live.base}/chronology`, `${wb.live.base}/cast`] })) as { event?: { id: string }; entry?: { id: string }; new?: boolean };
      const id = out.event?.id ?? out.entry?.id;
      setStatus(out.new === false ? `Already recorded as ${id}.` : `Added as ${id}.`);
    } catch (reason) {
      setStatus(reason instanceof Error ? reason.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  };
  const chosen = dates[dateIndex];
  return (
    <details className="text-xs">
      <summary className="w-fit cursor-pointer text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">Add this passage to the chronology or the cast</summary>
      {tooLong ? (
        <p className="mt-2 text-muted-foreground">This passage is longer than 2,000 characters. Select the sentence that carries the event or names them.</p>
      ) : (
        <div className="mt-2 space-y-2">
          <div className="inline-flex rounded-lg border p-0.5" role="group" aria-label="Add as">
            {(["event", "cast"] as const).map((m) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)} className={`rounded-md px-2 py-0.5 ${mode === m ? "bg-muted font-medium text-foreground" : "text-muted-foreground"}`}>
                {m === "event" ? "An event" : "A person or organisation"}
              </button>
            ))}
          </div>
          {mode === "event" ? (
            <form
              className="space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!what.trim()) return setStatus("Say what happened, in one sentence.");
                const when = chosen ? { date: chosen.date, precision: chosen.precision, as_stated: chosen.as_stated, ...(chosen.end ? { end: chosen.end } : {}) } : { date: null, precision: "undated", as_stated: "" };
                run("event-add", { what: what.trim(), when, source, passage });
              }}
            >
              <label className="grid gap-1 text-muted-foreground">
                What happened, in one sentence
                <Input className="h-8 text-sm" value={what} onChange={(e) => setWhat(e.target.value)} />
              </label>
              {dates.length ? (
                <label className="inline-flex flex-wrap items-center gap-1.5 text-muted-foreground">
                  Dated by the passage's words
                  <NativeSelect size="sm" value={String(dateIndex)} onChange={(e) => setDateIndex(Number(e.target.value))}>
                    {dates.map((d, i) => (
                      <NativeSelectOption key={i} value={String(i)}>
                        “{d.as_stated}”
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </label>
              ) : (
                <p className="text-muted-foreground">The passage states no date; the event is recorded as undated.</p>
              )}
              <Button size="xs" type="submit" disabled={busy}>
                {busy ? "Adding…" : "Add the event"}
              </Button>
            </form>
          ) : (
            <form
              className="space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!name.trim() || !role.trim()) return setStatus("Give the name as the passage writes it, and their role in one line.");
                run("cast-add", { kind, name: name.trim(), role: role.trim(), source, passage });
              }}
            >
              <div className="flex flex-wrap items-end gap-2">
                <label className="grid min-w-40 flex-1 gap-1 text-muted-foreground">
                  Name, as the passage writes it
                  <Input className="h-8 text-sm" value={name} onChange={(e) => setName(e.target.value)} />
                </label>
                <NativeSelect size="sm" aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value as "person" | "organisation")}>
                  <NativeSelectOption value="organisation">Organisation</NativeSelectOption>
                  <NativeSelectOption value="person">Person</NativeSelectOption>
                </NativeSelect>
              </div>
              <label className="grid gap-1 text-muted-foreground">
                Role in this story, one line
                <Input className="h-8 text-sm" value={role} onChange={(e) => setRole(e.target.value)} />
              </label>
              <Button size="xs" type="submit" disabled={busy}>
                {busy ? "Adding…" : "Add to the cast"}
              </Button>
            </form>
          )}
          {status && (
            <p role="status" className="text-muted-foreground">
              {status}{" "}
              {status.startsWith("Added") && (
                <a className="underline" href={nbHref(wb.slug, mode === "event" ? "chronology" : "cast")}>
                  See it
                </a>
              )}
            </p>
          )}
        </div>
      )}
    </details>
  );
}
