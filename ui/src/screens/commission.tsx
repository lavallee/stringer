// The commission: the terms this pursuit was opened under, as a readable page. The question,
// what changes for the reader, the smallest useful answer, the standard of proof, the rivals,
// when to stop and when to reopen, what the agent works within, and what this pursuit tightened
// beyond the desk's standards. An editor can write or revise it; "draft it with the agent"
// fills the form and saves nothing.
//
// Reads: the notebook's picture (`story.signals` is the commission), `GET /api/nb/{slug}/standards`.
// Commands: `commission-draft`, `commission-save`.
import { useMemo, useState } from "react";
import { Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, ErrorBanner, Kv, Loading, Section, Small, day } from "@/components/shell";
import type { Route } from "@/lib/route";
import { useLive } from "@/logic/live";
import { useWorkbench } from "@/workbench/context";
import { By } from "@/workbench/evidence";
import { CommissionForm, type DraftResult } from "@/screens/commission/form";
import { flatten, paramWords, valueWords, type Commission } from "@/screens/commission/logic";
import { useDesk } from "@/screens/forms/desk";

type Change = { param: string; desk: unknown; value: unknown };
type Refusal = { param: string; value: unknown; desk?: unknown; why: string };
type Rule = { name: string; rule: string; says: string; enabled?: boolean };
type Standards = {
  id: string;
  version: number | string;
  digest: string;
  desk?: { from?: string };
  rules: Rule[];
  tightened: Change[];
  refused: Refusal[];
  commission?: unknown;
  valid?: boolean;
  problems?: string[];
  standards?: Record<string, unknown>;
};

const NOT_PARAMS = /(^|\.)(says|id|version|enabled|title|digest|schema|adopted_by|adopted_at|tightened_by|refused|cap)$/;

export function CommissionScreen({ route: _route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const { editor } = useDesk();
  const commission: Commission | null = live.picture?.story?.signals ?? null;
  const standards = useLive<Standards>(`${live.base}/standards`);
  const [editing, setEditing] = useState(false);

  const known = useMemo(() => {
    const set = standards.data?.standards;
    if (!set) return undefined;
    return flatten(set)
      .filter((r) => !NOT_PARAMS.test(r.param) && !/^queue\./.test(r.param))
      .map((r) => ({ param: r.param, desk: r.value }));
  }, [standards.data]);

  const save = async (body: Record<string, unknown>) => {
    await live.run("commission-save", { ...body, revise: Boolean(commission) }, { invalidate: live.base });
    setEditing(false);
  };
  const draft = async () => (await live.run("commission-draft", {}, { invalidate: false })) as unknown as DraftResult;

  const form = (
    <CommissionForm
      initial={commission}
      draft={draft}
      save={save}
      known={known}
      saveLabel={commission ? "Save the revised commission" : "Save the commission"}
      onCancel={commission ? () => setEditing(false) : undefined}
      intro={
        commission ? (
          <Small className="max-w-prose">Saving replaces the terms on this page. The old terms stay in the notebook's record, and the log says the commission was revised.</Small>
        ) : (
          <Small className="max-w-prose">
            This notebook was opened without a commission. Writing one says what the pursuit is for and when it stops; it can also tighten the desk's standards for this pursuit.
          </Small>
        )
      }
    />
  );

  return (
    <div className="space-y-4">
      <ErrorBanner message={standards.error} onRetry={standards.refetch} />
      {commission ? <Terms c={commission} editor={editor} editing={editing} onEdit={() => setEditing(true)} /> : <NoCommission />}
      {editing && commission && editor && <Section title="Revise the commission">{form}</Section>}
      {!commission && editor && <Section title="Write the commission">{form}</Section>}
      {!commission && !editor && <Small>Only an editor writes a commission. Ask one if this pursuit needs terms of its own.</Small>}
      <StandardsSection s={standards.data} loading={standards.loading} commission={commission} />
    </div>
  );
}

function NoCommission() {
  return (
    <Section title="No commission" description="This notebook was opened without one.">
      <div className="max-w-prose space-y-2 text-sm leading-relaxed">
        <p>Nothing says what this pursuit is for, when to stop or when to pick it up again.</p>
        <p>
          What applies by default: the desk's standards, as written below. Under them a claim can still be established by a rule or by a person, and the agent works inside this notebook's own
          questions. A commission can add a stricter standard of proof, a budget and a scope for the agent.
        </p>
      </div>
    </Section>
  );
}

function List({ items, none }: { items?: string[]; none: string }) {
  if (!items?.length) return <span className="text-muted-foreground">{none}</span>;
  return (
    <ul className="list-disc space-y-0.5 pl-4">
      {items.map((x) => (
        <li key={x}>{x}</li>
      ))}
    </ul>
  );
}

function Terms({ c, editor, editing, onEdit }: { c: Commission; editor: boolean; editing: boolean; onEdit: () => void }) {
  const budget = c.budget && (c.budget.sources != null || c.budget.runs != null) ? c.budget : null;
  return (
    <Section
      title="The terms"
      description={
        <span>
          Commissioned by <By by={c.commissioned_by} /> on {day(c.commissioned_at)}
          {c.signal && (
            <>
              , from signal{" "}
              <a className="font-mono underline underline-offset-2" href={`#signals?open=${encodeURIComponent(c.signal)}`}>
                {c.signal}
              </a>
            </>
          )}
          {"."}
        </span>
      }
      action={
        editor && !editing ? (
          <Button size="xs" variant="outline" onClick={onEdit}>
            <Pencil aria-hidden="true" /> Revise
          </Button>
        ) : undefined
      }
    >
      <div className="space-y-4">
        <p className="max-w-prose font-serif text-lg leading-snug">{c.question}</p>
        <Kv
          stack
          rows={[
            ["What changes for the reader", <span className="max-w-prose">{c.reader_change}</span>],
            ["The smallest useful answer", <span className="max-w-prose">{c.smallest_answer}</span>],
            ["The standard of proof", <span className="max-w-prose">{c.answer_standard}</span>],
            ["Rival explanations", <List items={c.rivals} none="None named" />],
            ["Stop when", <List items={c.stop_when} none="No stop condition written" />],
            ["Reopen when", <List items={c.reopen_when} none="No reopen condition written" />],
            ["Scope", c.scope ? <span className="max-w-prose whitespace-pre-line">{c.scope}</span> : <span className="text-muted-foreground">Not limited beyond the question</span>],
            [
              "Budget",
              budget ? (
                <span>{[budget.sources != null && `${budget.sources} sources to capture`, budget.runs != null && `${budget.runs} agent runs`].filter(Boolean).join(", ")}, at most</span>
              ) : (
                <span className="text-muted-foreground">No budget set; the desk's default applies</span>
              ),
            ],
          ]}
        />
      </div>
    </Section>
  );
}

function StandardsSection({ s, loading, commission }: { s: Standards | null; loading: boolean; commission: Commission | null }) {
  if (!s) return loading ? <Loading what="the standards" /> : null;
  const ruleOf = (param: string) => s.rules.find((r) => r.name === param.split(".")[1]);
  return (
    <Section title="Standards for this pursuit" description={`The desk's standards (${s.id}, version ${s.version}) apply. A commission can only tighten them.`}>
      <div className="space-y-3 text-sm">
        {s.tightened.length === 0 && s.refused.length === 0 ? (
          <p className="text-muted-foreground">{commission ? "This commission tightens nothing: the desk's standards apply as they are." : "Nothing here tightens them."}</p>
        ) : null}
        {s.tightened.length > 0 && (
          <div>
            <h3 className="mb-1 text-xs font-medium">Tightened here</h3>
            <ul className="divide-y rounded-md border">
              {s.tightened.map((t) => (
                <li key={t.param} className="space-y-0.5 px-3 py-2">
                  <p>
                    <span className="font-medium">{paramWords(t.param)}</span>: {valueWords(t.param, t.desk)} at the desk, <span className="font-medium">{valueWords(t.param, t.value)}</span> here.
                  </p>
                  {ruleOf(t.param) && <p className="max-w-prose text-xs text-muted-foreground">{ruleOf(t.param)!.says}</p>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {s.refused.length > 0 && (
          <div>
            <h3 className="mb-1 text-xs font-medium">Refused, and not applied</h3>
            <ul className="divide-y rounded-md border border-destructive/40">
              {s.refused.map((r) => (
                <li key={r.param} className="px-3 py-2">
                  <p>
                    <span className="font-medium">{paramWords(r.param)}</span>: {valueWords(r.param, r.value)} was asked for. {r.why[0].toUpperCase() + r.why.slice(1)}.
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
        <details className="rounded-md border px-3 py-2">
          <summary className="cursor-pointer text-xs font-medium">The rules in force, in the desk's words</summary>
          <dl className="mt-2 space-y-2">
            {s.rules.map((r) => (
              <div key={r.name}>
                <dt className="font-mono text-xs text-muted-foreground">
                  {r.rule}
                  {r.enabled === false ? " (switched off)" : ""}
                </dt>
                <dd className="max-w-prose text-xs leading-relaxed">{r.says}</dd>
              </div>
            ))}
          </dl>
        </details>
        {s.valid === false && s.problems?.length ? <Empty>These standards cannot be applied yet: {s.problems.join("; ")}.</Empty> : null}
      </div>
    </Section>
  );
}
