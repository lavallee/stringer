// The commission form: the terms a pursuit is opened under. Only an editor sees it. "Draft it
// with the agent" fills every field for editing and saves nothing. A loosening of the desk's
// standards is refused by the server; its message is shown beside the standards.
import { useEffect, useId, useState } from "react";
import { Bot, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorBanner, Small } from "@/components/shell";
import { DraftNote, Field, Input, TextArea, useAct } from "@/screens/forms/parts";
import { FIELDS, budgetProblem, isLoosening, missingField, paramWords, toBody, toForm, type Commission, type Form } from "./logic";

export type DraftResult = { by: string; why?: string; draft: Partial<Commission> };

export function CommissionForm({
  initial,
  draft,
  save,
  saveLabel,
  known,
  onCancel,
  intro,
}: {
  initial: Partial<Commission> | null;
  /** Ask the agent for a draft (not saved). */
  draft: () => Promise<DraftResult>;
  /** Save the form's body; throws with the server's message. */
  save: (body: Record<string, unknown>) => Promise<unknown>;
  saveLabel: string;
  /** The desk's tightenable parameters and their desk values, when known, to choose from. */
  known?: { param: string; desk: unknown }[];
  onCancel?: () => void;
  intro?: React.ReactNode;
}) {
  const [form, setForm] = useState<Form>(() => toForm(initial));
  const [drafted, setDrafted] = useState<{ by: string; why?: string } | null>(null);
  const { busy, error, run } = useAct();
  const [touched, setTouched] = useState(false);
  const list = useId();
  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }));
  // A different commission (the notebook changed under the form) restarts it.
  const key = JSON.stringify(initial ?? null);
  useEffect(() => {
    setForm(toForm(initial));
    setDrafted(null);
    setTouched(false);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const loosening = error && isLoosening(error);
  const missing = touched ? missingField(form) : null;
  const sourcesProblem = budgetProblem(form.budget_sources, "sources");
  const runsProblem = budgetProblem(form.budget_runs, "runs");

  return (
    <form
      className="space-y-4"
      onSubmit={async (event) => {
        event.preventDefault();
        setTouched(true);
        if (missingField(form) || sourcesProblem || runsProblem) return;
        await run("save", () => save(toBody(form)));
      }}
    >
      {intro}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={Boolean(busy)}
          onClick={async () => {
            const got = await run("draft", draft);
            if (!got) return;
            setForm(toForm({ ...got.draft }));
            setDrafted({ by: got.by, why: got.why });
          }}
        >
          <Bot aria-hidden="true" />
          {busy === "draft" ? "Drafting…" : "Draft it with the agent"}
        </Button>
        <Small>Fills every field below for you to edit. Nothing is saved until you save.</Small>
      </div>
      {drafted && <DraftNote by={drafted.by} why={drafted.why} />}

      {FIELDS.map((f) => (
        <Field
          key={f.id}
          label={f.optional ? `${f.label} (optional)` : f.label}
          hint={f.hint}
          error={touched && !f.optional && !form[f.id].trim() ? `The commission needs ${f.label.toLowerCase()}.` : undefined}
        >
          {(props) => <TextArea {...props} serif={f.short} rows={f.short ? 2 : f.list ? 3 : 2} value={form[f.id]} onChange={(event) => set({ [f.id]: event.target.value } as Partial<Form>)} />}
        </Field>
      ))}

      <fieldset className="space-y-3 rounded-md border p-3">
        <legend className="px-1 text-xs font-medium">What the agent works within</legend>
        <Field label="Scope (optional)" hint="What is in the inquiry and what is out, in plain words.">
          {(props) => <TextArea {...props} rows={2} value={form.scope} onChange={(event) => set({ scope: event.target.value })} />}
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Sources to capture, at most (optional)" error={sourcesProblem}>
            {(props) => <Input {...props} inputMode="numeric" value={form.budget_sources} onChange={(event) => set({ budget_sources: event.target.value })} />}
          </Field>
          <Field label="Agent runs, at most (optional)" error={runsProblem}>
            {(props) => <Input {...props} inputMode="numeric" value={form.budget_runs} onChange={(event) => set({ budget_runs: event.target.value })} />}
          </Field>
        </div>
      </fieldset>

      <fieldset className="space-y-2 rounded-md border p-3" aria-describedby={loosening ? `${list}-refused` : undefined}>
        <legend className="px-1 text-xs font-medium">Standards this pursuit tightens (optional)</legend>
        <Small>The desk's standards apply unless you tighten one here. A commission can only make a standard stricter: a higher count, a higher grade, a requirement switched on.</Small>
        {form.standards.map((row, index) => {
          const meta = known?.find((k) => k.param === row.param);
          return (
            <div key={index} className="grid gap-2 sm:grid-cols-[1fr_9rem_auto] sm:items-end">
              <Field label={row.param ? paramWords(row.param) : "Parameter"} hint={meta ? `The desk's value: ${JSON.stringify(meta.desk)}` : undefined}>
                {(props) => (
                  <Input
                    {...props}
                    list={known ? `${list}-params` : undefined}
                    placeholder="e.g. rules.background.min_independent_origins"
                    className="font-mono text-xs"
                    value={row.param}
                    onChange={(event) => set({ standards: form.standards.map((r, i) => (i === index ? { ...r, param: event.target.value } : r)) })}
                  />
                )}
              </Field>
              <Field label="Value">
                {(props) => (
                  <Input
                    {...props}
                    className="font-mono text-xs"
                    value={row.value}
                    onChange={(event) => set({ standards: form.standards.map((r, i) => (i === index ? { ...r, value: event.target.value } : r)) })}
                  />
                )}
              </Field>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`Remove this tightening${row.param ? `: ${paramWords(row.param)}` : ""}`}
                onClick={() => set({ standards: form.standards.filter((_, i) => i !== index) })}
              >
                <X aria-hidden="true" />
              </Button>
            </div>
          );
        })}
        {known && (
          <datalist id={`${list}-params`}>
            {known.map((k) => (
              <option key={k.param} value={k.param}>
                {paramWords(k.param)} (desk: {JSON.stringify(k.desk)})
              </option>
            ))}
          </datalist>
        )}
        <Button type="button" size="xs" variant="outline" onClick={() => set({ standards: [...form.standards, { param: "", value: "" }] })}>
          <Plus aria-hidden="true" /> Add a tightening
        </Button>
        {loosening && (
          <p id={`${list}-refused`} role="alert" className="rounded-md border border-destructive/40 bg-destructive/5 px-2.5 py-1.5 text-xs">
            {error}
          </p>
        )}
      </fieldset>

      {!loosening && <ErrorBanner message={error} />}
      {missing && (
        <p role="alert" className="text-xs text-destructive">
          {missing}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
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
