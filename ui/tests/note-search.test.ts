// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import {matchesNote,noteCitations} from '@/logic/note-search'
import {suggestApproach} from '@/logic/reporting-approach'

test('a source ID looks up actual citations, while text and title searches find phrases',()=>{
	const sources=new Map([['A10',{title:'Published funding formula'}]])
	const note={text:'A1 was mentioned during the budget hearing.',date:'2026-11-18',sources:['A10']}
	assert.equal(matchesNote(note,' a1 ',sources),false)
	for(const query of ['A10','FUNDING formula','budget hearing','11-18','']) assert.equal(matchesNote(note,query,sources),true)
})

test('a literature question starts with original studies and respects an explicit interview plan',()=>{
	const q={text:'What does the published research say about a four-day school week?',evidence:[]}
	assert.equal(suggestApproach(q,[]).material,'studies')
	assert.equal(suggestApproach({...q,resolves_via:['interview a firsthand witness']},[]).route,'interview')
})

test('the source index counts distinct notes and sorts tied IDs numerically',()=>{
	assert.deepEqual(noteCitations([{sources:['A10','A10','A2','F1']},{sources:['F1']}]),[['F1',2],['A2',1],['A10',1]])
})
