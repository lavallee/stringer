// Datasets: the data this pursuit has pinned, and the numbers computed from it.
//
//   Datasets      each pinned dataset as a table row: title, release, rows, whether it may be
//                 republished in plain words, how many known issues; a detail sheet with its
//                 fields, what missing values mean, each issue as effect / misuse / instead, and
//                 prohibited uses stated first. "Verify the pins" checks every pin against the store.
//   Bring one in  one decision: pick a table, read what the tool inferred, say whether it may be
//                 republished and under what licence; acquiring and pinning run as a job.
//   Numbers       every claim that states a number and how it is recomputed; the agent's kept
//                 drafts shown as the agent's, its exceptions side by side, and a form by hand.
//
// Reads: `GET /api/nb/{slug}/data` (refetched when the notebook's picture moves).
// Commands: data-adopt, data-describe, data-acquire (job), data-verify, data-issue,
// derivation-draft (job), derivation-try, derivation-record, derivation-dismiss. Exceptions and the
// last draft are read from the data picture (`exceptions`, `last_draft`), not kept in the tab.
import { useMemo, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorBanner, Loading, Small } from "@/components/shell";
import type { Route } from "@/lib/route";
import { useWorkbench } from "@/workbench/context";
import { nbHref } from "@/workbench/routes";
import { useDesk } from "@/screens/forms/desk";
import { useAct } from "@/screens/forms/parts";
import { Part } from "@/screens/overview/parts";
import { useNotebookRead } from "@/screens/overview/reads";
import { BringIn } from "@/screens/datasets/bring";
import { Numbers } from "@/screens/datasets/numbers";
import { DatasetSheet, DatasetTable, type Verified } from "@/screens/datasets/table";
import type { DataPicture } from "@/screens/datasets/logic";

export function DatasetsScreen({ route }: { route: Route }) {
  const wb = useWorkbench()!;
  const live = wb.live;
  const read = useNotebookRead<DataPicture>(live, "/data");
  const { reporter } = useDesk();
  const pic = read.data ?? (live.picture?.story?.data as DataPicture | undefined) ?? null;
  // The open dataset is a parameter, so opening it keeps the page where it was.
  const openId = route.params.get("dataset") ?? route.parts[2] ?? "";
  const open = (id: string) => (location.hash = nbHref(wb.slug, "datasets", [], { dataset: id || undefined }));
  const [verified, setVerified] = useState<Map<string, Verified>>(new Map());
  const act = useAct();
  const verify = () =>
    act.run("verify", async () => {
      const out = (await live.run("data-verify", {})) as { results?: Verified[] };
      setVerified(new Map((out.results ?? []).map((v) => [v.id, v])));
    });
  const opened = useMemo(() => pic?.datasets.find((d) => d.id === openId) ?? null, [pic, openId]);

  if (!pic) return read.error ? <ErrorBanner message={read.error} onRetry={read.refetch} /> : <Loading what="the datasets" />;
  const failing = [...verified.values()].filter((v) => !v.ok).length;

  return (
    <div className="space-y-8">
      <ErrorBanner message={read.error} onRetry={read.refetch} />
      <Small className="max-w-prose">
        The data this pursuit relies on, each pinned to an exact release so every number computed from it can be recomputed. A dataset's rights and known issues travel with it to every chart and number that uses it.
      </Small>

      <Part
        title="Pinned datasets"
        count={pic.datasets.length}
        action={
          pic.datasets.length > 0 && pic.role.ready ? (
            <Button size="xs" variant="outline" disabled={Boolean(act.busy)} onClick={verify} title="Check every pin against the data store: the files must still match the hashes recorded when it was pinned">
              <ShieldCheck aria-hidden="true" /> {act.busy ? "Verifying…" : "Verify the pins"}
            </Button>
          ) : undefined
        }
      >
        <DatasetTable datasets={pic.datasets} open={open} verified={verified} />
        {verified.size > 0 && (
          <p role="status" className={failing ? "text-xs font-medium text-destructive" : "text-xs text-muted-foreground"}>
            {failing ? `${failing} pin${failing === 1 ? " does" : "s do"} not match the store. Open it to see which.` : `Every pin matches the store (checked just now).`}
          </p>
        )}
        <ErrorBanner message={act.error} />
      </Part>

      <Part title="Bring one in" description="Pick a table; the data tool reads it and describes it. The one thing it asks of you is whether its rows may be republished, and under what licence.">
        <BringIn live={live} pic={pic} canWrite={reporter} />
      </Part>

      <Part
        title="Numbers"
        description="A number is established when a recorded derivation reproduces it from pinned data or a notebook figure. The agent drafts them; those that reproduce are kept as its own, and the rest come back to you as exceptions."
      >
        <Numbers live={live} pic={pic} canWrite={reporter} />
      </Part>

      <DatasetSheet d={opened} live={live} canWrite={reporter} palletReady={pic.role.ready} onClose={() => open("")} />
    </div>
  );
}
