// Link notebook references after parsing Markdown. Existing links, code and images
// retain their original content, including literal IDs in a verbatim quotation.
// A remark plugin: references become links to `#ref-<id>`, which the Prose part
// turns into reference chips.

type MdNode = { type: string; value?: string; url?: string; children?: MdNode[] };

const ID = String.raw`[A-Z]+\d+(?:§[a-z0-9][a-z0-9-]*)?`;
// A bracketed citation, the notebook's own form: `[C3]`, `[T1§label]`, `[A4, T1§a; C2, disputed]`.
// Or a bare id standing alone between spaces or punctuation.
const PATTERN = new RegExp(String.raw`\[(${ID}(?:\s*[,;][^\]\n]*)?)\]|(^|[\s(,;/])(${ID})(?=[\s),.;:/]|$)`, "g");
const YEAR_AFTER = /^(?:\s+\d{4}(?!\d)|\s*\/\s*\d{2,4}(?!\d))/;
const QUARTER_YEAR_AFTER = /^(?:\s*['’]\d{2}(?!\d)|\s+FY\s?\d{2,4}(?!\d))/;
const FISCAL_BEFORE = /\bFY\s?(?:\d{2,4}\s*)?[\s/]*$/;

/**
 * Whether a bare id at [start, end) in `text` is a reference and not a date or a fiscal period:
 * "Q2 2024", "Q3 '24", "FY Q1", "C3 2024" and "Q2/2024" are not.
 */
export function bareReference(text: string, start: number, end: number): boolean {
  const id = text.slice(start, end);
  const after = text.slice(end);
  if (YEAR_AFTER.test(after)) return false;
  if (/^Q[1-4]$/.test(id) && (QUARTER_YEAR_AFTER.test(after) || FISCAL_BEFORE.test(text.slice(0, start)))) return false;
  return true;
}

type Found = { start: number; end: number; refs: { id: string; at: number }[]; bracketed: boolean };

/** Every reference in a run of plain text: bracketed groups always, bare ids when `known` holds them and they cannot be read as something else. */
export function findReferences(value: string, known: (id: string) => boolean): Found[] {
  const found: Found[] = [];
  for (const match of value.matchAll(PATTERN)) {
    if (match[1]) {
      const at = match.index! + 1;
      const refs: Found["refs"] = [];
      for (const token of match[1].matchAll(new RegExp(String.raw`\b${ID}\b`, "g"))) {
        // The group's first id is a citation by its place; later words that look like ids
        // ("[C3, the Q2 2024 report]") are read like bare ones.
        const begin = at + token.index!;
        if (refs.length === 0 || bareReference(value, begin, begin + token[0].length)) refs.push({ id: token[0], at: token.index! });
      }
      found.push({ start: match.index!, end: match.index! + match[0].length, refs, bracketed: true });
    } else {
      const start = match.index! + match[2].length;
      const end = start + match[3].length;
      if (!known(match[3].split("§")[0]) || !bareReference(value, start, end)) continue;
      found.push({ start, end, refs: [{ id: match[3], at: 0 }], bracketed: false });
    }
  }
  return found;
}

export function notebookRefs({ known }: { known: (id: string) => boolean }) {
  const textNode = (value: string): MdNode => ({ type: "text", value });
  const reference = (id: string): MdNode => ({ type: "link", url: "#ref-" + id, children: [textNode(id)] });
  function links(value: string): MdNode[] {
    const nodes: MdNode[] = [];
    let offset = 0;
    for (const hit of findReferences(value, known)) {
      if (hit.start > offset) nodes.push(textNode(value.slice(offset, hit.start)));
      if (hit.bracketed) {
        // The brackets are dropped: the chips stand for them.
        const label = value.slice(hit.start + 1, hit.end - 1);
        let cursor = 0;
        for (const ref of hit.refs) {
          if (ref.at > cursor) nodes.push(textNode(label.slice(cursor, ref.at)));
          nodes.push(reference(ref.id));
          cursor = ref.at + ref.id.length;
        }
        if (cursor < label.length) nodes.push(textNode(label.slice(cursor)));
      } else nodes.push(reference(hit.refs[0].id));
      offset = hit.end;
    }
    if (offset < value.length) nodes.push(textNode(value.slice(offset)));
    return nodes;
  }
  function visit(node: MdNode) {
    if (!node.children || ["link", "linkReference", "image", "imageReference", "definition"].includes(node.type)) return;
    node.children = node.children.flatMap((child) => {
      if (child.type === "text") return links(child.value ?? "");
      visit(child);
      return [child];
    });
  }
  return visit;
}

export function quotedMarkdown(text: string): string {
  // Fences keep a copied heading, link or example from becoming an instruction
  // to the Markdown renderer. A longer fence preserves literal tildes as well.
  let longest = 2;
  for (const match of text.matchAll(/~+/g)) longest = Math.max(longest, match[0].length);
  const fence = "~".repeat(longest + 1);
  return [fence + " quotation", ...text.split(/\r?\n/), fence].map((line) => "> " + line).join("\n");
}

/** Read the reporter's prose, excluding the literal payload in a copied quotation. */
export function citedProse(text: string): string {
  const kept: string[] = [];
  let fence: { depth: number; delimiter: string } | null = null;
  for (const line of text.split(/\r?\n/)) {
    const prefix = line.match(/^(?: {0,3}>[ \t]?)*/)![0];
    const depth = prefix.split(">").length - 1;
    const content = line.slice(prefix.length);
    if (fence && depth < fence.depth) fence = null;
    const marker = content.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
    if (fence) {
      if (depth === fence.depth && marker?.[1].startsWith(fence.delimiter) && !marker[2].trim()) fence = null;
      continue;
    }
    if (marker) {
      fence = { depth, delimiter: marker[1] };
      continue;
    }
    kept.push(content);
  }
  return kept
    .join("\n")
    .replace(/(?<!`)(`+)(?!`)[^\n]*?(?<!`)\1(?!`)/g, " ")
    .replace(/\]\((?:<[^>\n]*>|(?:[^()\n]|\([^()\n]*\))*)\)/g, "]")
    .replace(/https?:\/\/[^\s<>]+/g, " ");
}
