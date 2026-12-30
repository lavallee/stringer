import { useState } from "react";
import { createRoot } from "react-dom/client";
import { Bot, BookOpen, Newspaper, Play, Radio, Settings } from "lucide-react";
import { AppFrame, type NavItem } from "@/components/frame";
import { useRoute, type Route } from "@/lib/route";
import type { StreamState } from "@/lib/transport";
import { useNotebook, type Live } from "@/logic/notebook";
import { fromLegacy } from "@/logic/reading";
import { keepScrollOnReading } from "@/workbench/address";
import { AgentDock, AgentSummary } from "@/workbench/agent";
import { WorkbenchContext } from "@/workbench/context";
import { useWorkbenchValue } from "@/workbench/provider";
import { readWorkspaceMode, writeWorkspaceMode, type WorkspaceMode } from "@/workbench/routes";
import { DeskScreen } from "@/screens/desk";
import { NotebookRoute, notebookScope } from "@/screens/notebook";
import { RunsScreen } from "@/screens/runs";
import { SettingsScreen } from "@/screens/settings";
import { SignInGate } from "@/screens/settings/signin";
import { SignalsScreen } from "@/screens/signals";
import "./index.css";
import "./workbench/stringer.css";

// A link saved from the first version (`?nb=…&view=…&read=…`) opens the same thing here.
const legacy = location.search ? fromLegacy(location.search) : null;
if (legacy) history.replaceState(null, "", location.pathname + legacy);
else if (!location.hash) history.replaceState(null, "", location.pathname + location.search + "#desk");
keepScrollOnReading();

function liveNote(live: Live | null): string | undefined {
  if (!live) return undefined;
  const states: Record<StreamState, string> = {
    connected: "Live · changes appear as they happen",
    connecting: "Connecting to live changes…",
    reconnecting: "Reconnecting to live changes · still checking for updates every 15 seconds",
    idle: "Checks for updates every 15 seconds",
  };
  // Who else has this notebook open, when the server says.
  const here: string[] = (live.picture?.story?.people?.here ?? []).filter((name: unknown) => typeof name === "string");
  return states[live.stream] + (here.length ? ` · also here: ${here.join(", ")}` : "");
}

function App() {
  const route = useRoute();
  const [workspaceMode, setWorkspaceMode] = useState<WorkspaceMode>(() => readWorkspaceMode());
  const onWorkspaceMode = (next: WorkspaceMode) => {
    setWorkspaceMode(next);
    writeWorkspaceMode(next);
  };
  const slug = route.view === "nb" ? (route.parts[0] ?? null) : null;
  const live = useNotebook(slug);
  const wb = useWorkbenchValue(live);
  const notebook = live?.picture?.snapshot.notebook;
  const nav: NavItem[] = [
    { id: "desk", label: "Desk", icon: BookOpen, render: (r: Route) => <DeskScreen route={r} /> },
    { id: "signals", label: "Signals", icon: Radio, render: (r) => <SignalsScreen route={r} /> },
    { id: "runs", label: "Runs", icon: Play, render: (r) => <RunsScreen route={r} /> },
    { id: "settings", label: "Settings", icon: Settings, render: (r) => <SettingsScreen route={r} /> },
    {
      id: "nb",
      label: "Notebook",
      icon: Newspaper,
      hidden: true,
      parent: "desk",
      render: (r: Route) => <NotebookRoute route={r} mode={workspaceMode} onMode={onWorkspaceMode} />,
      scope: notebookScope(
        (s) => (s === slug ? notebook?.title : undefined),
        (s) => (s === slug ? notebook?.kind : undefined),
        workspaceMode,
      ),
    },
  ];
  return (
    <WorkbenchContext.Provider value={wb}>
      <AppFrame
        nav={nav}
        icon={Newspaper}
        sidebarWidth="15rem"
        liveNote={liveNote(live)}
        aside={live ? { label: "Agent", icon: Bot, summary: <AgentSummary live={live} />, render: () => <AgentDock /> } : undefined}
      />
    </WorkbenchContext.Provider>
  );
}

// The gate is outside the frame: with nobody signed in there is no desk to show.
createRoot(document.getElementById("root")!).render(<SignInGate><App /></SignInGate>);
