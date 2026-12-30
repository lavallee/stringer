// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import {suggestApproach} from '@/logic/reporting-approach'

test('routing honors an explicit reporting plan and the evidence on this question', () => {
	const record = {id:'F2',support:{record_authority:{limit:'The final ledger is still needed.'}}}
	const question = {text:'What was the passenger count at East?',evidence:[]}
	assert.equal(suggestApproach(question,[record]).route,'replicate')
	assert.equal(suggestApproach({...question,resolves_via:['interview duty manager']},[record]).route,'interview')
	assert.equal(suggestApproach({...question,resolves_via:['obtain subject response and right of reply']},[]).route,'response')
	assert.match(suggestApproach({...question,evidence:[{sources:['F2']}]},[record]).reason,/F2.*final ledger/)
	assert.equal(suggestApproach({text:'Which rival explanation fits?'},[]).route,'rival')
})
