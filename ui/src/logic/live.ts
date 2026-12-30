// Reads that a notebook's event stream refreshes. `useLive(path)` is the template's
// `useResource` (ETag reads, the 15-second poll as the fallback) plus a registration, so a
// `rev` event can refetch exactly the reads it names with `refresh(prefixes)`.
//
// Why not the template's `invalidate(prefix)`: it forgets the cached ETag, so every stream tick
// would download the whole body again (the picture of a large notebook is ~150 KB). `refresh`
// keeps the ETag, so an unchanged read answers 304 and nothing re-renders.
import { useEffect } from "react";
import { useResource, type Resource } from "@/lib/transport";

const mounted = new Map<string, Set<() => void>>();

export function useLive<T>(path: string | null, poll = true): Resource<T> {
  const resource = useResource<T>(path, poll);
  const { refetch } = resource;
  useEffect(() => {
    if (!path) return;
    let set = mounted.get(path);
    if (!set) mounted.set(path, (set = new Set()));
    set.add(refetch);
    return () => {
      set!.delete(refetch);
      if (!set!.size) mounted.delete(path);
    };
  }, [path, refetch]);
  return resource;
}

/** Refetch, conditionally, every mounted live read whose path starts with one of these. */
export function refresh(prefixes: string[]): void {
  for (const [path, set] of mounted) {
    if (prefixes.some((prefix) => path === prefix || path.startsWith(prefix + "?") || path.startsWith(prefix + "/"))) {
      for (const refetch of set) refetch();
    }
  }
}
