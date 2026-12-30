// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import {readTrail, writeTrail, parseExtract, digestText, readerAddress, localPassage} from '@/logic/reading'

test('nested passage shares retain question, note and source context', () => {
	const url = new URL('https://example.invalid/?nb=quayside&q=Q1&note=abc')
	const trail = [{kind:'claim',id:'C2'}, {kind:'passage',id:'T1§coverage'}]
	writeTrail(url,trail)
	assert.deepEqual(readTrail(url.searchParams),trail)
	writeTrail(url,[])
	assert.equal(url.search,'?nb=quayside&q=Q1&note=abc')
})
test('unknown drawer references survive as unavailable until explicitly closed', () => {
	const query = new URLSearchParams('read=nonsense&read=foreign%3AT1')
	assert.deepEqual(readTrail(query),[{kind:'unavailable',id:'nonsense'},{kind:'unavailable',id:'foreign:T1'}])
})
test('an extraction reference carries a precise range and a digest of its version', async () => {
	const text='Two cafés. Two cafés.'
	const digest=await digestText(text)
	assert.equal(digest.length,64)
	assert.notEqual(await digestText(text+'!'),digest)
	const ref=parseExtract('A4@11-20.'+digest)
	assert.equal(text.slice(ref.start,ref.end),'Two cafés')
	for(const bad of ['A4@10-2.','A4@3-3.','../A4@0-1.','A4@0-99999999999999999999.']) assert.equal(parseExtract(bad+digest),null)
})

test('a pasted source link and its URLSearchParams encoding name the same history entry', () => {
	assert.equal(readerAddress('https://example.invalid/?read=source:T1'),readerAddress('https://example.invalid/?read=source%3AT1'))
})

test('quoted links retain the current note only for passages in this notebook', () => {
	const here='https://desk.invalid/?nb=quayside&q=Q3&note=abc'
	const path='?nb=quayside&q=Q1&read=passage:T1%C2%A7coverage'
	assert.deepEqual(localPassage(path,here),{kind:'passage',id:'T1§coverage'})
	for(const link of ['https://other.invalid/'+path,'/other'+path,path.replace('nb=quayside','nb=east'),path.replace('T1','A1')]) assert.equal(localPassage(link,here),null)
})

test('transcript links preserve the verified version only on its passage', () => {
	const url = new URL('https://desk.invalid/?nb=quayside&read=claim:C1&read=passage:T1%C2%A7coverage&pin=2-3.test')
	const trail=readTrail(url.searchParams)
	assert.equal(trail.at(-1).pin,'2-3.test')
	const target=localPassage(url.href,'https://desk.invalid/?nb=quayside&q=Q2')
	assert.deepEqual(target,trail.at(-1))
	writeTrail(url,trail.slice(0,-1))
	assert.equal(url.searchParams.has('pin'),false)
	writeTrail(url,trail)
	assert.equal(url.searchParams.get('pin'),'2-3.test')
})
