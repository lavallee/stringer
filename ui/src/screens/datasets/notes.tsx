// Data notes: what must be said wherever a dataset is named, as one compact block any view can
// place beside a derivation, a chart or an exploration. Give it the dataset ids (data tool ids, or
// "dataset:<id>" as derivations name them); it reads the notebook's data picture.
import { Ban, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import { useWorkbench } from "@/workbench/context";
import { caveatsFor, prohibition, type Caveat, type DataPicture } from "@/screens/datasets/logic";

export function DataNotes({ ids, caveats, compact = true, className }: { ids?: string[]; caveats?: Caveat[]; compact?: boolean; className?: string }) {
  const wb = useWorkbench();
  const data = wb?.live.picture?.story?.data as DataPicture | undefined;
  const notes = caveats ?? caveatsFor(ids ?? [], data);
  if (!notes.length) return null;
  return (
    <aside aria-label="Data notes" className={cn("space-y-1.5 rounded-md border px-3 py-2 text-xs", className)}>
      {notes.map((n) =>
        !n.known ? (
          <p key={n.id} className="text-muted-foreground">
            <span className="font-mono">{n.id}</span> is not a dataset pinned in this notebook, so its caveats cannot be shown.
          </p>
        ) : (
          <div key={n.id} className="space-y-1">
            <p>
              <span className="font-medium">{n.title}</span> <span className="font-mono text-muted-foreground">{n.id}</span>
              {!compact && n.release && <span className="text-muted-foreground"> · release {n.release}</span>}
              <span className="text-muted-foreground"> · {n.words}</span>
            </p>
            {n.prohibited.map((use, i) => (
              <p key={i} className="flex items-start gap-1.5 font-medium text-destructive">
                <Ban className="mt-px size-3.5 shrink-0" aria-hidden="true" />
                {prohibition(use)}
              </p>
            ))}
            {n.issues.map((issue) => (
              <p key={issue.id} className="flex items-start gap-1.5">
                <TriangleAlert className="mt-px size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                <span>
                  <span className="font-medium">{issue.title}.</span>
                  {issue.misuse && <span className="text-muted-foreground"> Invites: {issue.misuse}</span>}
                  {issue.instead && <span className="text-muted-foreground"> Instead: {issue.instead}</span>}
                  {!compact && issue.effect && <span className="text-muted-foreground"> {issue.effect}</span>}
                </span>
              </p>
            ))}
            {!n.prohibited.length && !n.issues.length && <p className="text-muted-foreground">No known issues or prohibited uses are recorded. That is not the same as none existing.</p>}
          </div>
        ),
      )}
    </aside>
  );
}
