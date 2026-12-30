// Settings' reading of the server: the roles check, the roster, a notebook's members. No colour
// is chosen here; each state is a word and a shape.

export type RoleState = { id: string; state: string; detail?: string; fix?: string; title?: string; purpose?: string; without?: string; required?: boolean };
export type RolesRead = { checkedAt: string | null; states: RoleState[] | null; checking: boolean };

export type Person = {
  id: string;
  name: string;
  roles: string[] | null;
  owner?: boolean;
  added_by?: string;
  added_at?: string;
  issued_at?: string;
  revoked_at?: string;
  last_seen?: string | null;
  notebooks?: string[];
};
export type Roster = { mode: "local" | "proxy"; readOnly: boolean; problem?: string | null; managedBy?: string; basis?: string; people: Person[] };

export type Members = { members: { id: string; name: string }[] | null; here: string[] | null; problem?: string | null; canManage: boolean; people: { id: string; name: string }[] };

export const ROLE_WORDS: Record<string, string> = {
  reporter: "Reporter",
  editor: "Editor",
};
export const ROLE_HELP: Record<string, string> = {
  reporter: "Can rule on evidence, answer questions and add to a notebook.",
  editor: "Everything a reporter can, plus commissioning, signing off and managing people.",
};

/** One word for a capability's state, whether it is a problem, and what that means. */
export function describeState(s: RoleState): { word: string; kind: "ready" | "problem" | "absent" } {
  if (s.state === "ready") return { word: "Ready", kind: "ready" };
  if (s.state === "broken") return { word: "Not working", kind: "problem" };
  if (s.state === "missing") return { word: s.required ? "Missing, and needed" : "Not set up", kind: s.required ? "problem" : "absent" };
  if (s.state === "optional-missing") return { word: "Not set up", kind: "absent" };
  return { word: s.state.replace(/-/g, " "), kind: "absent" };
}

/** Required things first, then problems, then what is not set up, then what is ready. */
export function sortStates(states: RoleState[]): RoleState[] {
  const rank = (s: RoleState) => (describeState(s).kind === "problem" ? 0 : describeState(s).kind === "absent" ? 1 : 2);
  return [...states].sort((a, b) => rank(a) - rank(b) || Number(Boolean(b.required)) - Number(Boolean(a.required)));
}

export function sameRoles(a: string[] | null, b: string[] | null): boolean {
  const x = [...(a ?? [])].sort().join(",");
  const y = [...(b ?? [])].sort().join(",");
  return x === y;
}

export function rolesWords(roles: string[] | null | undefined, owner?: boolean): string {
  if (owner) return "Desk owner";
  if (!roles) return "Set by the sign-in system";
  if (!roles.length) return "Reading only";
  return roles.map((r) => ROLE_WORDS[r] ?? r).join(" and ");
}

/** The fragment's token, if the address carries one: `#token=<secret>` (alone or among other parts). */
export function tokenFromHash(hash: string): string | null {
  const body = hash.replace(/^#\/?/, "");
  const [first] = body.split("?");
  for (const part of first.split("&")) {
    if (part.startsWith("token=")) {
      try {
        return decodeURIComponent(part.slice(6)) || null;
      } catch {
        return part.slice(6) || null;
      }
    }
  }
  return null;
}

/** The address with the token taken out, for a replaceState: the desk, which is where a person lands. */
export function withoutToken(location: { pathname: string; search: string }): string {
  return location.pathname + location.search + "#desk";
}
