// The reading trail in the address, and two things the template's router does not do for it.
//
// Opening a source from a claim from the claims table pushes one history entry per step, so
// Back closes the reader one step at a time; returning to an earlier step goes back through
// history instead of piling up entries (as the first version did). The entries carry
// `readerParent`, `readerOrigin` and `readerDepth` in `history.state`.
//
// The template's `useRoute` scrolls to the top on every hash change. Opening or closing the
// reader changes only the parameters, and must leave the table where it was, so
// `keepScrollOnReading` puts the scroll back when the path is unchanged.
import { hashParts, readTrail, readerAddress, writeTrail, type Target } from "@/logic/reading";

type ReaderState = { readerParent?: string; readerOrigin?: string; readerDepth?: number } | null;

/** Tell the template's router (it listens for `hashchange`) that the address moved. */
function announce() {
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

function addressWith(trail: Target[]): string {
  const { path, params } = hashParts(location.hash);
  writeTrail(params, trail);
  const query = params.toString();
  return location.pathname + location.search + "#" + path + (query ? "?" + query : "");
}

export function currentTrail(): Target[] {
  return readTrail(hashParts(location.hash).params);
}

/** Change the reading trail. `returning` walks back through history when it can. */
export function changeTrail(next: Target[], returning = false): void {
  const target = addressWith(next);
  const address = readerAddress(new URL(target, location.href).href);
  const current = readerAddress(location.href);
  if (address === current) return;
  const state = history.state as ReaderState;
  if (returning && state?.readerOrigin === address && (state.readerDepth ?? 0) > 0) {
    history.go(-(state.readerDepth ?? 0));
    return;
  }
  if (returning && state?.readerParent === address) {
    history.back();
    return;
  }
  if (returning) history.replaceState(null, "", target);
  else history.pushState({ readerParent: current, readerOrigin: state?.readerOrigin ?? current, readerDepth: (state?.readerDepth ?? 0) + 1 }, "", target);
  announce();
}

let origin: HTMLElement | null = null;

/** Where focus returns when the reader closes: what was focused when it opened. */
export function returnFocus(): void {
  const target = origin;
  origin = null;
  requestAnimationFrame(() => {
    if (target?.isConnected && target.getClientRects().length) target.focus({ preventScroll: true });
    else document.querySelector<HTMLElement>("main h1, [data-slot=sidebar-inset] h1")?.focus({ preventScroll: true });
  });
}

/** Open a target in the reader: on top of the trail, or back to it if it is already open below. */
export function openTarget(next: Target): void {
  const trail = currentTrail();
  if (!trail.length) origin = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
  const seen = trail.findIndex((item) => item.id === next.id && item.kind === next.kind);
  changeTrail(seen < 0 ? [...trail, next] : trail.slice(0, seen + 1), seen >= 0);
}

export function closeReader(): void {
  changeTrail([], true);
}

export function backReader(): void {
  changeTrail(currentTrail().slice(0, -1), true);
}

/** Record a verified pin on the open passage without a new history entry. */
export function pinPassage(pin: string): void {
  const { path, params } = hashParts(location.hash);
  params.set("pin", pin);
  history.replaceState(history.state, "", location.pathname + location.search + "#" + path + "?" + params.toString());
}

let installed = false;

/** Keep the page where it was when only the address's parameters change (the reader opening or closing). */
export function keepScrollOnReading(): void {
  if (installed) return;
  installed = true;
  let path = hashParts(location.hash).path;
  // Registered before the app renders, so this runs before the router's own scroll to the top.
  window.addEventListener("hashchange", () => {
    const next = hashParts(location.hash).path;
    const same = next === path;
    path = next;
    if (!same) return;
    const y = window.scrollY;
    requestAnimationFrame(() => window.scrollTo(0, y));
  });
}
