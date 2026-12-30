// They pin the behaviour of the logic the interface keeps in TypeScript.
import { test } from 'vitest'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { Markdown } from '@/logic/markdown'
import { notebookRefs, quotedMarkdown } from '@/logic/prose-refs'

function render(text) {
	return renderToStaticMarkup(createElement(Markdown,{transforms:[notebookRefs({known:id=>id==='A4'||id==='T1'})]},text))
}
test('references in prose work without touching existing Markdown links or code', () => {
	const html=render('A4, [C1, verified], [T1§coverage] and `[A4]`. [A4](https://example.invalid/A4).')
	assert.match(html,/<a href="#ref-A4">A4<\/a>/)
	assert.match(html,/<a href="#ref-C1">C1<\/a>/)
	assert.match(html,/<a href="#ref-T1%C2%A7coverage">T1§coverage<\/a>/)
	assert.match(html,/<code>\[A4\]<\/code>/)
	assert.match(html,/<a href="https:\/\/example.invalid\/A4">A4<\/a>/)
})
test('a quoted extraction round-trips punctuation, whitespace and apparent references', () => {
	const text='  ## Meter *reading* [A4]\n~~~\n> The exact words.\n'
	const html=render(quotedMarkdown(text))
	assert.ok(html.includes('<code class="language-quotation">'+text.replace('>','&gt;')+'\n</code>'))
	assert.ok(!html.includes('<a '))
})

test('a grouped citation preserves the second source and the reporter’s qualifier',()=>{
	const html=render('Both records [A4, T1§coverage; C404, disputed] explain the gap.')
	assert.match(html,/<a href="#ref-A4">A4<\/a>, <a href="#ref-T1%C2%A7coverage">T1§coverage<\/a>; <a href="#ref-C404">C404<\/a>, disputed/)
})

// The real case: a note about a school budget quarter linked to question Q2.
function renderKnowing(text, ids) {
	return renderToStaticMarkup(createElement(Markdown,{transforms:[notebookRefs({known:id=>ids.includes(id)})]},text))
}
test('a quarter and a year are not a question', () => {
	const ids=['Q1','Q2','Q3','C3','A9']
	for (const text of ['Spending rose in Q2 2024.','In FY Q1 the board met.','FY2024 Q3 closed.',"Q3 '24 was flat.",'Q2/2024 figures.','Q2 FY24 figures.','C3 2024 data.']) {
		assert.ok(!renderKnowing(text,ids).includes('<a '),text)
	}
	assert.match(renderKnowing('See Q2 and [Q2] 2024, and Q3.',ids),/<a href="#ref-Q2">Q2<\/a> and <a href="#ref-Q2">Q2<\/a> 2024, and <a href="#ref-Q3">Q3<\/a>/)
	assert.match(renderKnowing('As [A9§minutes] says.',ids),/<a href="#ref-A9%C2%A7minutes">A9§minutes<\/a>/)
	assert.ok(!renderKnowing('ABC12 and 3Q2 and Q2x.',ids).includes('<a '))
	// Inside a citation group, a later id-like word followed by a year is not linked.
	assert.match(renderKnowing('[C3, the Q2 2024 report]',ids),/<a href="#ref-C3">C3<\/a>, the Q2 2024 report/)
})

test('the renderer keeps react-markdown\'s safety: raw HTML is text and unsafe addresses are dropped', () => {
	const html=renderToStaticMarkup(createElement(Markdown,{},'<b>x</b> [l](javascript:alert(1)) [m](mailto:a@b) [r](/rel)\n\n| a | b |\n|:-|-:|\n| 1 | 2 |\n\n- [x] done'))
	assert.match(html,/&lt;b&gt;x&lt;\/b&gt;/)
	assert.match(html,/<a href="">l<\/a> <a href="mailto:a@b">m<\/a> <a href="\/rel">r<\/a>/)
	assert.match(html,/<th style="text-align:left">a<\/th><th style="text-align:right">b<\/th>/)
	assert.match(html,/<li class="task-list-item"><input type="checkbox" disabled="" readOnly="" checked=""\/> done<\/li>/)
})
