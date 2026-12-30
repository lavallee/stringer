// The sign-in screen, and the gate that decides whether to show it.
//
// In the desk's own sign-in mode a person arrives by a link whose address ends `#token=…`. The
// browser reads the token from the fragment (the server never sees it in a URL), exchanges it
// once at `POST /api/signin` for a session cookie, and removes it from the address. With no
// token and no session, this page explains how to get in. In proxy and development modes the
// session read answers at once and the gate shows the app.
//
// Mount it outside the notebook frame: `<SignInGate><App /></SignInGate>`.
import { useCallback, useEffect, useState } from "react";
import { KeyRound, Newspaper } from "lucide-react";
import { APP } from "@/app.config";
import { Button } from "@/components/ui/button";
import { loadSession } from "@/lib/transport";
import { tokenFromHash, withoutToken } from "./logic";

type Phase = { name: "checking" } | { name: "in" } | { name: "out"; message?: string } | { name: "trouble"; message: string };

const HEADERS = { "X-Requested-With": `${APP.id}-admin`, Accept: "application/json" };

/** Exchange a link's token for a session. Resolves to an error message, or null on success. */
export async function exchange(token: string): Promise<string | null> {
  const response = await fetch("/api/signin", {
    method: "POST",
    credentials: "same-origin",
    headers: { ...HEADERS, "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  if (response.ok) return null;
  let said = "";
  try {
    said = String(((await response.json()) as { error?: string }).error ?? "");
  } catch {
    /* no body */
  }
  if (response.status === 429) return said || "Too many failed sign-ins from here. Wait a few minutes and try again.";
  if (response.status === 401) return said || "That sign-in link did not work. It may be old, or it may have been replaced by a newer one.";
  return said || `The server answered ${response.status} when signing in.`;
}

async function askSession(): Promise<"in" | "out" | string> {
  try {
    const response = await fetch("/api/session", { credentials: "same-origin", redirect: "manual", headers: HEADERS });
    if (response.ok) return "in";
    if (response.status === 401) return "out";
    // A proxy that wants a login answers with a redirect; the app cannot sign in for it.
    if (response.type === "opaqueredirect" || response.status === 403) return "out";
    return `The server answered ${response.status}. Try again in a moment.`;
  } catch {
    return "The server could not be reached. Check that it is running, then try again.";
  }
}

export function SignInGate({ children }: { children: React.ReactNode }) {
  const [phase, setPhase] = useState<Phase>({ name: "checking" });
  const check = useCallback(async () => {
    setPhase({ name: "checking" });
    const token = tokenFromHash(location.hash);
    let failed: string | undefined;
    if (token) {
      // Out of the address first: a failed or repeated exchange must never leave it in history.
      history.replaceState(null, "", withoutToken(location));
      try {
        failed = (await exchange(token)) ?? undefined;
      } catch {
        failed = "The server could not be reached. Check that it is running, then open the link again.";
      }
    }
    const answer = await askSession();
    if (answer === "in") {
      await loadSession(true).catch(() => undefined);
      setPhase({ name: "in" });
    } else if (answer === "out") setPhase({ name: "out", message: failed });
    else setPhase({ name: "trouble", message: failed ?? answer });
  }, []);
  useEffect(() => {
    check();
  }, [check]);

  if (phase.name === "in") return <>{children}</>;
  return <SignInScreen phase={phase} retry={check} />;
}

export function SignInScreen({ phase, retry }: { phase: Phase; retry: () => void }) {
  return (
    <main className="grid min-h-svh place-items-center bg-background px-4 py-10">
      <div className="w-full max-w-md space-y-5">
        <div className="flex items-center gap-2.5">
          <span className="grid size-9 place-items-center rounded-lg bg-primary text-primary-foreground">
            <Newspaper className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h1 className="text-base leading-tight font-semibold">{APP.name}</h1>
            <p className="text-xs text-muted-foreground">{APP.tagline}</p>
          </div>
        </div>
        {phase.name === "checking" && (
          <p role="status" className="text-sm text-muted-foreground">
            Checking whether you are signed in…
          </p>
        )}
        {phase.name === "trouble" && (
          <div className="space-y-3">
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm">
              {phase.message}
            </p>
            <Button size="sm" variant="outline" onClick={retry}>
              Try again
            </Button>
          </div>
        )}
        {phase.name === "out" && (
          <div className="space-y-4">
            {phase.message && (
              <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm">
                {phase.message}
              </p>
            )}
            <div className="space-y-3 rounded-lg border p-4">
              <h2 className="flex items-center gap-2 text-sm font-medium">
                <KeyRound className="size-4" aria-hidden="true" /> You are not signed in
              </h2>
              <p className="text-sm leading-relaxed">
                This desk signs people in with a personal link. Open the link an editor gave you: it is this address followed by{" "}
                <code className="rounded bg-muted px-1 font-mono text-xs">#token=</code> and a long string of letters. It signs you in once and then takes itself out of the address bar.
              </p>
              <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted-foreground">
                <li>If you have not been given a link, ask an editor on this desk to add you and send you one.</li>
                <li>If your link stopped working, an editor can issue a new one. A new link replaces the old one.</li>
                <li>
                  If you set this desk up, your link was printed once, where the server started. It is not kept anywhere, so if it is lost nobody can read it back; whoever runs the server will need to
                  recover your access.
                </li>
              </ul>
            </div>
            <p className="text-xs text-muted-foreground">A sign-in link works like a password. Do not post it or send it to anyone else.</p>
          </div>
        )}
      </div>
    </main>
  );
}
