// Receipt schemas grow over time. Missing historical fields cannot establish a change.

/* eslint-disable @typescript-eslint/no-explicit-any */
const extended = new Set(["corroboration", "verification", "citations", "method", "base", "vintage", "caveats"]);

function canonical(value: any): any {
  if (Array.isArray(value)) return value.map(canonical);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.keys(value)
      .sort()
      .map((key) => [key, canonical(value[key])]),
  );
}

export function compareReceipts(before: Record<string, any> | null | undefined, after: Record<string, any> | null | undefined, ids: string[]) {
  const groups: { different: string[]; partial: string[]; same: string[] } = { different: [], partial: [], same: [] };
  for (const id of ids) {
    const a = before?.[id],
      b = after?.[id];
    if (!before || !after) {
      groups.partial.push(id);
      continue;
    }
    if (!a || !b) {
      groups.different.push(id);
      continue;
    }
    let differs = false,
      partial = false;
    for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) {
      if (extended.has(key) && (!(key in a) || !(key in b))) partial = true;
      else if (JSON.stringify(canonical(a[key])) !== JSON.stringify(canonical(b[key]))) differs = true;
    }
    groups[differs ? "different" : partial ? "partial" : "same"].push(id);
  }
  return groups;
}
