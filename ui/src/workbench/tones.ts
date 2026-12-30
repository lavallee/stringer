// The one place where a meaning gets its look. Every class here is a theme token from the
// template (`src/index.css`): foreground, primary, secondary, muted, border, destructive. No
// part of the workbench writes a colour value of its own, and no meaning rests on colour alone:
// each has a shape (the mark) and a word.
//
//   Meaning               Mark                          Tone (tokens)
//   established           filled dot                    foreground
//   probable              half-filled dot               foreground, on a ring
//   contested             filled diamond                destructive
//   not established       dashed ring                   muted-foreground
//   set aside             short bar, struck id          muted-foreground
//   grade A               letter, solid                 primary / primary-foreground
//   grade B               letter, filled                secondary, with a border
//   grade C               letter, outline               border
//   grade D               letter, tinted                destructive at 10%
//   not graded (?)        letter, dashed                muted-foreground
//   a person's hand       person icon, name             foreground
//   an agent's hand       agent icon, name              muted-foreground
//   a standard            ruler icon, rule              foreground
//   check passed          check icon, "passed"          foreground
//   check failed          cross icon, "failed"          destructive
//   check could not run   dashed circle, "not run"      muted-foreground
//   waiting on a person   hourglass icon                foreground, medium weight
//
// Live and quiet states reuse the same few tokens: a stream that is reconnecting is
// muted-foreground text, a notice is the template's ErrorBanner.
import type { StandingView } from "@/logic/standing";

export type StandingKey = StandingView["standing"];

/** The dot drawn before a standing word, and inside an id chip. */
export const STANDING_MARK: Record<StandingKey, string> = {
  established: "size-2 rounded-full bg-foreground",
  probable: "size-2 rounded-full border border-foreground bg-[linear-gradient(90deg,var(--foreground)_50%,transparent_50%)]",
  contested: "size-[7px] rotate-45 bg-destructive",
  "not established": "size-2 rounded-full border border-dashed border-muted-foreground",
  "set aside": "h-[1.5px] w-2 bg-muted-foreground",
};

/** Text tone for a standing word. */
export const STANDING_TEXT: Record<StandingKey, string> = {
  established: "text-foreground",
  probable: "text-foreground",
  contested: "text-destructive",
  "not established": "text-muted-foreground",
  "set aside": "text-muted-foreground",
};

/** An id chip's frame for an item of this standing. */
export const STANDING_CHIP: Record<StandingKey, string> = {
  established: "border-foreground/50",
  probable: "border-border",
  contested: "border-destructive/50 text-destructive",
  "not established": "border-dashed border-border",
  "set aside": "border-border text-muted-foreground line-through",
};

export const GRADE_TONE: Record<string, string> = {
  A: "border-primary bg-primary text-primary-foreground",
  B: "border-border bg-secondary text-secondary-foreground",
  C: "border-border bg-background text-foreground",
  D: "border-destructive/40 bg-destructive/10 text-destructive",
  "?": "border-dashed border-muted-foreground/60 bg-background text-muted-foreground",
};

export const CHECK_TONE = {
  passed: "text-foreground",
  failed: "text-destructive",
  unrun: "text-muted-foreground",
} as const;

export const HAND_TONE = {
  person: "text-foreground",
  agent: "text-muted-foreground",
  standard: "text-foreground",
} as const;
