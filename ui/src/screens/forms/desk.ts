// What the screens need to know about this desk and the person at it: from the one desk read.
import { useResource } from "@/lib/transport";
import type { Desk } from "@/logic/types";

export type AgentState = { state: string; detail?: string; fix?: string; without?: string; title?: string };

export function useDesk() {
  const { data, error, loading, refetch } = useResource<Desk>("/api/desk");
  const roles = data?.person?.roles ?? data?.roles ?? [];
  const agent: AgentState | null = (data?.features?.roles?.states as (AgentState & { id: string })[] | undefined)?.find((s) => s.id === "agent") ?? null;
  return {
    desk: data,
    error,
    loading,
    refetch,
    person: data?.person ?? null,
    editor: roles.includes("editor"),
    reporter: roles.includes("reporter") || roles.includes("editor"),
    /** Null while the roles check has not answered: unknown, which is not the same as missing. */
    agentReady: agent ? agent.state === "ready" : null,
    agent,
    auth: (data?.features?.people?.auth as string | undefined) ?? null,
  };
}
