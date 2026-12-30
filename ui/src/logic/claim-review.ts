// What the reader needs from a claim's record. The server will carry these as flags per
// claim in the picture; until then the reader computes them here, as the first version did.

/* eslint-disable @typescript-eslint/no-explicit-any */

/** flip derives exposure from its recorded tests. Status remains the operator's ruling. */
export function adverseFinding(claim: { exposure?: string | null } | null | undefined): string | null {
  if (claim?.exposure === "misattributed") return "A recorded attribution test contradicts this claim.";
  if (claim?.exposure === "refuted") return "A recorded test refutes this claim.";
  return null;
}

/** Preserve both roles when a source is used in two ways and leave opaque older backlinks unspecified. */
export function sourceClaimRoles(source: { id: string; cited_by?: string[] }, claims: any[]): { evidence: string[]; subject: string[]; other: string[] } {
  const roles = { evidence: [] as string[], subject: [] as string[], other: [] as string[] };
  const known = new Set<string>();
  for (const claim of claims) {
    for (const role of ["evidence", "subject"] as const) {
      const recorded = claim.citations?.some((c: any) => c.role === role && c.ref.split("§")[0] === source.id);
      const ids = role === "subject" ? claim.about : Array.isArray(claim.about) ? claim.sources : [];
      if (recorded || ids?.includes(source.id)) {
        roles[role].push(claim.id);
        known.add(claim.id);
      }
    }
  }
  roles.other = (source.cited_by ?? []).filter((id) => !known.has(id));
  return roles;
}

export function corroborationLabel(count: number | null | undefined, subjects: string[] = [], evidence: string[] = []): string {
  if (typeof count === "number") return count + " independent " + (count === 1 ? "source" : "sources");
  if (count === null && subjects.length && !evidence.length) return "Subject-only attribution · independent count inapplicable";
  return "Independent count unavailable";
}

/** Follow the cited claims one step. A subject source may also be evidence on a different claim. */
export function answerSourceLinks(ids: string[], claims: any[], sources: any[]) {
  const byId = new Map(sources.map((s) => [s.id, s]));
  const direct = sources.filter((s) => ids.includes(s.id));
  const linked = new Map<string, { id: string; source: any; evidence: string[]; subject: string[] }>();
  const record = (sid: string, role: "evidence" | "subject", claim: any) => {
    if (!linked.has(sid)) linked.set(sid, { id: sid, source: byId.get(sid), evidence: [], subject: [] });
    linked.get(sid)![role].push(claim.id);
  };
  for (const claim of claims) {
    for (const id of new Set<string>(claim.sources ?? [])) record(id, "evidence", claim);
    for (const id of new Set<string>(claim.about ?? [])) record(id, "subject", claim);
  }
  const all = new Set([...direct.map((s) => s.id), ...linked.keys()]);
  return { direct, linked: [...linked.values()], sources: sources.filter((s) => all.has(s.id)), missing: [...linked.keys()].filter((id) => !byId.has(id)) };
}
