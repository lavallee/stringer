// One notebook: `#nb/<slug>/<screen>[/<id>]`. Picks the screen, names it in the header
// (Desk / notebook / screen), and holds the reader. The notebook's live data comes from the
// workbench context, which the app provides above the frame so the agent dock shares it.
import React, { memo } from "react";
import type { NavScope } from "@/components/frame";
import { useTitle } from "@/components/frame";
import { useIsMobile } from "@/hooks/use-mobile";
import { Empty, ErrorBanner, Loading } from "@/components/shell";
import { href, type Route } from "@/lib/route";
import { useWorkbench } from "@/workbench/context";
import { Reader, type ReaderActions } from "@/workbench/reader";
import { SCREEN_BY_ID, SCREENS, nbHref, visibleScreens, type ScreenId, type WorkspaceMode } from "@/workbench/routes";
import { Placeholder } from "@/screens/placeholder";

/** A long notebook title, cut at a word for the header and the sidebar. */
export function shortTitle(title: string, max = 56): string {
  if (title.length <= max) return title;
  const cut = title.slice(0, max);
  return cut.slice(0, Math.max(cut.lastIndexOf(" "), max - 12)).replace(/[\s,;:.]+$/, "") + "…";
}

/** The screen named in the address. With none, the overview. */
export function screenOf(route: Route): ScreenId {
  const id = route.parts[1] as ScreenId;
  return SCREEN_BY_ID.has(id) ? id : "overview";
}

/** The sidebar inside a notebook: its screens, grouped, with the way back to the desk. */
export function notebookScope(
  title: (slug: string) => string | undefined,
  kind: (slug: string) => string | undefined,
  mode: WorkspaceMode = "core",
) {
  return (route: Route): NavScope | null => {
    const slug = route.parts[0];
    if (!slug) return null;
    const active = screenOf(route);
    return {
      title: shortTitle(title(slug) ?? slug, 80),
      kind: kind(slug) ? `Notebook · ${kind(slug)!.replace(/-/g, " ")}` : "Notebook",
      back: { label: "Desk", href: href("desk") },
      items: visibleScreens(mode, active).map((screen) => ({ id: screen.id, label: screen.label, icon: screen.icon, group: screen.group, href: nbHref(slug, screen.id) })),
      active,
    };
  };
}

// A notebook screen is a file in this folder named for its id (overview.tsx, sources.tsx, ...)
// that exports a component whose name ends in "Screen". A file may also export reader actions
// (a name ending in "ReaderActions"): what it adds under the heading when the reader has
// something of its kind open. Screens are found, not listed, so adding one edits nothing here.
type ScreenModule = Record<string, unknown>;
const MODULES = import.meta.glob<ScreenModule>("./*.tsx", { eager: true });
const SCREEN_COMPONENTS: Partial<Record<ScreenId, React.ComponentType<{ route: Route }>>> = {};
const READER_ACTIONS: ReaderActions[] = [];
for (const [path, module] of Object.entries(MODULES)) {
  const id = path.replace(/^\.\//, "").replace(/\.tsx$/, "") as ScreenId;
  for (const [name, value] of Object.entries(module)) {
    if (typeof value !== "function") continue;
    if (name.endsWith("ReaderActions")) READER_ACTIONS.push(value as ReaderActions);
    else if (name.endsWith("Screen") && SCREEN_BY_ID.has(id)) SCREEN_COMPONENTS[id] = value as React.ComponentType<{ route: Route }>;
  }
}
const readerActions: ReaderActions = (target, wb) => <>{READER_ACTIONS.map((actions, i) => <React.Fragment key={i}>{actions(target, wb)}</React.Fragment>)}</>;

export const NotebookRoute = memo(function NotebookRoute({
  route,
  mode = "core",
  onMode,
}: {
  route: Route;
  mode?: WorkspaceMode;
  onMode?: (next: WorkspaceMode) => void;
}) {
  const wb = useWorkbench();
  const slug = route.parts[0];
  const screen = screenOf(route);
  const def = SCREEN_BY_ID.get(screen)!;
  const title = wb?.live.picture?.snapshot.notebook.title;
  // On a phone the header has room for little: keep the screen's name visible.
  const phone = useIsMobile();
  useTitle(`${shortTitle(title ?? slug ?? "", phone ? 18 : 56)} / ${def.label}`, { label: "Desk", href: href("desk") });
  if (!slug) return <Empty>Choose a notebook on the <a className="underline" href={href("desk")}>desk</a>.</Empty>;
  if (!wb) return <Loading what="the notebook" />;
  const live = wb.live;
  if (live.missing) return <Empty>There is no notebook “{slug}” on this desk. Go back to the <a className="underline" href={href("desk")}>desk</a>.</Empty>;
  if (!live.picture) return live.loading ? <Loading what="the notebook" /> : <ErrorBanner message={live.error || "The notebook could not be read."} onRetry={live.refetch} />;
  const Screen = SCREEN_COMPONENTS[screen];
  return (
    <>
      {onMode && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b pb-2 text-xs text-muted-foreground">
          <span>{mode === "core" ? "Core workflow (questions → sources → claims → outline → publish)" : `Full desk (${SCREENS.length} views)`}</span>
          <div className="inline-flex rounded-md border p-0.5" role="group" aria-label="Workspace view mode">
            {(["core", "full"] as const).map((m) => (
              <button
                key={m}
                type="button"
                aria-pressed={mode === m}
                onClick={() => onMode(m)}
                className={`rounded px-2 py-0.5 text-xs transition-colors ${mode === m ? "bg-foreground text-background" : "hover:bg-muted"}`}
              >
                {m === "core" ? "Core" : "Full desk"}
              </button>
            ))}
          </div>
        </div>
      )}
      <ErrorBanner message={live.notice} />
      <ErrorBanner message={live.error} onRetry={live.refetch} />
      {Screen ? <Screen route={route} /> : <Placeholder def={def} />}
      <Reader route={route} actions={readerActions} />
    </>
  );
});
