// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import {compareReceipts} from '@/logic/receipt-review'
import {answerSourceLinks, corroborationLabel} from '@/logic/claim-review'

test('a missing older receipt preserves the newer evidence and does not imply a changed ruling',()=>{
	const now={C1:{status:'verified',corroboration:0}}
	assert.deepEqual(compareReceipts(null,now,['C1']).partial,['C1'])
	assert.deepEqual(compareReceipts({C1:{status:'verified'}},now,['C1']).partial,['C1'])
	assert.deepEqual(compareReceipts({C1:{status:'asserted'}},now,['C1']).different,['C1'])
	assert.deepEqual(compareReceipts({},now,['C1']).different,['C1'])
	assert.deepEqual(compareReceipts({C1:{corroboration:0,status:'verified'}},now,['C1']).same,['C1'])
})

test('a subject remains separate from support even when another claim uses it as evidence',()=>{
	const sources=[{id:'F1'},{id:'T1'},{id:'F2'}]
	const claims=[{id:'C1',sources:['F1','F1'],about:['T1']},{id:'C2',sources:['T1','F404'],about:[]}]
	const links=answerSourceLinks(['F2','C1','C2'],claims,sources)
	assert.deepEqual(links.direct,[sources[2]])
	assert.deepEqual(links.missing,['F404'])
	assert.equal(links.sources.length,3)
	assert.deepEqual(links.linked.find(x=>x.id==='T1'),{id:'T1',source:sources[1],subject:['C1'],evidence:['C2']})
	assert.match(corroborationLabel(null,['T1'],[]),/inapplicable/)
	assert.equal(corroborationLabel(0,[],['F1']),'0 independent sources')
	assert.match(corroborationLabel(undefined),/unavailable/)
})

import {citedProse,quotedMarkdown} from '@/logic/prose-refs'
test('literal IDs in a quoted extraction, code or a link address cannot supply evidence',()=>{
	const prose=citedProse(quotedMarkdown('Example [C1] ~~~ literal.')+'\n\n[F1](<?q=Q1&read=claim:C1>) and `C1`.')
	assert.match(prose,/\[F1\]/)
	assert.doesNotMatch(prose,/C1|Q1/)
	assert.match(citedProse('> ~~~ quotation\n> [C2]\nOutside [F2]'),/F2/)
})
