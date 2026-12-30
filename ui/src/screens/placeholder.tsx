// A screen that is planned but not built: what it will show, the reads it will use, and what
// on it is a person's to decide. Honest about what is missing; links to what exists now.
import { Section, Small } from "@/components/shell";
import type { ScreenDef } from "@/workbench/routes";

export function Placeholder({ def, plan }: { def?: ScreenDef; plan?: { shows: string; reads: string[]; decides?: string }; title?: string }) {
  const what = plan ?? def?.plan;
  if (!what) return null;
  return (
    <Section title={`${def?.label ?? "This screen"} is not built yet`} description="This is where it will be. Nothing here is a mock-up of its data.">
      <dl className="grid max-w-prose gap-3 text-sm">
        <div>
          <dt className="text-xs text-muted-foreground">What it will show</dt>
          <dd className="mt-0.5">{what.shows}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">What it will read</dt>
          <dd className="mt-0.5">
            <ul className="space-y-0.5">
              {what.reads.map((read) => (
                <li key={read}>
                  <code className="font-mono text-xs">{read}</code>
                </li>
              ))}
            </ul>
          </dd>
        </div>
        {what.decides && (
          <div>
            <dt className="text-xs text-muted-foreground">What is a person's</dt>
            <dd className="mt-0.5">{what.decides}</dd>
          </div>
        )}
      </dl>
      <Small className="mt-4">Claims and Trail are built; any id on them opens in the reader.</Small>
    </Section>
  );
}
