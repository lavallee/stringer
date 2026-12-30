// An audience's brief: the form to write or edit it, and the plain layout that shows it.
import { useState } from "react";
import { Bot } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small } from "@/components/shell";
import { DraftNote, Field, Input, TextArea, useAct } from "@/screens/forms/parts";
import { FORM_WORDS, splitLines, type Audience } from "./logic";

type Brief = Pick<Audience, "name" | "who" | "wants" | "loses_them" | "register" | "knows" | "lacks" | "believes_wrongly" | "outcome" | "form">;
type DraftResult = { by: string; draft: Brief | null; message?: string };

const blank = (): Brief => ({ name: "", who: "", wants: "", loses_them: "", register: "", knows: [], lacks: [], believes_wrongly: [], outcome: "", form: "" });

export function BriefForm({
  initial,
  draft,
  save,
  saveLabel,
  onCancel,
}: {
  initial?: Partial<Brief>;
  draft?: () => Promise<DraftResult>;
  save: (body: Brief) => Promise<unknown>;
  saveLabel: string;
  onCancel?: () => void;
}) {
  const start = { ...blank(), ...initial };
  const [f, setF] = useState({ ...start, knows: start.knows.join("\n"), lacks: start.lacks.join("\n"), believes_wrongly: start.believes_wrongly.join("\n") });
  const [drafted, setDrafted] = useState<{ by: string; why?: string } | null>(null);
  const [touched, setTouched] = useState(false);
  const { busy, error, run } = useAct();
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        setTouched(true);
        if (!f.name.trim()) return;
        await run("save", () => save({ ...f, knows: splitLines(f.knows), lacks: splitLines(f.lacks), believes_wrongly: splitLines(f.believes_wrongly) }));
      }}
    >
      {draft && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={Boolean(busy)}
            onClick={async () => {
              const got = await run("draft", draft);
              if (!got) return;
              setDrafted({ by: got.by, why: got.message });
              if (got.draft) {
                const d = got.draft;
                setF({ ...d, knows: d.knows.join("\n"), lacks: d.lacks.join("\n"), believes_wrongly: d.believes_wrongly.join("\n") });
              }
            }}
          >
            <Bot aria-hidden="true" /> {busy === "draft" ? "Drafting…" : "Draft with the agent"}
          </Button>
          <Small>Fills the brief for you to edit. Nothing is saved until you save.</Small>
        </div>
      )}
      {drafted && <DraftNote by={drafted.by} why={drafted.why} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" error={touched && !f.name.trim() ? "Name the audience." : undefined}>
          {(p) => <Input {...p} value={f.name} onChange={(event) => set({ name: event.target.value })} />}
        </Field>
        <Field label="The form it takes">
          {(p) => (
            <NativeSelect {...p} className="w-full" value={f.form} onChange={(event) => set({ form: event.target.value })}>
              <NativeSelectOption value="">Not chosen yet</NativeSelectOption>
              {Object.entries(FORM_WORDS).map(([id, label]) => (
                <NativeSelectOption key={id} value={id}>
                  {label}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          )}
        </Field>
      </div>
      <Field label="Who they are">{(p) => <TextArea {...p} rows={2} value={f.who} onChange={(event) => set({ who: event.target.value })} />}</Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="What they want">{(p) => <TextArea {...p} rows={2} value={f.wants} onChange={(event) => set({ wants: event.target.value })} />}</Field>
        <Field label="What loses them">{(p) => <TextArea {...p} rows={2} value={f.loses_them} onChange={(event) => set({ loses_them: event.target.value })} />}</Field>
      </div>
      <Field label="The register to write in">{(p) => <Input {...p} value={f.register} onChange={(event) => set({ register: event.target.value })} />}</Field>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="What they know" hint="One per line.">
          {(p) => <TextArea {...p} rows={4} value={f.knows} onChange={(event) => set({ knows: event.target.value })} />}
        </Field>
        <Field label="What they lack" hint="One per line.">
          {(p) => <TextArea {...p} rows={4} value={f.lacks} onChange={(event) => set({ lacks: event.target.value })} />}
        </Field>
        <Field label="What they believe that is wrong" hint="One per line.">
          {(p) => <TextArea {...p} rows={4} value={f.believes_wrongly} onChange={(event) => set({ believes_wrongly: event.target.value })} />}
        </Field>
      </div>
      <Field label="What they can do or decide afterwards">{(p) => <TextArea {...p} rows={2} value={f.outcome} onChange={(event) => set({ outcome: event.target.value })} />}</Field>
      <ErrorBanner message={error} />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={Boolean(busy)}>
          {busy === "save" ? "Saving…" : saveLabel}
        </Button>
        {onCancel && (
          <Button type="button" size="sm" variant="outline" disabled={Boolean(busy)} onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}

function Column({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium text-muted-foreground">{title}</h4>
      {items.length ? (
        <ul className="list-disc space-y-0.5 pl-4 text-sm">
          {items.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">Nothing written</p>
      )}
    </div>
  );
}

const orDash = (v: string) => (v ? v : <span className="text-muted-foreground">Not written yet</span>);

/** The brief laid out plainly. */
export function Brief({ a }: { a: Audience }) {
  return (
    <div className="space-y-3">
      <dl className="grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[10rem_1fr]">
        <dt className="text-muted-foreground">Who they are</dt>
        <dd className="max-w-prose">{orDash(a.who)}</dd>
        <dt className="text-muted-foreground">What they want</dt>
        <dd className="max-w-prose">{orDash(a.wants)}</dd>
        <dt className="text-muted-foreground">What loses them</dt>
        <dd className="max-w-prose">{orDash(a.loses_them)}</dd>
        <dt className="text-muted-foreground">Register</dt>
        <dd className="max-w-prose">{orDash(a.register)}</dd>
        <dt className="text-muted-foreground">What they can do afterwards</dt>
        <dd className="max-w-prose">{orDash(a.outcome)}</dd>
        <dt className="text-muted-foreground">The form</dt>
        <dd>{a.form ? (FORM_WORDS[a.form] ?? a.form) : <span className="text-muted-foreground">Not chosen yet</span>}</dd>
      </dl>
      <div className="grid gap-4 sm:grid-cols-3">
        <Column title="What they know" items={a.knows} />
        <Column title="What they lack" items={a.lacks} />
        <Column title="What they believe that is wrong" items={a.believes_wrongly} />
      </div>
    </div>
  );
}
