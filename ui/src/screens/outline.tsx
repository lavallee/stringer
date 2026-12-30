// Outline (`#nb/<slug>/outline[/<P>]`): from established claims to a signed-off piece. One
// projection at a time (one piece, for one audience, in one form):
//
//   the track     where the piece stands and exactly what moving on needs
//   the beats     what each passage does for the reader, the one sentence it says, the reader
//                 questions it answers and the claims it rests on, and whether it is ready;
//                 reorderable from the keyboard; each opens to its text
//   drafting      the agent drafts a beat, or every ready beat; its proposals are kept by
//                 reading the piece whole (one act), with per-beat keep and discard secondary
//   the packet    what this piece may use: claims with their standing and how each was
//                 settled, quotations with their attribution, definitions and unknowns
//   review        the truth check first (it blocks), then findings that need a ruling, then
//                 warnings, counted and folded; no score
//   sign-off      an editor's act: the conditions, the lede's claims as a short checklist, and
//                 the record of who signed which version
//
// Reads: the picture (`story.outline`), `GET …/outline/{P}/packet`, `GET …/outline/{P}/critique`.
// Commands: outline-new, outline-edit, outline-beat, outline-state, outline-signoff,
// outline-assemble, outline-draft-request, outline-proposal, outline-finding.
import { useEffect, useId, useMemo, useState } from "react";
import { Check, Circle, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Small, stamp } from "@/components/shell";
import type { Route } from "@/lib/route";
import { cn } from "@/lib/utils";
import { useLive } from "@/logic/live";
import { useWorkbench } from "@/workbench/context";
import { By } from "@/workbench/evidence";
import { nbHref } from "@/workbench/routes";
import { useAct } from "@/screens/runs/act";
import { Beats, PieceWhole } from "@/screens/outline/beats";
import { PacketPanel } from "@/screens/outline/packet";
import { Review, SignOff } from "@/screens/outline/review";
import { FORMS, OUTLINE_STATES, STATE_LABEL, STATE_MEANS, nextMove, splitReview, stateIndex, type Critique, type OutlinePicture, type Packet, type Projection } from "@/screens/outline/logic";

export function OutlineScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const outline = (live.picture?.story?.outline as OutlinePicture | undefined) ?? null;
  const projections = outline?.projections ?? [];
  const asked = route.parts[2];
  const [planning, setPlanning] = useState(false);
  const chosen = projections.find((p) => p.id === asked) ?? projections.find((p) => !["released", "superseded"].includes(p.state)) ?? projections[0];

  if (!outline) return <Empty>This server does not keep an outline for this notebook.</Empty>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        {projections.length > 0 && (
          <label className="grid gap-1 text-xs text-muted-foreground">
            Piece
            <NativeSelect size="sm" value={chosen?.id ?? ""} onChange={(event) => (location.hash = nbHref(wb.slug, "outline", [event.target.value]))}>
              {projections.map((p) => (
                <NativeSelectOption key={p.id} value={p.id}>
                  {p.id} · {p.title} ({STATE_LABEL[p.state]?.toLowerCase() ?? p.state})
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </label>
        )}
        <Button size="sm" variant={planning ? "secondary" : "outline"} aria-expanded={planning} onClick={() => setPlanning(!planning)}>
          <Plus aria-hidden="true" /> Plan a new piece
        </Button>
      </div>
      {planning && <PlanForm outline={outline} onDone={(id) => { setPlanning(false); if (id) location.hash = nbHref(wb.slug, "outline", [id]); }} />}
      {!chosen ? (
        !planning && <Empty>No piece is planned yet. Plan one: choose who it is for and its form, and its beats arrive in the form's order. Each beat then rests on claims the notebook has established.</Empty>
      ) : (
        <ProjectionView key={chosen.id} p={chosen} outline={outline} />
      )}
    </div>
  );
}

function PlanForm({ outline, onDone }: { outline: OutlinePicture; onDone: (id?: string) => void }) {
  const wb = useWorkbench()!;
  const id = useId();
  const [audience, setAudience] = useState(outline.audiences[0]?.id ?? "");
  const [form, setForm] = useState("answer");
  const [title, setTitle] = useState("");
  const act = useAct();
  const chosen = FORMS.find((f) => f.id === form);
  return (
    <form
      className="space-y-2 rounded-md border p-3"
      aria-label="Plan a new piece"
      onSubmit={(event) => {
        event.preventDefault();
        act.run("new", async () => {
          const out = await wb.live.run("outline-new", { form, ...(title.trim() ? { title: title.trim() } : {}), ...(audience ? { audience } : {}) });
          onDone((out.projection as Projection | undefined)?.id);
        });
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-xs text-muted-foreground">
          For
          {outline.audiences.length ? (
            <NativeSelect size="sm" value={audience} onChange={(event) => setAudience(event.target.value)}>
              {outline.audiences.map((a) => (
                <NativeSelectOption key={a.id} value={a.id}>
                  {a.id} · {a.name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          ) : (
            <span className="flex h-7 items-center text-sm text-foreground">General readers (no audience is described yet)</span>
          )}
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Form
          <NativeSelect size="sm" value={form} onChange={(event) => setForm(event.target.value)}>
            {FORMS.map((f) => (
              <NativeSelectOption key={f.id} value={f.id}>
                {f.label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </label>
        <label htmlFor={`${id}-title`} className="grid min-w-56 flex-1 gap-1 text-xs text-muted-foreground">
          Working title
          <Input id={`${id}-title`} className="text-foreground h-7" value={title} onChange={(event) => setTitle(event.target.value)} placeholder={chosen?.label} />
        </label>
      </div>
      {chosen && <Small>Beats, in order: {chosen.order.join(" · ")}. Each can be renamed, moved or removed.</Small>}
      <ErrorBanner message={act.error} />
      <div className="flex gap-1.5">
        <Button size="sm" type="submit" disabled={Boolean(act.busy)}>
          {act.busy ? "Planning…" : "Plan it"}
        </Button>
        <Button size="sm" type="button" variant="ghost" onClick={() => onDone()}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** The packet and the critique, read again whenever the projection changes. */
function useProjectionReads(p: Projection) {
  const wb = useWorkbench()!;
  const base = `${wb.live.base}/outline/${p.id}`;
  const packet = useLive<{ packet: Packet }>(`${base}/packet`);
  const critique = useLive<Critique>(`${base}/critique`);
  const claimsStamp = (wb.live.picture?.snapshot.claims ?? []).map((c) => c.status).join();
  const stampOf = JSON.stringify([p.beats, p.state, p.findings, p.definitions, p.unknowns, p.manuscript, claimsStamp]);
  const { refetch: a } = packet;
  const { refetch: b } = critique;
  useEffect(() => {
    a();
    b();
  }, [stampOf, a, b]);
  return { packet: packet.data?.packet ?? null, packetError: packet.error, critique: critique.data ?? null, critiqueError: critique.error };
}

function ProjectionView({ p, outline }: { p: Projection; outline: OutlinePicture }) {
  const wb = useWorkbench()!;
  const { packet, packetError, critique, critiqueError } = useProjectionReads(p);
  const review = useMemo(() => (critique ? splitReview(critique) : null), [critique]);
  const audience = outline.audiences.find((a) => a.id === p.audience);
  const form = FORMS.find((f) => f.id === p.form);
  const closed = ["released", "superseded"].includes(p.state);
  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h2 className="font-serif text-xl leading-snug">{p.title}</h2>
        <p className="text-xs text-muted-foreground">
          {p.id} · {form?.label ?? p.form} for {audience ? `${audience.name} (${audience.id})` : "general readers"}
          {p.manuscript && <> · manuscript {p.manuscript.version}{p.manuscriptCurrent ? "" : " (out of date)"}</>}
        </p>
      </header>
      <Track p={p} />
      {closed && <Small>This piece is {STATE_LABEL[p.state]?.toLowerCase()}; changes to it go through a correction.</Small>}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-4">
          <Beats p={p} outline={outline} closed={closed} />
          <PieceWhole p={p} closed={closed} />
        </div>
        <aside aria-label="What this piece may use" className="min-w-0">
          <PacketPanel p={p} packet={packet} error={packetError} closed={closed} />
        </aside>
      </div>
      <Review p={p} critique={critique} review={review} error={critiqueError} closed={closed} />
      <SignOff p={p} review={review} assessments={wb.live.assessments} closed={closed} />
    </div>
  );
}

/** The state as a short track, with exactly what moving on needs. */
function Track({ p }: { p: Projection }) {
  const wb = useWorkbench()!;
  const at = stateIndex(p.state);
  const move = nextMove(p);
  const act = useAct();
  return (
    <section aria-label="Where the piece stands" className="space-y-2">
      <ol className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs">
        {OUTLINE_STATES.map((s, i) => (
          <li key={s} className="flex items-center gap-1" aria-current={i === at ? "step" : undefined} title={STATE_MEANS[s]}>
            {i > 0 && <span aria-hidden="true" className="mx-0.5 h-px w-3 bg-border" />}
            <span className={cn("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5", i === at ? "bg-muted font-medium text-foreground" : i < at ? "text-foreground" : "text-muted-foreground")}>
              {i < at ? <Check className="size-3" aria-hidden="true" /> : <Circle className={cn("size-2.5", i === at && "fill-foreground")} aria-hidden="true" />}
              {STATE_LABEL[s]}
              <span className="sr-only">{i < at ? " (done)" : i === at ? " (now)" : ""}</span>
            </span>
          </li>
        ))}
      </ol>
      {move && (
        <div className="flex flex-wrap items-start gap-x-3 gap-y-1.5 text-sm">
          {move.needs.length ? (
            <div className="min-w-0 flex-1">
              <p className="text-xs text-muted-foreground">To be {STATE_LABEL[move.to].toLowerCase()}, it needs:</p>
              <ul className="mt-0.5 list-disc space-y-0.5 pl-4">
                {move.needs.slice(0, 6).map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
                {move.needs.length > 6 && <li className="text-muted-foreground">and {move.needs.length - 6} more like these</li>}
              </ul>
            </div>
          ) : (
            <p className="flex-1 text-sm">Nothing holds it back from being marked {STATE_LABEL[move.to].toLowerCase()}.</p>
          )}
          <Button size="sm" variant={move.needs.length ? "outline" : "default"} disabled={move.needs.length > 0 || Boolean(act.busy)} onClick={() => act.run("move", () => wb.live.run("outline-state", { projection: p.id, to: move.to }))}>
            Mark it {STATE_LABEL[move.to].toLowerCase()}
          </Button>
        </div>
      )}
      {p.state === "verification" && <Small>Next: an editor signs it off, below.</Small>}
      {p.signoff && (
        <p className="text-sm">
          Signed off by <By by={p.signoff.by} /> on {stamp(p.signoff.at)}, manuscript {p.signoff.version}.
        </p>
      )}
      <ErrorBanner message={act.error} />
    </section>
  );
}

