// Settings: what this desk can do (and how to fix what is missing), the people who can sign in,
// a notebook's members, and you. In the desk's own sign-in mode an editor manages people here;
// behind a sign-in system the roster is read-only and says who manages it.
//
// Reads: `GET /api/desk` (the person, `features.people.auth`), `GET /api/roles`,
// `GET /api/people`, `GET /api/nb/{slug}/people`.
// Commands: roles-check, person-add, person-reissue, person-revoke, person-roles, members-set;
// `POST /api/signout`.
import { useState } from "react";
import { LogOut } from "lucide-react";
import { APP } from "@/app.config";
import { Button } from "@/components/ui/button";
import { ErrorBanner, Loading, Section, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { useDesk } from "@/screens/forms/desk";
import { Capabilities } from "@/screens/settings/capabilities";
import { rolesWords } from "@/screens/settings/logic";
import { NotebookMembers } from "@/screens/settings/members";
import { People } from "@/screens/settings/people";

export function SettingsScreen({ route }: { route: Route }) {
  const { desk, person, loading, error, refetch, auth } = useDesk();
  const nb = route.params.get("nb");
  if (!desk) return loading ? <Loading what="settings" /> : <ErrorBanner message={error} onRetry={refetch} />;
  return (
    <div className="space-y-4">
      <ErrorBanner message={error} onRetry={refetch} />
      <Capabilities />
      <People you={person ? { id: person.id, roles: person.roles } : null} />
      <NotebookMembers slug={nb} />
      <You person={person} actor={desk.actor} auth={auth} />
    </div>
  );
}

function You({ person, actor, auth }: { person: { id: string; name: string; roles: string[]; owner: boolean } | null; actor: string; auth: string | null }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Only the desk's own sign-in has a session to end. A sign-in system or the development identity does not.
  const own = auth === "links" || auth === "local";
  return (
    <Section title="You" description="Who the desk thinks you are. Everything you change is recorded under this name.">
      <div className="space-y-3">
        <dl className="grid max-w-md grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-muted-foreground">Name</dt>
          <dd>{person?.name ?? actor.replace(/^human:/, "")}</dd>
          <dt className="text-muted-foreground">Recorded as</dt>
          <dd className="font-mono text-xs">{actor}</dd>
          <dt className="text-muted-foreground">Roles</dt>
          <dd>{rolesWords(person?.roles ?? [], person?.owner)}</dd>
        </dl>
        {own ? (
          <div className="space-y-1.5">
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                setError("");
                try {
                  const response = await fetch("/api/signout", { method: "POST", credentials: "same-origin", headers: { "X-Requested-With": `${APP.id}-admin` } });
                  if (!response.ok) throw new Error(`The server answered ${response.status}.`);
                  location.hash = "#desk";
                  location.reload();
                } catch (reason) {
                  setError(reason instanceof Error ? reason.message : "Signing out did not work.");
                  setBusy(false);
                }
              }}
            >
              <LogOut aria-hidden="true" /> {busy ? "Signing out…" : "Sign out"}
            </Button>
            <Small>Ends this browser's session. You sign in again with your link.</Small>
          </div>
        ) : (
          <Small>
            {auth === "dev"
              ? "This desk is running in development mode: everyone is the same development person and there is no sign-in."
              : "You are signed in by the sign-in system in front of this desk. Sign out there."}
          </Small>
        )}
        <ErrorBanner message={error} />
      </div>
    </Section>
  );
}
