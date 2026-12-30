// People. In the desk's own sign-in mode an editor sees the roster with roles, adds a person
// (their sign-in link is shown once), issues a new link, revokes, and changes roles. Behind a
// sign-in system the roster is read-only: people are managed there.
import { useState } from "react";
import { KeyRound, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ConfirmDialog, CopyLine, Empty, ErrorBanner, Loading, Section, Small, day } from "@/components/shell";
import { useIsMobile } from "@/hooks/use-mobile";
import { command, useResource } from "@/lib/transport";
import { By } from "@/workbench/evidence";
import { Field, Input, useAct } from "@/screens/forms/parts";
import { ROLE_HELP, ROLE_WORDS, rolesWords, sameRoles, type Person, type Roster } from "./logic";

const ROLES = ["reporter", "editor"] as const;

function RoleBoxes({ value, onChange, idPrefix, disabled }: { value: string[]; onChange: (roles: string[]) => void; idPrefix: string; disabled?: boolean }) {
  return (
    <fieldset className="flex flex-wrap gap-x-3 gap-y-1" disabled={disabled}>
      <legend className="sr-only">Roles</legend>
      {ROLES.map((r) => (
        <label key={r} className="flex items-center gap-1.5 text-xs" title={ROLE_HELP[r]}>
          <input
            id={`${idPrefix}-${r}`}
            type="checkbox"
            className="size-3.5 accent-foreground"
            checked={value.includes(r)}
            onChange={(event) => onChange(event.target.checked ? [...value, r] : value.filter((x) => x !== r))}
          />
          {ROLE_WORDS[r]}
        </label>
      ))}
    </fieldset>
  );
}

export function People({ you }: { you: { id: string; roles: string[] } | null }) {
  const isEditor = Boolean(you?.roles.includes("editor"));
  const roster = useResource<Roster>(isEditor ? "/api/people" : null);
  const [issued, setIssued] = useState<{ name: string; link: string; fresh: boolean } | null>(null);
  const mobile = useIsMobile();
  if (!isEditor)
    return (
      <Section title="People" description="Who can sign in to this desk, and with which roles.">
        <Small>Only an editor sees and manages the people on this desk. Ask one if you need a role or a new sign-in link.</Small>
      </Section>
    );
  if (!roster.data) return roster.loading ? <Loading what="the people on this desk" /> : <ErrorBanner message={roster.error} onRetry={roster.refetch} />;
  const r = roster.data;
  return (
    <Section title="People" description={r.readOnly ? undefined : "Everyone who can sign in here, and what each can do. A person with no role can read but not change anything."}>
      <div className="space-y-4">
        <ErrorBanner message={roster.error} onRetry={roster.refetch} />
        {r.problem && <ErrorBanner message={r.problem} />}
        {r.readOnly ? (
          <p role="note" className="max-w-prose text-sm leading-relaxed">
            People are managed by the sign-in system, not here. {r.basis ?? "Roles come from the groups it puts each person in."} To add someone, remove someone or change a role, change their groups
            there.
          </p>
        ) : (
          <>
            {issued && <Link issued={issued} dismiss={() => setIssued(null)} />}
            <AddPerson onAdded={(name, link) => setIssued({ name, link, fresh: true })} />
          </>
        )}
        {r.people.length === 0 ? (
          <Empty>No one but you is on this desk yet. Add the first person above and send them their link.</Empty>
        ) : (
          <>
            {!mobile && (
              <div>
                <Table className="table-fixed">
                  <caption className="sr-only">People on this desk</caption>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Person</TableHead>
                      <TableHead className="w-60">Roles</TableHead>
                      <TableHead className="w-44">{r.readOnly ? "Last seen" : "Added"}</TableHead>
                      {!r.readOnly && (
                        <TableHead className="w-56">
                          <span className="sr-only">Actions</span>
                        </TableHead>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {r.people.map((p) => (
                      <Person key={p.id} p={p} readOnly={r.readOnly} you={you?.id} onLink={(link) => setIssued({ name: p.name, link, fresh: false })} />
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            {mobile && (
              <ul className="divide-y" aria-label="People on this desk">
                {r.people.map((p) => (
                  <li key={p.id} className="py-3">
                    <PersonCard p={p} readOnly={r.readOnly} you={you?.id} onLink={(link) => setIssued({ name: p.name, link, fresh: false })} />
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </Section>
  );
}

function Link({ issued, dismiss }: { issued: { name: string; link: string; fresh: boolean }; dismiss: () => void }) {
  // Make the link absolute for copying: the server only knows its own path.
  const full = location.origin + location.pathname.replace(/\/$/, "") + "/" + issued.link.replace(/^\//, "");
  return (
    <div role="alert" className="space-y-2 rounded-md border-2 border-foreground/70 p-3">
      <p className="flex items-center gap-1.5 text-sm font-medium">
        <KeyRound className="size-4" aria-hidden="true" /> {issued.fresh ? `${issued.name} can now sign in` : `A new sign-in link for ${issued.name}`}
      </p>
      <CopyLine value={full} label={`Copy ${issued.name}'s sign-in link`} />
      <p className="max-w-prose text-xs leading-relaxed">
        <span className="font-medium">This link signs in as {issued.name}.</span> Anyone who opens it is {issued.name}, with their roles, until it is replaced. It is shown only now: the server keeps
        no copy and cannot show it again. Send it to {issued.name} privately. If it gets out, issue a new link: that stops this one.
      </p>
      <Button size="xs" variant="outline" onClick={dismiss}>
        I have copied it
      </Button>
    </div>
  );
}

function AddPerson({ onAdded }: { onAdded: (name: string, link: string) => void }) {
  const [name, setName] = useState("");
  const [roles, setRoles] = useState<string[]>(["reporter"]);
  const { busy, error, run } = useAct();
  return (
    <form
      className="space-y-2 rounded-md border bg-muted/30 p-3"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!name.trim()) return;
        const out = await run("add", () => command("person-add", { name, roles }));
        if (!out) return;
        onAdded(String((out.person as Person).name), String(out.link));
        setName("");
        setRoles(["reporter"]);
      }}
    >
      <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
        <Field label="Add a person" className="min-w-0 basis-56">
          {(p) => <Input {...p} value={name} onChange={(event) => setName(event.target.value)} placeholder="Their name" />}
        </Field>
        <div className="grid gap-1">
          <span className="text-xs font-medium">Roles</span>
          <div className="flex h-8 items-center">
            <RoleBoxes value={roles} onChange={setRoles} idPrefix="new-person" />
          </div>
        </div>
        <Button type="submit" size="sm" disabled={!name.trim() || Boolean(busy)}>
          <UserPlus aria-hidden="true" /> {busy ? "Adding…" : "Add and get their link"}
        </Button>
      </div>
      <Small>Adding someone makes a sign-in link for them. You will see it once.</Small>
      <ErrorBanner message={error} />
    </form>
  );
}

function usePerson(p: Person, onLink: (link: string) => void) {
  const [roles, setRoles] = useState<string[]>(p.roles ?? []);
  const [revoke, setRevoke] = useState(false);
  const { busy, error, run } = useAct();
  const dirty = !sameRoles(roles, p.roles);
  return {
    roles,
    setRoles,
    revoke,
    setRevoke,
    busy,
    error,
    dirty,
    save: () => run("roles", () => command("person-roles", { id: p.id, roles })),
    reissue: async () => {
      const out = await run("link", () => command("person-reissue", { id: p.id }));
      if (out) onLink(String(out.link));
    },
    doRevoke: async () => {
      await command("person-revoke", { id: p.id });
    },
  };
}

function Actions({ p, st, you }: { p: Person; st: ReturnType<typeof usePerson>; you?: string }) {
  if (p.owner) return <span className="text-xs text-muted-foreground">The desk owner. Their access is not managed here.</span>;
  const revoked = Boolean(p.revoked_at);
  return (
    <div className="flex flex-wrap gap-1.5">
      {st.dirty && !revoked && (
        <Button size="xs" disabled={Boolean(st.busy)} onClick={st.save}>
          {st.busy === "roles" ? "Saving…" : "Save roles"}
        </Button>
      )}
      <Button size="xs" variant="outline" disabled={Boolean(st.busy)} onClick={st.reissue} title="Stops their old link and gives a new one">
        {st.busy === "link" ? "Making…" : "New link"}
      </Button>
      {!revoked && (
        <Button size="xs" variant="ghost" disabled={Boolean(st.busy) || p.id === you} onClick={() => st.setRevoke(true)} title={p.id === you ? "You cannot revoke yourself" : undefined}>
          Revoke
        </Button>
      )}
      <ConfirmDialog
        open={st.revoke}
        onOpenChange={st.setRevoke}
        title={`Revoke ${p.name}?`}
        consequence={<>{p.name}'s link and every session they have open stop working at once. Their history in the notebooks stays. A new link would let them back in.</>}
        confirmLabel="Revoke"
        onConfirm={st.doRevoke}
      />
    </div>
  );
}

function Person({ p, readOnly, you, onLink }: { p: Person; readOnly: boolean; you?: string; onLink: (link: string) => void }) {
  const st = usePerson(p, onLink);
  const revoked = Boolean(p.revoked_at);
  return (
    <TableRow className="align-top">
      <TableCell className="py-2 whitespace-normal">
        <p className="text-sm font-medium">
          {p.name}
          {p.id === you && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(you)</span>}
          {revoked && <span className="ml-1.5 text-xs font-normal text-destructive">Revoked {day(p.revoked_at)}</span>}
        </p>
        <p className="font-mono text-[11px] text-muted-foreground">{p.id}</p>
        <ErrorBanner message={st.error} />
      </TableCell>
      <TableCell className="py-2 whitespace-normal">
        {readOnly || p.owner || revoked ? <span className="text-xs">{rolesWords(p.roles, p.owner)}</span> : <RoleBoxes value={st.roles} onChange={st.setRoles} idPrefix={`r-${p.id}`} />}
      </TableCell>
      <TableCell className="py-2 text-xs whitespace-normal text-muted-foreground">
        {readOnly ? (
          p.last_seen ? (
            day(p.last_seen)
          ) : (
            "Not seen yet"
          )
        ) : p.added_at ? (
          <>
            {day(p.added_at)}
            {p.added_by && (
              <div>
                by <By by={p.added_by} />
              </div>
            )}
          </>
        ) : (
          "—"
        )}
      </TableCell>
      {!readOnly && (
        <TableCell className="py-2 whitespace-normal">
          <Actions p={p} st={st} you={you} />
        </TableCell>
      )}
    </TableRow>
  );
}

function PersonCard({ p, readOnly, you, onLink }: { p: Person; readOnly: boolean; you?: string; onLink: (link: string) => void }) {
  const st = usePerson(p, onLink);
  const revoked = Boolean(p.revoked_at);
  return (
    <div className="space-y-1.5">
      <p className="text-sm font-medium">
        {p.name}
        {p.id === you && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(you)</span>}
        {revoked && <span className="ml-1.5 text-xs font-normal text-destructive">Revoked {day(p.revoked_at)}</span>}
      </p>
      {readOnly || p.owner || revoked ? <p className="text-xs">{rolesWords(p.roles, p.owner)}</p> : <RoleBoxes value={st.roles} onChange={st.setRoles} idPrefix={`m-${p.id}`} />}
      {!readOnly && <Actions p={p} st={st} you={you} />}
      <ErrorBanner message={st.error} />
    </div>
  );
}
