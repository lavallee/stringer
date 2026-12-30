// What this piece may use: the closed packet a draft is held to. The claims its beats rest on,
// each with its standing and how it was settled; the quotations with their agreed attribution;
// the piece's definitions and the unknowns it must admit; and the claims held back.
import { useId, useState } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorBanner, Loading, Section, Small } from "@/components/shell";
import { standingOf } from "@/logic/standing";
import { useWorkbench } from "@/workbench/context";
import { Prose, Quote, Ref, StandingLabel } from "@/workbench/evidence";
import { useAct } from "@/screens/runs/act";
import type { Packet, Projection } from "@/screens/outline/logic";

export function PacketPanel({ p, packet, error, closed }: { p: Projection; packet: Packet | null; error: string; closed: boolean }) {
  const wb = useWorkbench()!;
  const claims = new Map((wb.live.picture?.snapshot.claims ?? []).map((c) => [c.id, c]));
  return (
    <Section title="What this piece may use" description="A draft may state only what is here. Every sentence that asserts something cites one of these claims.">
      <ErrorBanner message={error} />
      {!packet ? (
        <Loading what="the packet" />
      ) : (
        <div className="space-y-4 text-sm">
          <div>
            <h3 className="text-xs text-muted-foreground">Claims ({packet.claims.length})</h3>
            {packet.claims.length === 0 ? (
              <Small className="mt-1">No established claim yet. Add claims to the beats; only established ones come into the packet.</Small>
            ) : (
              <ul className="mt-1 divide-y">
                {packet.claims.map((c) => {
                  const claim = claims.get(c.id);
                  const view = claim ? standingOf(claim, wb.live.assessments) : null;
                  return (
                    <li key={c.id} className="space-y-0.5 py-1.5">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                        <Ref id={c.id} />
                        {view && <StandingLabel view={view} className="text-xs" />}
                        <span className="text-xs text-muted-foreground">in {c.beats.join(", ")}</span>
                      </div>
                      <p className="line-clamp-3 text-xs">{c.text}</p>
                      {c.value && (
                        <p className="text-xs text-muted-foreground tabular-nums">
                          Value: {c.value} {c.unit}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {packet.withheld.length > 0 && (
            <div>
              <h3 className="text-xs text-muted-foreground">Held back ({packet.withheld.length})</h3>
              <ul className="mt-1 space-y-1">
                {packet.withheld.map((w) => (
                  <li key={w.id} className="flex flex-wrap items-center gap-x-1.5 text-xs">
                    <Ref id={w.id} /> {w.why}, named in {w.beats.join(", ")}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div>
            <h3 className="text-xs text-muted-foreground">Quotations ({packet.quotations.length})</h3>
            {packet.quotations.length === 0 ? (
              <Small className="mt-1">None agreed. A quotation in the draft must match one of these word for word.</Small>
            ) : (
              <ul className="mt-1 space-y-2">
                {packet.quotations.map((q) => (
                  <li key={q.ref + q.text}>
                    <Quote text={q.text} reference={q.attribution} match="unchecked">
                      <span className="font-mono">{q.ref}</span>
                    </Quote>
                  </li>
                ))}
              </ul>
            )}
            {packet.unread_passages.length > 0 && <Small className="mt-1">{packet.unread_passages.length} pinned passage(s) could not be read, so they are not usable yet.</Small>}
          </div>

          <Definitions p={p} closed={closed} />
          <Unknowns p={p} closed={closed} />
        </div>
      )}
    </Section>
  );
}

function Definitions({ p, closed }: { p: Projection; closed: boolean }) {
  const wb = useWorkbench()!;
  const id = useId();
  const [term, setTerm] = useState("");
  const [meaning, setMeaning] = useState("");
  const [adding, setAdding] = useState(false);
  const act = useAct();
  const save = (definitions: { term: string; meaning: string }[]) => act.run("defs", () => wb.live.run("outline-edit", { projection: p.id, definitions }));
  return (
    <div>
      <h3 className="text-xs text-muted-foreground">Definitions ({p.definitions.length})</h3>
      <dl className="mt-1 space-y-1">
        {p.definitions.map((d, i) => (
          <div key={i} className="flex items-start gap-1 text-xs">
            <div className="min-w-0 flex-1">
              <dt className="inline font-medium">{d.term}: </dt>
              <dd className="inline">{d.meaning}</dd>
            </div>
            {!closed && (
              <Button size="icon-xs" variant="ghost" aria-label={`Remove the definition of ${d.term}`} onClick={() => save(p.definitions.filter((_, j) => j !== i))}>
                <X aria-hidden="true" />
              </Button>
            )}
          </div>
        ))}
      </dl>
      {!closed && !adding && (
        <Button size="xs" variant="ghost" className="mt-1 -ml-2" onClick={() => setAdding(true)}>
          Add a definition
        </Button>
      )}
      {!closed && adding && (
        <form
          className="mt-1.5 grid gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (!term.trim() || !meaning.trim()) return;
            save([...p.definitions, { term: term.trim(), meaning: meaning.trim() }]).then(() => {
              setTerm("");
              setMeaning("");
              setAdding(false);
            });
          }}
        >
          <label htmlFor={`${id}-t`} className="sr-only">Term</label>
          <Input id={`${id}-t`} className="text-foreground h-7 text-xs" placeholder="Term" autoFocus value={term} onChange={(e) => setTerm(e.target.value)} />
          <label htmlFor={`${id}-m`} className="sr-only">What it means</label>
          <div className="flex gap-1">
            <Input id={`${id}-m`} className="text-foreground h-7 text-xs" placeholder="What it means here" value={meaning} onChange={(e) => setMeaning(e.target.value)} />
            <Button size="sm" variant="outline" type="submit" disabled={!term.trim() || !meaning.trim()}>
              Add
            </Button>
          </div>
        </form>
      )}
      <ErrorBanner message={act.error} />
    </div>
  );
}

function Unknowns({ p, closed }: { p: Projection; closed: boolean }) {
  const wb = useWorkbench()!;
  const id = useId();
  const [text, setText] = useState("");
  const [adding, setAdding] = useState(false);
  const act = useAct();
  const save = (unknowns: string[]) => act.run("unknowns", () => wb.live.run("outline-edit", { projection: p.id, unknowns }));
  return (
    <div>
      <h3 className="text-xs text-muted-foreground">What it must say is not known ({p.unknowns.length})</h3>
      <ul className="mt-1 space-y-1">
        {p.unknowns.map((u, i) => (
          <li key={i} className="flex items-start gap-1 text-xs">
            <span className="min-w-0 flex-1"><Prose text={u} inline /></span>
            {!closed && (
              <Button size="icon-xs" variant="ghost" aria-label="Remove this unknown" onClick={() => save(p.unknowns.filter((_, j) => j !== i))}>
                <X aria-hidden="true" />
              </Button>
            )}
          </li>
        ))}
      </ul>
      {!closed && !adding && (
        <Button size="xs" variant="ghost" className="mt-1 -ml-2" onClick={() => setAdding(true)}>
          Add an unknown
        </Button>
      )}
      {!closed && adding && (
        <form
          className="mt-1.5 flex gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (!text.trim()) return;
            save([...p.unknowns, text.trim()]).then(() => { setText(""); setAdding(false); });
          }}
        >
          <label htmlFor={id} className="sr-only">An unknown</label>
          <Input id={id} className="text-foreground h-7 text-xs" placeholder="Something the piece cannot establish" autoFocus value={text} onChange={(e) => setText(e.target.value)} />
          <Button size="sm" variant="outline" type="submit" disabled={!text.trim()}>
            Add
          </Button>
        </form>
      )}
      <ErrorBanner message={act.error} />
    </div>
  );
}
