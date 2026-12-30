// A flip command, in the words a reporter would use for it.

const GROUPS = new Set(['claim', 'question', 'source', 'session', 'beat', 'forecast', 'commission', 'transcript', 'workflow', 'kind', 'ws', 'plugin', 'config', 'export'])

/** Shell-ish split: enough to pull the verb and first argument out of a command an agent ran. */
export function words(command: string): string[] {
	const out: string[] = []
	const re = /"((?:[^"\\]|\\.)*)"|'([^']*)'|(\S+)/g
	let m: RegExpExecArray | null
	while ((m = re.exec(command))) out.push(m[1] ?? m[2] ?? m[3])
	return out
}

const clip = (s: string, n = 90) => (s.length > n ? s.slice(0, n) + '…' : s)

export type Tally = 'searches' | 'captures' | 'grades' | 'reads' | 'claims' | 'notes' | 'ruled out'

/** What a step counts as, for the one-line digest of a run. */
export function tallyOf(command: string): Tally | null {
	const all = words(command.trim())
	const at = all.findIndex((w) => w === 'flip' || w.endsWith('/flip'))
	if (at < 0) return null
	let rest = all.slice(at + 1)
	while (rest[0] === '--notebook' || rest[0] === '--actor') rest = rest.slice(2)
	const [verb, sub] = rest
	if (verb === 'find') return 'searches'
	if (verb === 'add-source') return 'captures'
	if (verb === 'grade') return 'grades'
	if (verb === 'pass') return 'ruled out'
	if (verb === 'source' && sub === 'read') return 'reads'
	if (verb === 'claim' && sub === 'add') return 'claims'
	if (verb === 'question' && sub === 'note') return 'notes'
	return null
}

export function plain(command: string): { text: string; quiet?: boolean } {
	const all = words(command.trim())
	const at = all.findIndex((w) => w === 'flip' || w.endsWith('/flip'))
	if (at < 0) return { text: clip(command.trim(), 110), quiet: true }
	let rest = all.slice(at + 1)
	while (rest[0] === '--notebook' || rest[0] === '--actor') rest = rest.slice(2)
	const verb = rest[0] ?? ''
	const sub = GROUPS.has(verb) ? (rest[1] ?? '') : ''
	// The first thing that isn't an option or its value is what the command is about.
	const args = rest.slice(sub ? 2 : 1)
	const target = clip(args.find((w, i) => !w.startsWith('-') && !(args[i - 1]?.startsWith('--') && !['--load-bearing', '--json', '--extract', '--record'].includes(args[i - 1]))) ?? '')
	switch (verb) {
		case 'find':
			return { text: `Searching for leads: ${target}` }
		case 'add-source':
			return { text: `Capturing ${target}` }
		case 'extract':
			return { text: `Extracting the text of ${target}` }
		case 'grade':
			return { text: `Grading ${target}` }
		case 'pass':
			return { text: `Ruling out: ${target}` }
		case 'ask':
			return { text: `Asking for a synthesis: ${target}` }
		case 'recall':
			return { text: `Checking what we already hold: ${target}` }
		case 'decide':
			return { text: 'Recording a decision' }
		case 'log':
			return { text: `Noting: ${target}` }
		case 'claim':
			if (sub === 'add') return { text: `Asserting a claim: ${target}` }
			if (sub === 'list' || sub === 'exposure') return { text: 'Reading the claims', quiet: true }
			return { text: `${{ status: 'Changing the status of', test: 'Testing', verify: 'Verifying', stance: 'Taking a stance on', rival: 'Marking a rival to', source: 'Changing the sources of', supersede: 'Superseding' }[sub] ?? 'Updating'} ${target}` }
		case 'question':
			if (sub === 'add') return { text: `Opening a question: ${target}` }
			if (sub === 'list') return { text: 'Reading the questions', quiet: true }
			return { text: `${{ note: 'Landing evidence on', answer: 'Answering', close: 'Closing', dormant: 'Parking', reopen: 'Reopening', repose: 'Sharpening' }[sub] ?? 'Updating'} ${target}` }
		case 'source':
			if (sub === 'list') return { text: 'Reading the sources', quiet: true }
			if (sub === 'read') return { text: `Recording that it read ${target}` }
			return { text: `${{ recheck: 'Re-checking', retitle: 'Retitling', provenance: 'Recording the provenance of', pipeline: 'Classifying' }[sub] ?? 'Updating'} ${target}` }
		case 'session':
			return { text: sub === 'start' ? 'Opening a work session' : sub === 'end' ? 'Closing the work session' : 'Keeping the session record', quiet: true }
		default:
			return { text: `Reading the notebook (flip ${[verb, sub].filter(Boolean).join(' ')})`, quiet: true }
	}
}
