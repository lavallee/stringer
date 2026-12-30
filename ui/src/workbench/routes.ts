// The workbench's addresses, all hash routes built on the template's `route.ts`:
//
//   #desk                                   the desk: notebooks, and what needs you
//   #signals                                signals coming in to the desk
//   #runs[?nb=<slug>]                       agent runs across the desk
//   #settings[?nb=<slug>]                   people, roles and what the server can do
//   #nb/<slug>/<screen>[/<id>]?<params>     one notebook's screen; `read=` opens the reader
//
// A notebook's screens, in the order and groups the sidebar lists them.
import type { LucideIcon } from "lucide-react";
import {
  BookOpenText,
  CalendarRange,
  ChartScatter,
  ClipboardCheck,
  Database,
  FileCheck2,
  Footprints,
  LayoutDashboard,
  ListTree,
  Map as MapIcon,
  MessageCircleQuestion,
  ScrollText,
  Send,
  Table2,
  UsersRound,
  Users,
  Quote,
} from "lucide-react";
import { href } from "@/lib/route";

export type ScreenId =
  | "overview"
  | "questions"
  | "claims"
  | "sources"
  | "tables"
  | "chronology"
  | "cast"
  | "commission"
  | "audience"
  | "outline"
  | "map"
  | "datasets"
  | "look"
  | "trail"
  | "review"
  | "publish";

export type ScreenDef = {
  id: ScreenId;
  label: string;
  group: "Inquiry" | "Story" | "Data" | "Record";
  icon: LucideIcon;
  /** Shown in the focused "Core" workflow (questions -> sources -> claims -> write -> publish). */
  core?: boolean;
  /** What the screen shows and the reads it uses (also what a placeholder says, where a server lacks one). */
  plan?: { shows: string; reads: string[]; decides?: string };
};

export type WorkspaceMode = "core" | "full";
export const WORKSPACE_MODE_KEY = "stringer.workspaceMode";

export function readWorkspaceMode(): WorkspaceMode {
  try {
    return localStorage.getItem(WORKSPACE_MODE_KEY) === "full" ? "full" : "core";
  } catch {
    return "core";
  }
}

export function writeWorkspaceMode(mode: WorkspaceMode): void {
  try {
    localStorage.setItem(WORKSPACE_MODE_KEY, mode);
  } catch {
    // Ignore storage errors (e.g. private browsing).
  }
}

export function visibleScreens(mode: WorkspaceMode, active?: ScreenId): ScreenDef[] {
  if (mode === "full") return SCREENS;
  return SCREENS.filter((s) => s.core || s.id === active);
}

export const SCREENS: ScreenDef[] = [
  {
    id: "overview",
    label: "Overview",
    group: "Inquiry",
    icon: LayoutDashboard,
    core: true,
    plan: {
      shows: "What we know, what we do not, and what is next: three to five next actions, the capped queue of items a person must look at, and what does not fit (unsourced claims, uncited sources, unplaced events).",
      reads: ["GET /api/nb/{slug}/overview", "GET /api/nb/{slug}/queue", "GET /api/nb/{slug}/settlements (and ?pending=1)", "GET /api/nb/{slug}/standing (the synopsis)", "GET /api/nb/{slug}/picture (story.standards)"],
      decides: "Items in the queue are a person's; the screen offers them as buttons, never as automation.",
    },
  },
  {
    id: "questions",
    label: "Questions",
    group: "Inquiry",
    icon: MessageCircleQuestion,
    core: true,
    plan: {
      shows: "Each question with its recorded answer, its notes and how much of the question they cover, and the claims it rests on. One question open in reading view, with its answer history and comparison.",
      reads: ["GET /api/nb/{slug}/picture (snapshot.questions, answers, claims; story.audiences, story.outline)", "GET /api/nb/{slug}/draft-version", "GET /api/nb/{slug}/page", "GET /api/nb/{slug}/passage"],
    },
  },
  {
    id: "claims",
    label: "Claims",
    group: "Inquiry",
    icon: Quote,
    core: true,
    plan: { shows: "Every claim with its standing derived by rule, the reasons beside it, and how it was settled.", reads: ["GET /api/nb/{slug}/picture (snapshot.claims)", "GET /api/nb/{slug}/assessments"] },
  },
  {
    id: "sources",
    label: "Sources",
    group: "Inquiry",
    icon: BookOpenText,
    core: true,
    plan: {
      shows: "Every source as a filtered list: grade, independence, basis, whether a copy is held, which claims cite it and in what role, who has opened it. Grades are settled by the desk's rubric and sampled; exceptions are flagged.",
      reads: ["GET /api/nb/{slug}/picture (snapshot.sources, claims)", "GET /api/nb/{slug}/assessments", "GET /api/nb/{slug}/mine (opened)"],
    },
  },
  {
    id: "tables",
    label: "Tables",
    group: "Inquiry",
    icon: Table2,
    core: true,
    plan: {
      shows: "Structured extraction tables across sources: define columns, extract rows with passages checked against held copies, and export as CSV.",
      reads: ["GET /api/nb/{slug}/tables", "GET /api/nb/{slug}/tables/{id}/csv"],
    },
  },
  {
    id: "chronology",
    label: "Chronology",
    group: "Inquiry",
    icon: CalendarRange,
    plan: {
      shows: "Events the agent finds in the sources as it reads, in date order, each with the sources that place it; events no source dates are listed apart.",
      reads: ["GET /api/nb/{slug}/chronology", "GET /api/nb/{slug}/cast", "GET /api/nb/{slug}/page", "GET /api/nb/{slug}/picture (story.chronology)"],
    },
  },
  {
    id: "cast",
    label: "People and organisations",
    group: "Inquiry",
    icon: Users,
    plan: {
      shows: "The people and organisations the sources name, with what each source says about them and which claims are about them. Claims that may be adverse to one are marked.",
      reads: ["GET /api/nb/{slug}/cast", "GET /api/nb/{slug}/cast/{id}", "GET /api/nb/{slug}/chronology", "GET /api/nb/{slug}/picture (story.cast)"],
    },
  },
  {
    id: "commission",
    label: "Commission",
    group: "Story",
    icon: ClipboardCheck,
    plan: {
      shows: "What this pursuit is for: the question, what a reader should be able to do after, the smallest answer that would do, the answer standard, rivals, when to stop and when to reopen, and any tightening of the desk's standards.",
      reads: ["GET /api/nb/{slug}/picture (story.signals: the commission)", "GET /api/nb/{slug}/standards"],
    },
  },
  {
    id: "audience",
    label: "Audience",
    group: "Story",
    icon: UsersRound,
    plan: { shows: "Who the piece is for, what each audience knows and lacks, and their reader questions with the claims that answer them.", reads: ["GET /api/nb/{slug}/picture (story.audiences, snapshot.questions and claims)"] },
  },
  {
    id: "outline",
    label: "Outline",
    group: "Story",
    icon: ListTree,
    core: true,
    plan: {
      shows: "Each projection of the story, beat by beat, with the claims each beat rests on; findings shown as warnings on the piece, and the draft read whole.",
      reads: ["GET /api/nb/{slug}/picture (story.outline)", "GET /api/nb/{slug}/outline/{P}/packet", "GET /api/nb/{slug}/outline/{P}/critique"],
    },
  },
  {
    id: "map",
    label: "Map",
    group: "Story",
    icon: MapIcon,
    plan: { shows: "The story map as a filtered view around one claim, question or beat, and the list of gaps it finds.", reads: ["GET /api/nb/{slug}/map", "GET /api/nb/{slug}/map?focus={id}", "GET /api/nb/{slug}/map/export"] },
  },
  {
    id: "datasets",
    label: "Datasets",
    group: "Data",
    icon: Database,
    plan: {
      shows: "Each dataset with its pin, its rights and known issues, and every derivation recorded against it with whether it reproduces.",
      reads: ["GET /api/nb/{slug}/data", "GET /api/nb/{slug}/picture (story.data)"],
    },
  },
  {
    id: "look",
    label: "Look at the data",
    group: "Data",
    icon: ChartScatter,
    plan: {
      shows: "Linked views over the real rows, with a quiet count of comparisons looked at and the caveats carried to each chart.",
      reads: ["GET /api/nb/{slug}/figures/tables", "GET /api/nb/{slug}/figures/kept/{id}", "GET /api/nb/{slug}/picture (story.figures: explorations)", "GET /api/jobs/{id}"],
    },
  },
  { id: "trail", label: "Trail", group: "Record", icon: Footprints, plan: { shows: "Every event in the notebook, oldest first, with who or what did it.", reads: ["GET /api/nb/{slug}/trail"] } },
  {
    id: "review",
    label: "Review",
    group: "Record",
    icon: FileCheck2,
    plan: {
      shows: "The sample a person checks of what standards settled, its rate per rule, and escapes traced to how each fact was settled.",
      reads: ["GET /api/nb/{slug}/sample", "GET /api/nb/{slug}/standards", "GET /api/nb/{slug}/settlements", "GET /api/nb/{slug}/escape?claim="],
      decides: "Agreeing or disagreeing with a sampled settlement is a person's act.",
    },
  },
  {
    id: "publish",
    label: "Publish",
    group: "Record",
    icon: Send,
    core: true,
    plan: {
      shows: "Pre-flight for the package: what each fact rests on and how it was settled, rights per source and figure, and whether the package reproduces.",
      reads: ["GET /api/nb/{slug}/package", "GET /api/nb/{slug}/package/preview/{id}/{path}", "GET /api/jobs/{id}"],
      decides: "Rights, sign-off and release are a person's acts.",
    },
  },
];

export const SCREEN_BY_ID = new Map(SCREENS.map((screen) => [screen.id, screen]));

/** A link to a notebook's screen. */
export function nbHref(slug: string, screen: ScreenId = "overview", parts: string[] = [], params?: Record<string, string | string[] | number | undefined | null>): string {
  return href("nb", [slug, screen, ...parts], params);
}

export const TRAIL_ICON = ScrollText;
