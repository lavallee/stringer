/** Suggest a reporting route from the question's recorded gap; selection belongs to the reporter. */

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Approach = { route: "response" | "interview" | "rival" | "replicate" | "records"; reason: string; material?: "studies" };

export function suggestApproach(question: { text?: string; resolves_via?: string[]; evidence?: any[] }, sources: any[]): Approach {
  const surfaces = (question.resolves_via ?? []).join(" ");
  const wording = question.text ?? "";
  const evidence = question.evidence ?? [];
  const cited = new Set(evidence.flatMap((note) => note.sources));
  const known = sources.filter((source) => cited.has(source.id));
  const gap = [...evidence].reverse().find((note) => note.zero_yield);
  const rationale = (route: Approach["route"], reason: string): Approach => ({ route, reason });
  if (/right of (?:reply|response)|subject.s response|opportunity to respond/i.test(surfaces)) return rationale("response", "The question plan explicitly calls for the subject’s response.");
  if (/interview|firsthand|eyewitness|oral history/i.test(surfaces)) return rationale("interview", "The question plan names a firsthand reporting route.");
  if (/rival|alternative explanation|competing explanation/i.test(surfaces + " " + wording)) return rationale("rival", "This question distinguishes competing explanations.");
  if (/replicat|recomput|recalculat|reproduc/i.test(surfaces + " " + wording)) return rationale("replicate", "The question calls for reproducing a result from its inputs.");
  if (/minutes|ledger|filing|budget|resolution|adopted|signed order/i.test(surfaces + " " + wording))
    return rationale("records", "The question names a decision or record that can be traced to its custodian.");
  if (/published (?:research|studies)|original studies|(?:systematic|literature) review|peer[- ]reviewed studies/i.test(surfaces + " " + wording))
    return { route: "records", material: "studies", reason: "The question asks what published studies found. Trace each result to the original study and its comparison group." };
  if (gap?.zero_yield === "corpus-gap") return rationale("records", "The recorded search found a gap in the available records. Identify who holds the missing material.");
  const scoped = known.find((s) => s.support?.record_authority?.limit);
  if (scoped) return rationale("records", scoped.id + " identifies a limit on its authority. " + scoped.support.record_authority.limit);
  if (/how many|how much|what (?:was|is) the .*count|what proportion|what percentage/i.test(wording))
    return rationale("replicate", "The question asks for a quantity. Start with the original inputs, coverage and time window.");
  return rationale("records", "");
}
