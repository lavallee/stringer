type Note = { text?: string; date?: string; sources?: string[] };

/** An ID query checks the recorded source list. Free text also searches the held source titles. */
export function matchesNote(note: Note, query: string, sources: Map<string, { title?: string }>): boolean {
  const term = query.trim().toLowerCase();
  if (!term) return true;
  const ids = note.sources ?? [];
  if (/^[a-z]+\d+$/.test(term)) return ids.some((id) => id.toLowerCase() === term);
  return [note.text, note.date, ...ids.map((id) => sources.get(id)?.title)].some((value) => value?.toLowerCase().includes(term));
}

/** Repeated references within one note count once. Frequency describes use, not evidentiary weight. */
export function noteCitations(notes: Note[]): [string, number][] {
  const counts = new Map<string, number>();
  for (const note of notes) {
    for (const id of new Set(note.sources ?? [])) counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "en", { numeric: true }));
}
