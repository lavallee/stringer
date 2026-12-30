// Notebook prose as React elements: GitHub-flavoured Markdown parsed by micromark into a
// syntax tree (mdast), then rendered straight from that tree. This is what react-markdown did,
// without its second tree (hast) and the property tables that came with it, which were most of
// the Markdown stack's size in the single-file build. The output follows react-markdown's:
// raw HTML is shown as text, never rendered; a link or image address is kept only when it is
// relative or uses http(s), mailto, irc(s) or xmpp; tight list items are not wrapped in
// paragraphs; task items get a disabled checkbox; table cells keep their alignment.
import React from "react";
import { fromMarkdown } from "mdast-util-from-markdown";
import { gfmFromMarkdown } from "mdast-util-gfm";
import { gfm } from "micromark-extension-gfm";
import { normalizeUri } from "micromark-util-sanitize-uri";

/** An mdast node, as loosely as the renderer needs it. */
export type MdNode = {
  type: string;
  value?: string;
  url?: string;
  title?: string | null;
  alt?: string | null;
  lang?: string | null;
  depth?: number;
  ordered?: boolean | null;
  start?: number | null;
  spread?: boolean | null;
  checked?: boolean | null;
  align?: (string | null)[] | null;
  identifier?: string;
  label?: string | null;
  referenceType?: string;
  children?: MdNode[];
};

export type LinkProps = { href?: string; title?: string; children?: React.ReactNode };
export type MarkdownOptions = {
  /** Changes made to the tree after parsing (the reference chips are one). */
  transforms?: ((tree: MdNode) => void)[];
  /** A link's element; the default is a plain <a>. */
  link?: React.ComponentType<LinkProps>;
};

const SAFE = /^(https?|ircs?|mailto|xmpp)$/i;

/** react-markdown's default address rule: relative, or one of the safe protocols; else empty. */
export function safeUrl(raw: string): string {
  const url = normalizeUri(raw);
  const colon = url.indexOf(":");
  const question = url.indexOf("?");
  const hash = url.indexOf("#");
  const slash = url.indexOf("/");
  if (colon < 0 || (slash > -1 && colon > slash) || (question > -1 && colon > question) || (hash > -1 && colon > hash) || SAFE.test(url.slice(0, colon))) return url;
  return "";
}

export function parseMarkdown(text: string): MdNode {
  return fromMarkdown(text, { extensions: [gfm()], mdastExtensions: [gfmFromMarkdown()] }) as unknown as MdNode;
}

type Context = { definitions: Map<string, MdNode>; footnotes: string[]; link: React.ComponentType<LinkProps> };

function collect(node: MdNode, into: Map<string, MdNode>) {
  if (node.type === "definition" && node.identifier && !into.has(node.identifier)) into.set(node.identifier, node);
  node.children?.forEach((child) => collect(child, into));
}

const PlainLink = ({ href, title, children }: LinkProps) => (
  <a href={href} title={title}>
    {children}
  </a>
);

function kids(node: MdNode, ctx: Context, tight = false): React.ReactNode[] {
  return (node.children ?? []).map((child, i) => render(child, ctx, i, tight));
}

function render(node: MdNode, ctx: Context, key: number, tight = false): React.ReactNode {
  const Link = ctx.link;
  switch (node.type) {
    case "text":
      return node.value;
    case "paragraph":
      return tight ? <React.Fragment key={key}>{kids(node, ctx)}</React.Fragment> : <p key={key}>{kids(node, ctx)}</p>;
    case "heading": {
      const Tag = `h${Math.min(Math.max(node.depth ?? 1, 1), 6)}` as "h1";
      return <Tag key={key}>{kids(node, ctx)}</Tag>;
    }
    case "thematicBreak":
      return <hr key={key} />;
    case "blockquote":
      return <blockquote key={key}>{kids(node, ctx)}</blockquote>;
    case "list": {
      const items = node.children ?? [];
      const loose = !!node.spread || items.some((item) => item.spread);
      const tasks = items.some((item) => typeof item.checked === "boolean");
      const children = items.map((item, i) => render(item, ctx, i, !loose));
      if (node.ordered) return <ol key={key} start={node.start != null && node.start !== 1 ? node.start : undefined} className={tasks ? "contains-task-list" : undefined}>{children}</ol>;
      return <ul key={key} className={tasks ? "contains-task-list" : undefined}>{children}</ul>;
    }
    case "listItem": {
      const task = typeof node.checked === "boolean";
      return (
        <li key={key} className={task ? "task-list-item" : undefined}>
          {task && <input type="checkbox" disabled checked={!!node.checked} readOnly />}
          {task && " "}
          {kids(node, ctx, tight)}
        </li>
      );
    }
    case "code":
      return (
        <pre key={key}>
          <code className={node.lang ? `language-${node.lang}` : undefined}>{node.value ? node.value + "\n" : ""}</code>
        </pre>
      );
    case "html":
      // Raw HTML is text here, as it was in react-markdown without a raw-HTML plugin.
      return node.value;
    case "inlineCode":
      return <code key={key}>{node.value}</code>;
    case "emphasis":
      return <em key={key}>{kids(node, ctx)}</em>;
    case "strong":
      return <strong key={key}>{kids(node, ctx)}</strong>;
    case "delete":
      return <del key={key}>{kids(node, ctx)}</del>;
    case "break":
      return <br key={key} />;
    case "link":
      return (
        <Link key={key} href={safeUrl(node.url ?? "")} title={node.title ?? undefined}>
          {kids(node, ctx)}
        </Link>
      );
    case "image":
      return <img key={key} src={safeUrl(node.url ?? "")} alt={node.alt ?? ""} title={node.title ?? undefined} />;
    case "linkReference":
    case "imageReference": {
      const def = node.identifier ? ctx.definitions.get(node.identifier) : undefined;
      if (!def) {
        const suffix = node.referenceType === "full" ? `[${node.label ?? ""}]` : node.referenceType === "collapsed" ? "[]" : "";
        return (
          <React.Fragment key={key}>
            {node.type === "imageReference" ? `![${node.alt ?? ""}]` : <>[{kids(node, ctx)}]</>}
            {suffix}
          </React.Fragment>
        );
      }
      if (node.type === "imageReference") return <img key={key} src={safeUrl(def.url ?? "")} alt={node.alt ?? ""} title={def.title ?? undefined} />;
      return (
        <Link key={key} href={safeUrl(def.url ?? "")} title={def.title ?? undefined}>
          {kids(node, ctx)}
        </Link>
      );
    }
    case "table": {
      const [head, ...body] = node.children ?? [];
      const align = node.align ?? [];
      const row = (r: MdNode, i: number, Cell: "th" | "td") => (
        <tr key={i}>
          {(r.children ?? []).map((cell, j) => (
            <Cell key={j} style={align[j] ? { textAlign: align[j] as "left" } : undefined}>
              {kids(cell, ctx)}
            </Cell>
          ))}
        </tr>
      );
      return (
        <table key={key}>
          {head && <thead>{row(head, 0, "th")}</thead>}
          {body.length > 0 && <tbody>{body.map((r, i) => row(r, i, "td"))}</tbody>}
        </table>
      );
    }
    case "footnoteReference": {
      const id = node.identifier ?? "";
      if (!ctx.footnotes.includes(id)) ctx.footnotes.push(id);
      const n = ctx.footnotes.indexOf(id) + 1;
      return (
        <sup key={key}>
          <a href={`#user-content-fn-${id}`} id={`user-content-fnref-${id}`} data-footnote-ref="true">
            {n}
          </a>
        </sup>
      );
    }
    case "definition":
    case "footnoteDefinition":
    case "yaml":
      return null;
    default:
      return node.children ? <React.Fragment key={key}>{kids(node, ctx)}</React.Fragment> : (node.value ?? null);
  }
}

/** Render Markdown text as React elements. */
export function markdown(text: string, { transforms = [], link = PlainLink }: MarkdownOptions = {}): React.ReactNode {
  const tree = parseMarkdown(text);
  for (const transform of transforms) transform(tree);
  const definitions = new Map<string, MdNode>();
  const notes = new Map<string, MdNode>();
  collect(tree, definitions);
  (function find(node: MdNode) {
    if (node.type === "footnoteDefinition" && node.identifier) notes.set(node.identifier, node);
    node.children?.forEach(find);
  })(tree);
  const ctx: Context = { definitions, footnotes: [], link };
  const body = kids(tree, ctx);
  const cited = ctx.footnotes.filter((id) => notes.has(id));
  return (
    <>
      {body}
      {cited.length > 0 && (
        <section data-footnotes="true" className="footnotes">
          <h2 className="sr-only">Footnotes</h2>
          <ol>
            {cited.map((id) => (
              <li key={id} id={`user-content-fn-${id}`}>
                {kids(notes.get(id)!, ctx)}
                <a href={`#user-content-fnref-${id}`} aria-label="Back to reference" className="data-footnote-backref">
                  ↩
                </a>
              </li>
            ))}
          </ol>
        </section>
      )}
    </>
  );
}

/** The same, as a component. */
export function Markdown({ children, ...options }: MarkdownOptions & { children: string }) {
  return <>{markdown(children, options)}</>;
}
