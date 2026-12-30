// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import {editPassages} from '@/logic/edit-passages'

test('the phone reader pairs adjacent replacement parts and preserves exact words',()=>{
	const parts=[{value:'North had '},{value:'34',removed:true},{value:'23',added:true},{value:' riders. '},{value:'East was missing.',added:true}]
	const [first,last]=editPassages(parts)
	assert.deepEqual([first.before,first.removed,first.added,first.after],['North had ','34','23',' riders. '])
	assert.equal(last.before,' riders. ')
	assert.equal(last.removed,'')
	assert.equal(last.after,'')
})
test('only surrounding context is clipped',()=>{
	const edits=editPassages([{value:'ab'.repeat(100)},{value:'X'.repeat(200),removed:true},{value:'cd'.repeat(100)}])
	assert.equal(edits[0].removed.length,200)
	assert.equal(edits[0].before.length,96)
	assert.ok(edits[0].leading && edits[0].trailing)
	assert.deepEqual(editPassages([{value:'same'}]),[])
})

test('reference and figure filters use changed words, including edits inside a citation',()=>{
	const known=new Set(['C1','C2','T1'])
	const [ref]=editPassages([{value:'The count [C'},{value:'1',removed:true},{value:'2',added:true},{value:'] was 34.'}],known)
	assert.deepEqual(ref.refs,['C1','C2'])
	assert.equal(ref.figures,false)
	const [number]=editPassages([{value:'[T1] counted '},{value:'34',removed:true},{value:'23',added:true},{value:' people.'}],known)
	assert.equal(number.figures,true)
	assert.deepEqual(number.refs,[])
})
