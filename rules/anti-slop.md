# Anti-slop: prose and code

Every agent follows this rule, Codex included. `ah` means `python3 .claude/agent-harness/bin/ah`.
`ah lint --words` prints the banned words, fillers and patterns. `ah lint <path>` finds the words,
the fillers and em dashes in Markdown and in code comments.

## Prose

Write docs, specs, rules and code comments in Simplified Technical English (ASD-STE100), because
not every reader is a native English speaker.

- One idea per sentence: 20 words or fewer for an instruction, 25 for a description.
- One word per concept. Pick the clear term and repeat it. Active voice, present tense.
- One topic per paragraph: three or four sentences, then a break.
- Exact field names, endpoints, paths and numbers.
- Facts only. No hedging, no filler sections, no thinking out loud.

Code, identifiers, commands, output, URLs and commit subjects stay as they are.

A reply to the user uses plain, natural language. The bans hold there too: no "it's not X, it's Y",
no puffery, no claim without its source, no closing summary, no emoji in headings, no em dash. A
middle dot, a bullet or an en dash is no separator: use a sentence, commas or labelled fields.

## Code

- **No adjective names:** `enhanced_`, `improved_`, `smart_`, `_v2`, `_new`, `_final`, `helper`,
  `utils`. Name what the thing does: `renew_lease`, `source_number`.
- **No defensive wrapping that hides.** A `catch` that returns null turns a bug into a silent wrong
  answer. Wrap the error with context, or let it go up.
- **No speculative abstraction:** a base class with one subclass, an option nothing sets, a
  parameter no caller passes. Build the second case, then extract.
- **No type in the name:** `config_dict`, `items_list_array`.
- **No emoji** in code, log lines, docstrings or commit messages.
- **No commented-out code and no `TODO: implement`.**
- **No reformat or rename outside the change.** Nobody can review 40 files for one fix.
- **No Markdown bold and no Markdown heading inside a source comment.**

## The test for a diff

Read the diff as if someone else wrote it. For each line, ask: does deleting it lose information? A
line that stays only because it "adds context" is slop. Delete it.
