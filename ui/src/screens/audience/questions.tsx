// An audience's reader questions as a dense table: the question, whether it is locked, the
// notebook question pursuing it, the claims answering it, and the standing of the answer.
import { useState } from "react";
import { Bot, Lock, Pencil, Plus, Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ConfirmDialog, ErrorBanner, Small, stamp } from "@/components/shell";
import { useIsMobile } from "@/hooks/use-mobile";
import { cn } from "@/lib/utils";
import type { Live } from "@/logic/notebook";
import { STANDING_LABEL } from "@/logic/standing";
import { Mark, Ref, Refs, By } from "@/workbench/evidence";
import { STANDING_TEXT } from "@/workbench/tones";
import { DraftNote, Field, Input, TextArea, useAct } from "@/screens/forms/parts";
import { live as isLive, splitLines, standingNote, type Audience, type ReaderQuestion } from "./logic";

type Run = (name: string, body: Record<string, unknown>) => Promise<Record<string, unknown>>;

export function runner(live: Live): Run {
  return (name, body) => live.run(name, body, { invalidate: live.base }) as Promise<Record<string, unknown>>;
}

function StandingCell({ q }: { q: ReaderQuestion }) {
  if (q.withdrawn) return <span className="text-xs text-muted-foreground">Withdrawn</span>;
  const s = q.coverage.standing;
  if (!s || !q.claims.length)
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
        <span aria-hidden="true" className="size-2 rounded-full border border-dashed border-muted-foreground" /> Nothing answers it
      </span>
    );
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs", STANDING_TEXT[s])}>
      <Mark standing={s} /> {STANDING_LABEL[s]}
    </span>
  );
}

function Locked({ q }: { q: ReaderQuestion }) {
  if (q.withdrawn)
    return (
      <span className="text-xs text-muted-foreground" title={q.withdrawn.reason}>
        Withdrawn
      </span>
    );
  return q.locked_at ? (
    <span className="inline-flex items-center gap-1 text-xs" title={`Locked ${stamp(q.locked_at)}`}>
      <Lock className="size-3" aria-hidden="true" /> Locked
    </span>
  ) : (
    <span className="text-xs text-muted-foreground">Open to edits</span>
  );
}

function Pursuit({ q, run, a }: { q: ReaderQuestion; run: Run; a: Audience }) {
  const { busy, error, run: act } = useAct();
  if (q.question) return <Ref id={q.question} />;
  if (q.withdrawn) return <span className="text-xs text-muted-foreground">None</span>;
  return (
    <div className="space-y-1">
      <Button
        size="xs"
        variant="outline"
        disabled={Boolean(busy)}
        onClick={() => act("pursue", () => run("reader-question-pursue", { audience: a.id, id: q.id }))}
        title="Opens a question in this notebook from this one and links the two"
      >
        <Search aria-hidden="true" /> {busy ? "Opening…" : "Pursue"}
      </Button>
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

export function QuestionsTable({ a, run, live, readOnlyNote }: { a: Audience; run: Run; live: Live; readOnlyNote?: string }) {
  const [editing, setEditing] = useState<string | null>(null);
  const qs = a.questions;
  const mobile = useIsMobile();
  if (!qs.length) return null;
  return (
    <>
      {!mobile && (
        <div>
          <Table className="table-fixed">
            <caption className="sr-only">Reader questions for {a.name}, with the notebook question pursuing each, the claims answering it, and the standing of the answer.</caption>
            <TableHeader>
              <TableRow>
                <TableHead>Question</TableHead>
                <TableHead className="w-24">Locked</TableHead>
                <TableHead className="w-24">Pursued as</TableHead>
                <TableHead className="w-36">Answered by</TableHead>
                <TableHead className="w-44">Standing of the answer</TableHead>
                <TableHead className="w-10">
                  <span className="sr-only">Edit</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {qs.map((q) => (
                <QRow key={q.id} q={q} a={a} run={run} live={live} editing={editing === q.id} setEditing={(on) => setEditing(on ? q.id : null)} />
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {mobile && (
        <ul className="divide-y" aria-label={`Reader questions for ${a.name}`}>
          {qs.map((q) => (
            <li key={q.id} className="space-y-1.5 py-3">
              <p className={cn("font-serif text-[15px] leading-snug", q.withdrawn && "text-muted-foreground line-through")}>
                <span className="mr-1.5 font-mono text-[11px] text-muted-foreground no-underline">{q.id}</span>
                {q.text}
              </p>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Locked q={q} />
                <StandingCell q={q} />
                <Pursuit q={q} run={run} a={a} />
              </div>
              <Refs ids={q.claims} none="No claim answers it yet" />
              {standingNote(q) && <p className="text-xs text-muted-foreground">{standingNote(q)}</p>}
              {!q.withdrawn && (
                <Button size="xs" variant="ghost" onClick={() => setEditing(editing === q.id ? null : q.id)} aria-expanded={editing === q.id}>
                  <Pencil aria-hidden="true" /> Edit
                </Button>
              )}
              {editing === q.id && <EditQ q={q} a={a} run={run} live={live} done={() => setEditing(null)} />}
            </li>
          ))}
        </ul>
      )}
      {readOnlyNote && <Small>{readOnlyNote}</Small>}
    </>
  );
}

function QRow({ q, a, run, live, editing, setEditing }: { q: ReaderQuestion; a: Audience; run: Run; live: Live; editing: boolean; setEditing: (on: boolean) => void }) {
  return (
    <>
      <TableRow className="align-top" data-state={editing ? "selected" : undefined}>
        <TableCell className="py-2 whitespace-normal">
          <p className={cn("font-serif text-[15px] leading-snug", q.withdrawn && "text-muted-foreground line-through")}>
            <span className="mr-1.5 font-mono text-[11px] text-muted-foreground no-underline">{q.id}</span>
            {q.text}
          </p>
          {q.withdrawn && (
            <p className="mt-0.5 text-xs text-muted-foreground">
              Withdrawn by <By by={q.withdrawn.by} />: {q.withdrawn.reason}
            </p>
          )}
        </TableCell>
        <TableCell className="py-2 whitespace-normal">
          <Locked q={q} />
        </TableCell>
        <TableCell className="py-2 whitespace-normal">
          <Pursuit q={q} run={run} a={a} />
        </TableCell>
        <TableCell className="py-2 whitespace-normal">
          <Refs ids={q.claims} none="No claim yet" />
        </TableCell>
        <TableCell className="py-2 whitespace-normal">
          <StandingCell q={q} />
          {standingNote(q) && <p className="mt-0.5 ml-3.5 text-xs text-muted-foreground">{standingNote(q)}</p>}
        </TableCell>
        <TableCell className="py-2 whitespace-normal">
          {!q.withdrawn && (
            <Button size="icon-xs" variant="ghost" onClick={() => setEditing(!editing)} aria-expanded={editing} aria-label={`Edit ${q.id}`} title={`Edit ${q.id}`}>
              <Pencil aria-hidden="true" />
            </Button>
          )}
        </TableCell>
      </TableRow>
      {editing && (
        <TableRow className="bg-muted/30 hover:bg-muted/30">
          <TableCell colSpan={6} className="px-4 py-3 whitespace-normal">
            <EditQ q={q} a={a} run={run} live={live} done={() => setEditing(false)} />
          </TableCell>
        </TableRow>
      )}
    </>
  );
}

function EditQ({ q, a, run, live, done }: { q: ReaderQuestion; a: Audience; run: Run; live: Live; done: () => void }) {
  const [text, setText] = useState(q.text);
  const [question, setQuestion] = useState(q.question ?? "");
  const [claims, setClaims] = useState(q.claims.join(", "));
  const [reason, setReason] = useState("");
  const [withdrawing, setWithdrawing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const { busy, error, run: act } = useAct();
  const locked = Boolean(q.locked_at);
  const open = (live.picture?.snapshot.questions ?? []).filter((x) => x.status === "open" || x.id === q.question);
  const known = live.picture?.snapshot.claims ?? [];
  return (
    <form
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        const ids = claims
          .split(/[\s,]+/)
          .map((x) => x.trim().toUpperCase())
          .filter(Boolean);
        const ok = await act("save", () => run("reader-question-edit", { audience: a.id, id: q.id, ...(text !== q.text ? { text } : {}), question, claims: ids }));
        if (ok) done();
      }}
    >
      <Field label="The question, in the reader's words" hint={locked ? "Locked: the wording is fixed. To change it, withdraw this question with a reason and add a new one." : undefined}>
        {(p) => <TextArea {...p} serif rows={2} disabled={locked} value={text} onChange={(event) => setText(event.target.value)} />}
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Notebook question pursuing it">
          {(p) => (
            <NativeSelect {...p} className="w-full" value={question} onChange={(event) => setQuestion(event.target.value)}>
              <NativeSelectOption value="">None yet</NativeSelectOption>
              {open.map((x) => (
                <NativeSelectOption key={x.id} value={x.id}>
                  {x.id}: {x.text.length > 70 ? x.text.slice(0, 70) + "…" : x.text}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          )}
        </Field>
        <Field label="Claims that answer it" hint="Claim ids, separated by commas.">
          {(p) => (
            <>
              <Input {...p} list={`claims-${q.id}`} className="font-mono text-xs" value={claims} onChange={(event) => setClaims(event.target.value)} />
              <datalist id={`claims-${q.id}`}>
                {known.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.text.slice(0, 80)}
                  </option>
                ))}
              </datalist>
            </>
          )}
        </Field>
      </div>
      <ErrorBanner message={error} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={Boolean(busy)}>
          {busy === "save" ? "Saving…" : "Save"}
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={Boolean(busy)} onClick={done}>
          Cancel
        </Button>
        <span className="flex-1" />
        {locked ? (
          <Button type="button" size="sm" variant="ghost" onClick={() => setWithdrawing(!withdrawing)} aria-expanded={withdrawing}>
            Withdraw it…
          </Button>
        ) : (
          <Button type="button" size="sm" variant="ghost" onClick={() => setRemoving(true)}>
            Remove it
          </Button>
        )}
      </div>
      {withdrawing && (
        <div className="space-y-2 rounded-md border p-3">
          <Small className="max-w-prose">A locked question is never deleted. Withdrawing it keeps its words and your reason on the record, and stops it counting.</Small>
          <Field label="Why is it withdrawn?">{(p) => <Input {...p} value={reason} onChange={(event) => setReason(event.target.value)} />}</Field>
          <Button
            type="button"
            size="sm"
            disabled={!reason.trim() || Boolean(busy)}
            onClick={async () => (await act("withdraw", () => run("reader-question-remove", { audience: a.id, id: q.id, reason }))) && done()}
          >
            Withdraw {q.id}
          </Button>
        </div>
      )}
      <ConfirmDialog
        open={removing}
        onOpenChange={setRemoving}
        title={`Remove ${q.id}?`}
        consequence={<>This deletes the question. It is not locked, so nothing else records it. The claims linked to it are not touched.</>}
        confirmLabel="Remove it"
        onConfirm={async () => {
          await run("reader-question-remove", { audience: a.id, id: q.id });
          done();
        }}
      />
    </form>
  );
}

/** Add reader questions one at a time, or draft a set with the agent and keep the ones you want. */
export function AddQuestions({ a, run }: { a: Audience; run: Run }) {
  const [text, setText] = useState("");
  const [drafts, setDrafts] = useState<string[] | null>(null);
  const [by, setBy] = useState<{ by: string; why?: string } | null>(null);
  const { busy, error, run: act } = useAct();
  const addOne = async () => {
    if (!text.trim()) return;
    if (await act("add", () => run("reader-question-add", { audience: a.id, text }))) setText("");
  };
  return (
    <div className="space-y-2 rounded-md border bg-muted/30 p-3">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          addOne();
        }}
      >
        <Field label="Add a question in the reader's words" className="min-w-0 flex-1 basis-72">
          {(p) => <Input {...p} value={text} onChange={(event) => setText(event.target.value)} placeholder="e.g. Will the charger near me work when I get there?" />}
        </Field>
        <Button type="submit" size="sm" disabled={!text.trim() || Boolean(busy)}>
          <Plus aria-hidden="true" /> Add
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={Boolean(busy)}
          onClick={async () => {
            const got = await act("draft", () => run("audience-draft", { kind: "questions", audience: a.id }));
            if (!got) return;
            const list = ((got.draft as { questions?: string[] } | null)?.questions ?? []) as string[];
            setBy({ by: String(got.by), why: got.message as string | undefined });
            setDrafts(list);
          }}
        >
          <Bot aria-hidden="true" /> {busy === "draft" ? "Drafting…" : "Draft with the agent"}
        </Button>
      </form>
      {by && <DraftNote by={by.by} why={by.why} />}
      {drafts && drafts.length > 0 && (
        <div className="space-y-2">
          <Small>The agent's questions. Change any, drop what is wrong, then add the rest. Nothing is saved yet.</Small>
          <ul className="space-y-1.5">
            {drafts.map((d, i) => (
              <li key={i} className="flex items-start gap-1.5">
                <Input aria-label={`Drafted question ${i + 1}`} value={d} onChange={(event) => setDrafts(drafts.map((x, j) => (j === i ? event.target.value : x)))} />
                <Button type="button" size="icon-sm" variant="ghost" aria-label={`Drop drafted question ${i + 1}`} onClick={() => setDrafts(drafts.filter((_, j) => j !== i))}>
                  <X aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              disabled={Boolean(busy) || !splitLines(drafts.join("\n")).length}
              onClick={async () => {
                const keep = splitLines(drafts.join("\n"));
                const ok = await act("addall", async () => {
                  for (const t of keep) await run("reader-question-add", { audience: a.id, text: t });
                });
                if (ok !== undefined) {
                  setDrafts(null);
                  setBy(null);
                }
              }}
            >
              {busy === "addall" ? "Adding…" : `Add ${splitLines(drafts.join("\n")).length} questions`}
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => (setDrafts(null), setBy(null))}>
              Discard the draft
            </Button>
          </div>
        </div>
      )}
      <ErrorBanner message={error} />
    </div>
  );
}

export { isLive };
