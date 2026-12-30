// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import { activityAfter,activityCursor,deskReview,deskChanges,extendReceipt,questionIndex,relatedQuestions,reviewRecord } from '@/logic/desk-review'
const sample = {
	notebook:{draft_versions:[{version:'v1',sha256:'one'},{version:'v2',sha256:'two'}]},draft:{version:'v1'},
	questions:[{id:'Q1',status:'open',text:'Private words',answer_revisions:[],evidence:[{anchor:'abc',text:'Private words'}],
		reporting:[{id:'R1',steps:[]}]}],claims:[{id:'C1',status:'asserted',corroboration:0}],
	sources:[{id:'F1',grade:'C',independence:'self-reported',assessment_key:'old',title:'Private words'}],
}
test('Standing compares independent evidence changes and retains revision destinations',()=>{
	const old=deskReview(sample), next=structuredClone(sample)
	assert.ok(!JSON.stringify(old).includes('Private words'))
	assert.deepEqual(deskChanges(old,deskReview(next)),[])
	next.draft.version='v2'
	next.questions[0].evidence=[{anchor:'def'}]
	next.questions[0].reporting[0].steps.push({kind:'reply'})
	next.claims[0].exposure='refuted'
	next.sources[0].assessment_key='new'
	const diff=deskChanges(old,deskReview(next))
	assert.deepEqual(diff.map(c=>c.kind),['claim','draft','question','assignment','source'])
	assert.equal(diff[1].from,'v1')
	assert.equal(diff[2].note,'def')
	assert.match(diff[2].text,/removed/)
	assert.match(diff[4].text,/assessment revised/)
})
test('disappeared records remain labeled and never link as if still present',()=>{
	const old=deskReview(sample)
	assert.ok(deskChanges(old,[]).every(c=>c.removed))
})

test('return view follows both prior and current question references without equating evidence and subject citations',()=>{
	const initial=structuredClone(sample)
	initial.questions[0].answer='Reported [C1].'
	initial.claims[0].sources=['F1']
	const before=deskReview(initial)
	const next=structuredClone(initial)
	next.questions[0].answer=''
	next.claims[0].sources=[]
	next.claims[0].about=['F1']
	next.sources[0].grade='B'
	const now=deskReview(next), changes=deskChanges(before,now)
	assert.deepEqual(changes.map(c=>c.text),['Evidence citations · removed F1','Subject citations · added F1','Grade C → B'])
	assert.deepEqual(relatedQuestions(changes[2],questionIndex(before,now)),['Q1'])
	assert.deepEqual(deskChanges(reviewRecord(before,now,changes[2]),now).map(c=>c.kind),['claim','claim'])
})

test('intermediate rulings survive a round trip and same-second timestamps',()=>{
	const grade={op:'source.grade',at:'2026-11-18T05:00:00Z',ref:'F2',by:'human:editor'}
	const before=[{...grade,text:'C'}], cursor=activityCursor(before)
	const after=[...before,{...grade,text:'C to B'},{...grade,op:'source.read'},{...grade,text:'B to C'}]
	assert.deepEqual(activityAfter(after,cursor).map(e=>e.text),['C to B','B to C'])
	assert.equal(activityAfter([],cursor),null)
	assert.equal(activityAfter([{...grade,ref:'F3'}],cursor),null)
	assert.equal(activityAfter([{...grade,text:'A rewritten ruling'}],cursor),null)
	assert.deepEqual(activityAfter(after,activityCursor(after)),[])
})

test('a changed question or reporting plan is visible without saving its wording locally',()=>{
	const before=deskReview(sample), next=structuredClone(sample)
	Object.assign(next.questions[0],{text:'A narrower private question?',resolves_via:['Signed ledger'],reopen_when:['New count arrives']})
	const rows=deskReview(next)
	assert.ok(!JSON.stringify(rows).includes('narrower private'))
	assert.deepEqual(deskChanges(before,rows).map(c=>c.text),['Question wording revised','Where to look for an answer changed','Conditions for reopening changed'])
	const old=before.map(row=>{const {wording,surfaces,triggers,...rest}=row;return rest})
	assert.deepEqual(deskChanges(old,rows),[])
	const extended=extendReceipt(old,rows)
	assert.equal(extendReceipt(extended,rows),extended)
	assert.equal(deskChanges(extended,deskReview(sample))[0].text,'Question wording revised')
})
