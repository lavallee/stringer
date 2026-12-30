// How the Questions screen's parts change the address: every filter, the open comparison and
// the open form live there, so a link restores them and Back undoes them.
export type Params = Partial<Record<"view" | "note" | "cites" | "scope" | "nq" | "compare" | "mode" | "act" | "quote", string>>;

export type Address = {
  /** This screen's parameters as they are now. */
  params: Params;
  /** A link to the open question (or `id`) with these parameters changed. */
  link: (change: Params, id?: string) => string;
  /** Go there, adding a history entry. */
  go: (change: Params) => void;
  /** Go there without a new history entry (typing in a search box). */
  replace: (change: Params) => void;
  /** A link to another question, in the same view. */
  question: (id: string) => string;
};
