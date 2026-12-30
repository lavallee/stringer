// The reading trail: which source, claim, question or passage is open, and what it was
// opened from. It lives in the address as repeated `read=<kind>:<id>` parameters (and `pin`
// for a pinned passage), so a shared link restores each enclosing reader and Back closes
// them one at a time.
//
// The workbench's addresses are hash routes: `#nb/<slug>/<screen>[/<id>]?<params>`. The
// first version used the query string (`?nb=…&view=…&q=…&read=…`); people saved those links
// and notebook notes carry passage links in that form, so `fromLegacy` translates one into
// the other and `localPassage` understands both.

export type TargetKind = "claim" | "source" | "decision" | "question" | "page" | "passage" | "extract";
export type Target = { kind: TargetKind | "unavailable"; id: string; pin?: string };

const kinds = new Set<string>(["claim", "source", "decision", "question", "page", "passage", "extract"]);

export function readTrail(query: URLSearchParams): Target[] {
  const trail: Target[] = query.getAll("read").map((value) => {
    const split = value.indexOf(":");
    const kind = value.slice(0, split),
      id = value.slice(split + 1);
    return split > 0 && kinds.has(kind) && id ? { kind: kind as TargetKind, id } : { kind: "unavailable", id: value };
  });
  const leaf = trail.at(-1);
  if (leaf?.kind === "passage" && query.has("pin")) leaf.pin = query.get("pin")!;
  return trail;
}

/** Write the trail into an address's parameters: a URL's query, or a hash route's parameters. */
export function writeTrail(into: URL | URLSearchParams, trail: Target[]): void {
  const params = into instanceof URLSearchParams ? into : into.searchParams;
  params.delete("read");
  params.delete("pin");
  for (const target of trail) params.append("read", target.kind === "unavailable" ? target.id : target.kind + ":" + target.id);
  const leaf = trail.at(-1);
  if (leaf?.kind === "passage" && leaf.pin !== undefined) params.set("pin", leaf.pin);
}

export function parseExtract(id: string): { source: string; start: number; end: number; digest: string } | null {
  const match = /^([A-Z]+\d+)@(\d+)-(\d+)\.([0-9a-f]{64})$/.exec(id);
  if (!match) return null;
  const start = Number(match[2]),
    end = Number(match[3]);
  return Number.isSafeInteger(end) && start < end ? { source: match[1], start, end, digest: match[4] } : null;
}

export async function digestText(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** A hash route's parts: `#nb/a/claims?x=1` -> `{path: "nb/a/claims", params}`. */
export function hashParts(hash: string): { path: string; params: URLSearchParams } {
  const raw = hash.replace(/^#\/?/, "");
  const at = raw.indexOf("?");
  return at < 0 ? { path: raw, params: new URLSearchParams() } : { path: raw.slice(0, at), params: new URLSearchParams(raw.slice(at + 1)) };
}

// URLSearchParams rewrites literal colons, spaces and Unicode when adding a reader.
// Compare canonical addresses so a pasted link can return through its original history.
export function readerAddress(address: string): string {
  const url = new URL(address);
  url.search = url.searchParams.toString();
  if (url.hash.includes("?")) {
    const { path, params } = hashParts(url.hash);
    url.hash = path + "?" + params.toString();
  }
  return url.href;
}

/** Which notebook an address is in, and its parameters, in either form. */
function workbenchAddress(url: URL): { slug: string; params: URLSearchParams } | null {
  if (url.hash.startsWith("#nb/")) {
    const { path, params } = hashParts(url.hash);
    const slug = decodeURIComponent(path.split("/")[1] ?? "");
    return slug ? { slug, params } : null;
  }
  const slug = url.searchParams.get("nb");
  return slug ? { slug, params: url.searchParams } : null;
}

// A quotation pasted into another note should return to the note being read.
export function localPassage(href: string | undefined, readingAt: string): Target | null {
  if (!href) return null;
  try {
    const current = new URL(readingAt);
    const link = new URL(href, current);
    if (link.origin !== current.origin || link.pathname !== current.pathname) return null;
    const here = workbenchAddress(current),
      there = workbenchAddress(link);
    if (!here || !there || here.slug !== there.slug) return null;
    const target = readTrail(there.params).at(-1);
    if (target?.kind === "passage" && /^T\d+§[a-z0-9][a-z0-9-]*$/.test(target.id)) return target;
    if (target?.kind === "extract" && parseExtract(target.id)) return target;
  } catch {
    /* A non-workbench link keeps its ordinary browser behaviour. */
  }
  return null;
}

// --- the first version's addresses -----------------------------------------------------------

/** Old `?view=` values and the screen each now lives on. */
export const LEGACY_VIEWS: Record<string, string> = {
  standing: "overview",
  pursuit: "questions",
  answer: "questions",
  questions: "questions",
  evidence: "sources",
  claims: "claims",
  trail: "trail",
  visuals: "look",
  commission: "commission",
  audience: "audience",
  map: "map",
  outline: "outline",
  data: "datasets",
  publish: "publish",
};

/** Parameters that keep their meaning on the new screen, renamed where the name changed. */
const CARRIED: [string, string][] = [
  ["note", "note"],
  ["assignment", "assignment"],
  ["cites", "cites"],
  ["review", "review"],
  ["sourceFilter", "filter"],
  ["sourceSearch", "search"],
  ["sourceSort", "sort"],
  ["sourcePage", "page"],
];

/**
 * Translate a first-version address (its query string) to the hash route that shows the same
 * thing, or null when the query is not one. The reading trail and a passage's pin carry over
 * unchanged. The old board view becomes the desk's runs, filtered to the notebook; the old
 * members view becomes settings.
 */
export function fromLegacy(search: string): string | null {
  const query = new URLSearchParams(search);
  const slug = query.get("nb");
  if (!slug) return null;
  const view = query.get("view") ?? "standing";
  if (view === "board") return "#runs?" + new URLSearchParams({ nb: slug }).toString();
  if (view === "people") return "#settings?" + new URLSearchParams({ nb: slug }).toString();
  const screen = LEGACY_VIEWS[view] ?? "overview";
  const parts = ["nb", encodeURIComponent(slug), screen];
  const question = query.get("q");
  if (question && screen === "questions") parts.push(encodeURIComponent(question));
  const params = new URLSearchParams();
  for (const [from, to] of CARRIED) for (const value of query.getAll(from)) params.append(to, value);
  if (question && screen !== "questions") params.set("q", question);
  writeTrail(params, readTrail(query));
  const rest = params.toString();
  return "#" + parts.join("/") + (rest ? "?" + rest : "");
}
