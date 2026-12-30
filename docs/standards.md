# How facts are settled

Every claim and source in a notebook is settled in one of five ways, and the record says which:

- **by standard**: a written rule was checked mechanically and passed;
- **by default**: the agent went ahead; it shows in a digest and can be undone;
- **by sample**: a person audited it, as one of a random share of what the rules settled;
- **by exception**: it was put to a person, in a short queue ranked by consequence;
- **by a person, always**: what to pursue, contacting anyone, adverse claims about identifiable
  people, the claims a piece leads with, rights, sign-off and publishing.

Rules can establish a fact. A model's opinion can only send an item to a person.

The code is `backend/stringer/logic/standards.py` (the rules) and `logic/review.py` (the queue, the
sample and the digest).

## The rules as shipped

The set is a JSON document, `DEFAULT_STANDARDS`. A desk can replace it with
`<desk>/.desk/standards.json`. Every settlement records the rule, its version and the set's digest.

1. **A source's grade** stands when flip can read the judgment, the letter follows from it, the
   copy is held, and a capture that brought back almost nothing is not graded above C. It goes to a
   person when the source is the only support for a load-bearing claim, or decides a claim that may
   be adverse.
2. **A background claim** is established by one passage quoted exactly from a held grade-A primary
   document, or by two sources of independent origin graded A or B. Every figure it states must be in
   a held copy it cites, and nothing contrary may be on record.
3. **A claim about what a document says** is established when a recorded passage matches the held
   copy word for word and carries the claim: every figure, name and contrast, and at least 60 percent
   of the words.
4. **A computed number** is established when its recorded derivation reproduces it from pinned data,
   at the precision stated.
5. **A quotation** from a held document is established by an exact match. A quotation from an
   interview is certified by the reporter who heard it.
6. **Load-bearing** means any claim a recorded answer cites, any claim in the first beat of a piece,
   and any claim flip marks so.
7. **Always a person's**: adverse claims about an identifiable person or organisation, claims the
   record cannot show are not adverse, claims of absence, load-bearing claims, and quotations from
   interviews.
8. **The queue** holds at most 10 open items for a notebook. **The sample** starts at one in ten of
   what the rules settle, and at least 3.

A commission may make these stricter for one notebook. A change that would loosen them is refused
and listed.

## Standing

A claim's standing is **established** (by a rule or a person), **contested** (something contrary is
on record, or a check failed), **probable** (the evidence leans) or **not established**. It is kept
apart from the quality of the evidence, which is reported beside it.

Nothing is written to flip until someone switches applying on for the notebook. Then each settlement
is recorded in flip by `tool:stringer-standard`, never as a person, and in
`story/settlements.jsonl` with the commands that would undo it.

## The sample

Each settled item gets a number from a hash of the seed, the item and the rule, so anyone with the
seed can check the draw. The rate follows the rule's record:

- it starts at one in ten;
- two disagreements in the last five audits raise it to one in four;
- five agreements in a row bring it back, and ten more lower it to one in twenty;
- five disagreements while it is raised suspend the rule, and its items go back to people.

The scheme follows acceptance sampling in ANSI/ASQ Z1.4.

## How the rules fail

The rules read words, not meaning, and lean toward a person when unsure.

| What is detected | How it can be wrong |
|---|---|
| A claim about a document, from its citation or a reporting verb | "The board adopted a budget" has no reporting verb, so it is treated as a background claim |
| A computed number, from its derivation or the vocabulary of statistics | A count the dataset itself states may be asked for a derivation |
| An adverse claim, from strong and weak words near a name | Misses criticism phrased without such words, and names with nothing to mark them as names |
| An absence, from "no", "there is no", "has not" | Catches claims about what a document omits |
| Independent origin, from hashes, addresses and publishers | Cannot see that one source quotes another unless the record says so |
| Figures, compared as digits | Units and scale are not compared: "4.2 million" does not match "4,200,000" |
| A passage that carries a claim, by shared words | A passage can share the words and not support the claim. That is what the sample is for |
