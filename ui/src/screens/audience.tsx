// Audience: who the reporting is for and what they need answered. One section per audience:
// the brief laid out plainly, then its reader questions as a dense table with the standing of
// each answer and a header line such as "4 of 7 answered". Locking an audience's questions is
// one deliberate act; "Pursue" turns a reader question into a notebook question in one act.
//
// Reads: the notebook's picture (`story.audiences`, with each question's coverage and standing).
// Commands: audience-add, audience-draft, audience-edit, audience-remove, audience-lock,
// reader-question-add, reader-question-edit, reader-question-remove, reader-question-pursue.
import { useState } from "react";
import { Lock, Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Empty, Section, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { useWorkbench } from "@/workbench/context";
import { Brief, BriefForm } from "@/screens/audience/brief";
import { breakdown, headline, tally, type Audience, type Picture } from "@/screens/audience/logic";
import { AddQuestions, QuestionsTable, runner } from "@/screens/audience/questions";
import { useDesk } from "@/screens/forms/desk";

export function AudienceScreen({ route: _route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const { reporter } = useDesk();
  const pic: Picture = live.picture?.story?.audiences ?? { audiences: [], orphans: [] };
  const run = runner(live);
  const [adding, setAdding] = useState(false);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Small className="max-w-prose">Who the reporting is for, and the questions they need answered, in their words. The answer to each is only as good as the claims behind it.</Small>
        {reporter && !adding && (
          <Button size="sm" variant="outline" onClick={() => setAdding(true)}>
            <Plus aria-hidden="true" /> Add an audience
          </Button>
        )}
      </div>
      {adding && (
        <Section title="Add an audience">
          <BriefForm
            saveLabel="Add the audience"
            draft={async () => (await run("audience-draft", { kind: "brief" })) as never}
            save={async (body) => {
              await run("audience-add", body);
              setAdding(false);
            }}
            onCancel={() => setAdding(false)}
          />
        </Section>
      )}
      {pic.audiences.length === 0 && !adding && (
        <Empty>
          No audience yet. Say who this reporting is for: who they are, what they want and what would lose them. The agent can draft a brief from the commission and the notebook's questions for you to
          edit.
        </Empty>
      )}
      {pic.audiences.map((a) => (
        <AudienceSection key={a.id} a={a} run={run} live={live} canEdit={reporter} />
      ))}
      {pic.orphans.length > 0 && (
        <Section title="Questions without an audience" description="Their audience was removed. They are kept, not dropped.">
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {pic.orphans.map((q) => (
              <li key={q.id}>
                <span className="mr-1.5 font-mono text-[11px] text-muted-foreground">{q.id}</span>
                {q.text}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

function AudienceSection({ a, run, live, canEdit }: { a: Audience; run: ReturnType<typeof runner>; live: Parameters<typeof runner>[0]; canEdit: boolean }) {
  const t = tally(a);
  const [editing, setEditing] = useState(false);
  const [locking, setLocking] = useState(false);
  const [removing, setRemoving] = useState(false);
  const rest = breakdown(t);
  return (
    <Section
      id={a.id}
      title={
        <span>
          <span className="mr-2 font-mono text-[11px] font-normal text-muted-foreground">{a.id}</span>
          {a.name}
        </span>
      }
      description={
        <span className="tabular-nums">
          <span className="font-medium text-foreground">{headline(t)}</span>
          {rest.length > 0 && ` · ${rest.join(" · ")}`}
          {t.total > 0 && ` · ${t.locked} of ${t.total} locked`}
        </span>
      }
      action={
        canEdit && !editing ? (
          <Button size="xs" variant="ghost" onClick={() => setEditing(true)}>
            <Pencil aria-hidden="true" /> Edit the brief
          </Button>
        ) : undefined
      }
    >
      <div className="space-y-5">
        {editing ? (
          <BriefForm
            initial={a}
            saveLabel="Save the brief"
            save={async (body) => {
              await run("audience-edit", { audience: a.id, ...body });
              setEditing(false);
            }}
            onCancel={() => setEditing(false)}
          />
        ) : (
          <Brief a={a} />
        )}

        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium">What they need answered</h3>
            {canEdit && t.unlocked > 0 && (
              <Button size="xs" variant="outline" onClick={() => setLocking(true)}>
                <Lock aria-hidden="true" /> Lock {t.unlocked === t.total ? "the questions" : `${t.unlocked} open question${t.unlocked === 1 ? "" : "s"}`}
              </Button>
            )}
          </div>
          {a.questions.length === 0 ? (
            <Empty>No questions yet. Write the questions this audience needs the reporting to answer, before the reporting is done, or have the agent draft some below.</Empty>
          ) : (
            <QuestionsTable a={a} run={run} live={live} />
          )}
          {canEdit && <AddQuestions a={a} run={run} />}
          {canEdit && t.total === 0 && a.questions.length === 0 && (
            <div className="flex justify-end">
              <Button size="xs" variant="ghost" onClick={() => setRemoving(true)}>
                Remove this audience
              </Button>
            </div>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={locking}
        onOpenChange={setLocking}
        title={`Lock ${a.name}'s questions?`}
        consequence={
          <>
            Locking fixes the wording of the {t.unlocked} open question{t.unlocked === 1 ? "" : "s"} from now on, so the reporting cannot bend them to fit what it finds. A locked question can only be
            withdrawn, and only with a reason that stays on the record. You can still link claims to it and add new questions.
          </>
        }
        confirmLabel="Lock them"
        onConfirm={() => run("audience-lock", { audience: a.id })}
      />
      <ConfirmDialog
        open={removing}
        onOpenChange={setRemoving}
        title={`Remove ${a.name}?`}
        consequence={<>This removes the audience and its brief. It has no questions. The change is recorded in the notebook's story journal.</>}
        confirmLabel="Remove the audience"
        onConfirm={() => run("audience-remove", { audience: a.id })}
      />
    </Section>
  );
}
