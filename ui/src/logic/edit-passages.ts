// A replacement is a deletion and insertion at the same position. Group both
// parts while keeping the untouched context outside the changed words.

export type DiffPart = { value: string; added?: boolean; removed?: boolean };
export type EditPassage = { refs: string[]; figures: boolean; before: string; after: string; leading: boolean; trailing: boolean; removed: string; added: string };

function changedTokens(before: string, words: string, after: string, pattern: RegExp): string[] {
  if (!words) return [];
  const start = before.length,
    end = start + words.length;
  return [...(before + words + after).matchAll(pattern)].filter((m) => m.index! < end && m.index! + m[0].length > start).map((m) => m[0]);
}

export function editPassages(parts: DiffPart[], known: Set<string> = new Set()): EditPassage[] {
  const result: EditPassage[] = [];
  let i = 0;
  while (i < parts.length) {
    if (!parts[i].added && !parts[i].removed) {
      i++;
      continue;
    }
    const before = parts[i - 1]?.value ?? "";
    let removed = "",
      added = "";
    while (i < parts.length && (parts[i].added || parts[i].removed)) {
      if (parts[i].added) added += parts[i].value;
      else removed += parts[i].value;
      i++;
    }
    const after = parts[i]?.value ?? "";
    const refs = new Set<string>();
    let figures = false;
    for (const words of [removed, added]) {
      for (const id of changedTokens(before.slice(-96), words, after.slice(0, 96), /\b[A-Z]{1,2}\d+(?:§[a-z0-9-]+)?\b/g)) {
        if (known.has(id.split("§")[0])) refs.add(id);
      }
      if (changedTokens(before.slice(-96), words, after.slice(0, 96), /(?<![\p{L}\p{N}_])[+-]?\d+(?:[.,]\d+)*(?:%|‰)?(?![\p{L}\p{N}_])/gu).length) figures = true;
    }
    result.push({ refs: [...refs], figures, before: before.slice(-96), after: after.slice(0, 96), leading: before.length > 96, trailing: after.length > 96, removed, added });
  }
  return result;
}
