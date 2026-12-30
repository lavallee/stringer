// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import { compareText } from '@/logic/compare-text'

test('the same manuscript pair produces stable edit coordinates and exact text',()=>{
	const a='North had 34 riders. East was unmeasured.\n',b='North had 23 riders. East was unmeasured.\n'
	const change=compareText(a,b)
	assert.deepEqual(compareText(a,b),change)
	assert.equal(change.unit,'word')
	assert.equal(change.parts.filter(p=>!p.added).map(p=>p.value).join(''),a)
	assert.equal(change.parts.filter(p=>!p.removed).map(p=>p.value).join(''),b)
})
test('large manuscripts use line changes without imposing a timer',()=>{
	const a='Unchanged.\n'.repeat(8000)
	const b=a+'New line.\n'
	const result=compareText(a,b)
	assert.equal(result.unit,'line')
	assert.equal(result.parts.at(-1).value,'New line.\n')
})
