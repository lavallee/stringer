// A notebook's members and who is here now. A notebook is open to the whole desk until
// "limit to members" is switched on; then only its members, editors and the owner can see it.
import { useState } from "react";
import { Eye, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Empty, ErrorBanner, Loading, Section, Small } from "@/components/shell";
import { href } from "@/lib/route";
import { command, useResource } from "@/lib/transport";
import type { Desk } from "@/logic/types";
import { useAct } from "@/screens/forms/parts";
import type { Members } from "./logic";

export function NotebookMembers({ slug }: { slug: string | null }) {
  const desk = useResource<Desk>("/api/desk");
  const notebooks = desk.data?.notebooks ?? [];
  const picker = (
    <label className="grid gap-1 text-xs text-muted-foreground">
      Notebook
      <NativeSelect size="sm" value={slug ?? ""} onChange={(event) => (location.hash = href("settings", [], { nb: event.target.value || undefined }))}>
        <option value="">Choose a notebook</option>
        {notebooks.map((n) => (
          <NativeSelectOption key={n.slug} value={n.slug}>
            {n.title.length > 70 ? n.title.slice(0, 70) + "…" : n.title}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </label>
  );
  return (
    <Section title="Notebook members" description="Who may open a notebook, and who is in it right now. Choose a notebook to see its members.">
      <div className="space-y-3">
        {picker}
        {slug ? <Body slug={slug} /> : notebooks.length === 0 && desk.data ? <Empty>There are no notebooks on this desk yet.</Empty> : null}
      </div>
    </Section>
  );
}

function Body({ slug }: { slug: string }) {
  const read = useResource<Members>(`/api/nb/${encodeURIComponent(slug)}/people`);
  const { busy, error, run } = useAct();
  const [adding, setAdding] = useState("");
  const m = read.data;
  if (!m)
    return read.missing ? (
      <Empty>There is no notebook “{slug}” on this desk, or you may not open it.</Empty>
    ) : read.loading ? (
      <Loading what="the members" />
    ) : (
      <ErrorBanner message={read.error} onRetry={read.refetch} />
    );
  const limited = m.members !== null;
  const ids = new Set((m.members ?? []).map((x) => x.id));
  const candidates = m.people.filter((p) => !ids.has(p.id));
  return (
    <div className="space-y-3">
      <ErrorBanner message={read.error || error || m.problem || ""} onRetry={read.error ? read.refetch : undefined} />
      <div className="flex flex-wrap items-center gap-3 rounded-md border px-3 py-2">
        <div className="min-w-0 flex-1 text-sm">
          <p className="font-medium">{limited ? "Limited to its members" : "Open to the whole desk"}</p>
          <p className="max-w-prose text-xs text-muted-foreground">
            {limited
              ? "Only the people below, editors and the desk owner can open this notebook. Everyone else is told there is no such notebook."
              : "Anyone on this desk with a role can open it. Limit it to members to keep it among a few people."}
          </p>
        </div>
        <Button
          size="sm"
          variant={limited ? "outline" : "default"}
          disabled={Boolean(busy) || (!m.canManage && !limited)}
          title={!m.canManage && !limited ? "Only an editor can switch this on" : undefined}
          onClick={() => run("limit", () => command("members-set", { slug, ...(limited ? { off: true } : { on: true }) }))}
        >
          {busy === "limit" ? "Saving…" : limited ? "Open it to the whole desk" : "Limit to members"}
        </Button>
      </div>
      {limited && (
        <div className="space-y-1.5">
          <h3 className="text-xs font-medium">Members</h3>
          {m.members!.length === 0 ? (
            <Empty>No one is a member, so only editors and the desk owner can open it.</Empty>
          ) : (
            <ul className="divide-y rounded-md border" aria-label="Members">
              {m.members!.map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-2 px-3 py-1.5 text-sm">
                  <span>
                    {p.name} <span className="font-mono text-[11px] text-muted-foreground">{p.id}</span>
                  </span>
                  <Button size="icon-xs" variant="ghost" aria-label={`Remove ${p.name}`} disabled={Boolean(busy)} onClick={() => run("remove", () => command("members-set", { slug, remove: p.id }))}>
                    <X aria-hidden="true" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid gap-1 text-xs text-muted-foreground">
              Add a member
              <NativeSelect size="sm" value={adding} onChange={(event) => setAdding(event.target.value)} disabled={candidates.length === 0}>
                <option value="">{candidates.length ? "Choose a person" : "No one else to add"}</option>
                {candidates.map((p) => (
                  <NativeSelectOption key={p.id} value={p.id}>
                    {p.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </label>
            <Button size="sm" variant="outline" disabled={!adding || Boolean(busy)} onClick={async () => (await run("add", () => command("members-set", { slug, add: adding }))) && setAdding("")}>
              Add
            </Button>
          </div>
        </div>
      )}
      <div className="space-y-1">
        <h3 className="flex items-center gap-1.5 text-xs font-medium">
          <Eye className="size-3.5" aria-hidden="true" /> Here now
        </h3>
        {m.here === null ? (
          <Small>The server cannot tell who has this notebook open.</Small>
        ) : m.here.length === 0 ? (
          <Small>No one else has it open right now.</Small>
        ) : (
          <p className="text-sm">{m.here.join(", ")}</p>
        )}
      </div>
    </div>
  );
}
