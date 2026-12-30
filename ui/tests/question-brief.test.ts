// They pin the behaviour of the logic the interface keeps in TypeScript.
import assert from 'node:assert/strict'
import { test } from 'vitest'
import { answerBands } from '@/logic/question-brief'

test('reads explicit author bands and retains qualifiers, caveats and citations', () => {
	const text = 'Banded. DIRECT (this question): finding [C1]. ADJACENT: context [A2]. UNRESOLVED: scope gap. Confidence: low; coverage: one place.'
	assert.deepEqual(answerBands(text), {direct:'(this question): finding [C1].', adjacent:'context [A2].', unresolved:'scope gap.', qualifications:'Confidence: low; coverage: one place.'})
})
test('uses full answer for ordinary prose, ambiguous bands and incomplete bands', () => {
	for (const text of ['', 'DIRECT: named in a quotation.', 'Banded. DIRECT: x ADJACENT: y', 'Banded. DIRECT: x ADJACENT: y DIRECT: duplicate UNRESOLVED: z', 'Banded. DIRECT: x ADJACENT: y UNRESOLVED: Confidence: low']) assert.equal(answerBands(text), null)
})
