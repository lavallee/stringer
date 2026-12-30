// Bringing a dataset in is one decision. Pick a table the notebook holds (or one inside a held
// archive, or an address); the tool reads it and infers its description, shown as a readable
// summary with whatever it could not infer listed; the person says whether it may be republished
// (never pre-selected) and under what licence; acquiring and pinning then run as a job, with its
// steps shown. Correcting an inferred field is possible, folded away.
import { useEffect, useId, useState } from "react";
import { Bot, Check, CircleDashed, CircleX, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOptGroup, NativeSelectOption } from "@/components/ui/native-select";
import { ErrorBanner, Small, bytes, count } from "@/components/shell";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { Ref } from "@/workbench/evidence";
import { Field, TextArea, useAct } from "@/screens/forms/parts";
import { isJob, stepOf, useJob, type JobRecord } from "@/screens/look/job";
import {
  REDISTRIBUTION,
  REDISTRIBUTION_CHOICE,
  acquireSteps,
  needsWords,
  summarizeInferred,
  typeWord,
  type DataPicture,
  type DraftForm,
  type Inferred,
  type Redistribution,
} from "@/screens/datasets/logic";

type Draft = { id: string; form: DraftForm; inferred: Inferred[]; needs: string[]; summary?: { rows?: number | null; review_tokens?: string[] } };
type AcquireResult = { ok?: boolean; steps?: { step: string; ok: boolean; message?: string; summary?: Record<string, unknown> }[]; pin?: { release_id?: string } };

export function BringIn({ live, pic, canWrite }: { live: Live; pic: DataPicture; canWrite: boolean }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const job = useJob<AcquireResult>(live, "data-acquire");
  const waiting = pic.drafts.filter((id) => pic.draftForms?.[id]);

  if (!pic.role.ready)
    return (
      <div role="note" className="max-w-prose space-y-1 rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
        <p>
          <span className="font-medium text-foreground">Bringing a dataset in needs the data tool, which is not available here.</span> {pic.role.detail}
        </p>
        {pic.role.fix && <p>To fix: {pic.role.fix}</p>}
        <p>What still works: numbers computed from the notebook's figures, below, and everything under Look at the data.</p>
      </div>
    );
  if (!canWrite) return <Small>Bringing a dataset in is a reporter's act. Ask an editor to give you the reporter role.</Small>;

  return (
    <div className="space-y-4">
      {(job.job || job.running) && <AcquireProgress job={job.job} error={job.error} result={job.result} onDone={job.clear} />}
      {draft ? (
        <Decide
          live={live}
          draft={draft}
          onCancel={() => setDraft(null)}
          onStarted={(record) => {
            setDraft(null);
            job.follow(record);
          }}
        />
      ) : (
        <>
          <Pick live={live} pic={pic} onDraft={setDraft} />
          {waiting.length > 0 && (
            <div className="space-y-1">
              <p className="text-xs font-medium">Read, and waiting for a rights decision</p>
              <ul className="divide-y text-sm">
                {waiting.map((id) => {
                  const form = pic.draftForms![id];
                  const extra = pic.draftInferred?.[id];
                  return (
                    <li key={id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5">
                      <span className="min-w-0 flex-1">
                        {form.title || id} <span className="font-mono text-[11px] text-muted-foreground">{id}</span>
                      </span>
                      <Button size="xs" variant="outline" onClick={() => setDraft({ id, form, inferred: extra?.inferred ?? [], needs: extra?.needs ?? ["rights.redistribution"] })}>
                        Decide its rights
                      </Button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {pic.described.length > 0 && <Described live={live} ids={pic.described} onStarted={job.follow} busy={job.running} />}
        </>
      )}
    </div>
  );
}

/** Step one: what to bring in. */
function Pick({ live, pic, onDraft }: { live: Live; pic: DataPicture; onDraft: (d: Draft) => void }) {
  const [from, setFrom] = useState(pic.held[0] ? `source:${pic.held[0].id}` : "url");
  const [url, setUrl] = useState("");
  const [choose, setChoose] = useState<string[] | null>(null);
  const [entry, setEntry] = useState("");
  const act = useAct();
  const held = pic.held.find((h) => `source:${h.id}` === from);
  useEffect(() => {
    setChoose(null);
    setEntry("");
  }, [from]);
  const read = () =>
    act.run("adopt", async () => {
      const body = from === "url" ? { url: url.trim() } : { source: held!.id, ...(entry ? { entry } : {}) };
      const out = (await live.run("data-adopt", body)) as Record<string, unknown>;
      if (Array.isArray(out.choose)) {
        setChoose(out.choose as string[]);
        if (!(out.choose as string[]).length) throw new Error(String(out.message ?? "This archive holds no table that can be read."));
        return;
      }
      const form = out.form as DraftForm;
      onDraft({ id: form.id, form, inferred: (out.inferred as Inferred[]) ?? [], needs: (out.needs as string[]) ?? ["rights.redistribution"], summary: out.summary as Draft["summary"] });
    });
  const ready = from === "url" ? /^https?:\/\/\S+$/i.test(url.trim()) : Boolean(held) && (!choose || Boolean(entry));
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="What to bring in" className="w-full sm:w-auto sm:min-w-80">
          {(p) => (
            <NativeSelect {...p} value={from} onChange={(e) => setFrom(e.target.value)}>
              {pic.held.length > 0 && (
                <NativeSelectOptGroup label="A table the notebook holds">
                  {pic.held.map((h) => (
                    <NativeSelectOption key={h.id} value={`source:${h.id}`}>
                      {h.id}: {h.file}
                      {h.zip ? " (an archive)" : ""}
                      {h.bytes ? ` · ${bytes(h.bytes)}` : ""}
                    </NativeSelectOption>
                  ))}
                </NativeSelectOptGroup>
              )}
              <NativeSelectOption value="url">An address on the web</NativeSelectOption>
            </NativeSelect>
          )}
        </Field>
        {from === "url" && (
          <Field label="Address" className="min-w-0 flex-1">
            {(p) => <Input {...p} type="url" inputMode="url" placeholder="https://…/table.csv" value={url} onChange={(e) => setUrl(e.target.value)} />}
          </Field>
        )}
        {choose && choose.length > 0 && (
          <Field label="Which table in the archive" className="min-w-0 flex-1 sm:max-w-80">
            {(p) => (
              <NativeSelect {...p} value={entry} onChange={(e) => setEntry(e.target.value)}>
                <NativeSelectOption value="">Choose one of {choose.length}…</NativeSelectOption>
                {choose.map((name) => (
                  <NativeSelectOption key={name} value={name}>
                    {name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            )}
          </Field>
        )}
        <Button size="sm" disabled={!ready || Boolean(act.busy)} onClick={read}>
          {act.busy ? "Reading it…" : "Read it"}
        </Button>
      </div>
      {held && (
        <p className="text-xs text-muted-foreground">
          <Ref id={held.id} /> {held.title}
        </p>
      )}
      {!pic.held.length && from === "url" && <Small>The notebook holds no table file yet, so give an address. A table the agent captures as a source appears here to pick.</Small>}
      <ErrorBanner message={act.error} />
    </div>
  );
}

/** Step two: what the tool inferred, and the one decision. */
function Decide({ live, draft, onCancel, onStarted }: { live: Live; draft: Draft; onCancel: () => void; onStarted: (job: JobRecord) => void }) {
  const s = summarizeInferred(draft.inferred);
  const [rights, setRights] = useState<Redistribution | "">("");
  const [licence, setLicence] = useState(s.licence && s.licence !== "unknown" ? s.licence : "");
  const [fix, setFix] = useState<Record<string, string>>({});
  const act = useAct();
  const name = useId();
  const needLicence = rights === "allowed" || rights === "restricted";
  const ready = Boolean(rights) && (!needLicence || licence.trim().length > 0);
  const missing = needsWords(draft.needs);
  const fields = draft.form.shape?.fields ?? [];
  const bring = () =>
    act.run("bring", async () => {
      const set = Object.fromEntries(Object.entries(fix).filter(([, v]) => v.trim() !== ""));
      const out = (await live.run("data-describe", { id: draft.id, rights: { redistribution: rights, license: licence.trim() || "unknown" }, set, acquire: true })) as Record<string, unknown>;
      if (isJob(out.job)) onStarted(out.job);
      else throw new Error("It was described, but acquiring did not start. Use “Acquire and pin” below.");
    });
  const rows = draft.summary?.rows;
  return (
    <section aria-label={`Bringing in ${draft.form.title || draft.id}`} className="space-y-4 rounded-md border px-3 py-3 sm:px-4">
      <div className="space-y-1">
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <Bot className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          <span>
            Read by the data tool{rows != null ? `: ${count(rows)} rows` : ""}
            {fields.length ? `, ${fields.length} fields` : ""}
            {s.key ? `, one row per ${s.key}` : ""}. This is what it inferred; it is accepted unless you correct it.
          </span>
        </p>
        <h3 className="text-base font-medium">{draft.form.title || draft.id}</h3>
        {draft.form.description && <p className="max-w-prose font-serif text-[15px] leading-relaxed">{draft.form.description}</p>}
      </div>
      <dl className="grid max-w-3xl gap-x-4 gap-y-1 text-sm sm:grid-cols-[10rem_1fr]">
        {s.about
          .filter((a) => a.label !== "Title" && a.label !== "What it is")
          .map((a) => (
            <div key={a.label} className="contents">
              <dt className="text-muted-foreground">{a.label}</dt>
              <dd>
                {a.value} <span className="text-xs text-muted-foreground">({a.how})</span>
              </dd>
            </div>
          ))}
        {s.types.length > 0 && (
          <>
            <dt className="text-muted-foreground">Fields</dt>
            <dd className="space-y-0.5">
              {s.types.map(([type, names]) => (
                <p key={type}>
                  <span className="tabular-nums">{names.length}</span> of {typeWord(type)}: <span className="font-mono text-xs">{names.slice(0, 8).join(", ")}{names.length > 8 ? `, and ${names.length - 8} more` : ""}</span>
                </p>
              ))}
            </dd>
          </>
        )}
        {s.markers.length > 0 && (
          <>
            <dt className="text-muted-foreground">Missing values</dt>
            <dd>
              {s.markers.slice(0, 6).map((m, i) => (
                <span key={i} className="block">
                  <span className="font-mono text-xs">{JSON.stringify(m.token)}</span> in <span className="font-mono text-xs">{m.field}</span> read as {m.state.replace(/_/g, " ")}
                </span>
              ))}
              {s.markers.length > 6 && <span className="block text-xs text-muted-foreground">and {s.markers.length - 6} more</span>}
            </dd>
          </>
        )}
      </dl>
      {(missing.length > 0 || s.review.length > 0) && (
        <div className="space-y-1 text-sm">
          <p className="text-xs font-medium">What it could not infer</p>
          <ul className="list-disc space-y-0.5 pl-5">
            {missing.map((m) => (
              <li key={m}>{m}. Add it under “Correct what was inferred”, or leave it: it can be said later.</li>
            ))}
            {s.review.map((t) => (
              <li key={t}>
                Whether <span className="font-mono text-xs">{JSON.stringify(t)}</span> is a value or a marker for a missing one. It is kept as a value.
              </li>
            ))}
          </ul>
        </div>
      )}

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">May its rows be republished with the story?</legend>
        <p className="text-xs text-muted-foreground">This is the one decision the tool cannot make. Nothing is chosen for you.</p>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {REDISTRIBUTION.map((r) => (
            <label key={r} className={cn("flex cursor-pointer items-start gap-2 rounded-md border px-2.5 py-2 text-sm has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring", rights === r && "border-foreground")}>
              <input type="radio" name={name} value={r} checked={rights === r} onChange={() => setRights(r)} className="mt-1 size-3.5 accent-foreground" />
              <span>
                <span className="block font-medium">{REDISTRIBUTION_CHOICE[r].label}</span>
                <span className="block text-xs text-muted-foreground">{REDISTRIBUTION_CHOICE[r].hint}</span>
              </span>
            </label>
          ))}
        </div>
        <Field label="Under what licence" hint={needLicence ? "Name the licence or the reason it is free to publish, as the publisher states it." : "Optional: what the publisher's terms say, if known."} className="max-w-xl">
          {(p) => <Input {...p} value={licence} onChange={(e) => setLicence(e.target.value)} placeholder="e.g. Public domain (US federal government work), CC BY 4.0" />}
        </Field>
      </fieldset>

      <details className="text-sm">
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Correct what was inferred</summary>
        <div className="mt-2 grid max-w-3xl gap-2 sm:grid-cols-2">
          <Field label="Title">{(p) => <Input {...p} placeholder={draft.form.title} value={fix.title ?? ""} onChange={(e) => setFix({ ...fix, title: e.target.value })} />}</Field>
          <Field label="Publisher">{(p) => <Input {...p} placeholder={draft.form.publisher || "Not known"} value={fix.publisher ?? ""} onChange={(e) => setFix({ ...fix, publisher: e.target.value })} />}</Field>
          <Field label="What it is" className="sm:col-span-2">
            {(p) => <TextArea {...p} placeholder={draft.form.description} value={fix.description ?? ""} onChange={(e) => setFix({ ...fix, description: e.target.value })} />}
          </Field>
          {fields.length > 0 && (
            <div className="space-y-1 sm:col-span-2">
              <p className="text-xs font-medium">Units of the numeric fields</p>
              <div className="grid max-h-56 gap-1 overflow-y-auto sm:grid-cols-2">
                {fields
                  .filter((f) => f.type === "integer" || f.type === "number")
                  .map((f) => (
                    <label key={f.name} className="flex items-center gap-2 text-xs">
                      <span className="w-32 shrink-0 truncate font-mono" title={f.name}>
                        {f.name}
                      </span>
                      <Input className="h-7" placeholder={f.unit || "unit"} value={fix[`shape.fields.${f.name}.unit`] ?? ""} onChange={(e) => setFix({ ...fix, [`shape.fields.${f.name}.unit`]: e.target.value })} />
                    </label>
                  ))}
              </div>
            </div>
          )}
        </div>
      </details>

      <ErrorBanner message={act.error} />
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={!ready || Boolean(act.busy)} onClick={bring}>
          {act.busy ? "Starting…" : "Bring it in"}
        </Button>
        <Button size="sm" variant="outline" onClick={onCancel}>
          Not now
        </Button>
        <span className="text-xs text-muted-foreground">{!rights ? "Say whether it may be republished first." : needLicence && !licence.trim() ? "Name the licence." : "It is then captured, shaped, released and pinned."}</span>
      </div>
    </section>
  );
}

/** A dataset described but not pinned (bringing it in stopped part way, or the rights were decided elsewhere). */
function Described({ live, ids, onStarted, busy }: { live: Live; ids: string[]; onStarted: (j: JobRecord) => void; busy: boolean }) {
  const act = useAct();
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium">Described, not yet pinned</p>
      <ul className="divide-y text-sm">
        {ids.map((id) => (
          <li key={id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5">
            <span className="min-w-0 flex-1 font-mono text-xs">{id}</span>
            <Button
              size="xs"
              variant="outline"
              disabled={busy || Boolean(act.busy)}
              onClick={() =>
                act.run(id, async () => {
                  const out = await live.run("data-acquire", { id, pin: true });
                  if (isJob(out)) onStarted(out);
                })
              }
            >
              Acquire and pin
            </Button>
          </li>
        ))}
      </ul>
      <ErrorBanner message={act.error} />
    </div>
  );
}

const STEP_ICON = { done: Check, failed: CircleX, running: Loader2, waiting: CircleDashed } as const;
const STEP_WORD = { done: "done", failed: "stopped here", running: "working", waiting: "waiting" } as const;

function AcquireProgress({ job, error, result, onDone }: { job: JobRecord | null; error: string; result: AcquireResult | null; onDone: () => void }) {
  const steps = acquireSteps(stepOf(job), result, Boolean(error));
  const finished = Boolean(result) || Boolean(error);
  const ok = result?.ok;
  return (
    <section aria-label="Bringing the dataset in" className="space-y-2 rounded-md border px-3 py-2">
      <p className="text-sm font-medium" aria-live="polite">
        {!finished ? "Bringing it in…" : ok ? `Pinned${result?.pin?.release_id ? `: release ${result.pin.release_id}` : ""}. It is in the table above.` : "Bringing it in stopped."}
      </p>
      <ol className="grid gap-1 text-xs sm:grid-cols-4">
        {steps.map((s) => {
          const Icon = STEP_ICON[s.state];
          return (
            <li key={s.step} className={cn("flex items-start gap-1.5", s.state === "failed" ? "text-destructive" : s.state === "waiting" ? "text-muted-foreground" : "text-foreground")}>
              <Icon className={cn("mt-px size-3.5 shrink-0", s.state === "running" && "animate-spin")} aria-hidden="true" />
              <span>
                {s.label} <span className="text-muted-foreground">· {STEP_WORD[s.state]}</span>
                {s.message && <span className="block">{s.message}</span>}
              </span>
            </li>
          );
        })}
      </ol>
      {error && <p className="text-xs text-destructive">{error}</p>}
      {finished && (
        <Button size="xs" variant="outline" onClick={onDone}>
          Dismiss
        </Button>
      )}
    </section>
  );
}
