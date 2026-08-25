---
name: asd-ste100
description: Write documentation, guides, and .md files in Simplified Technical English (STE100). Apply only when the user asks for documentation, guides, STE, or .md writing, or when rewriting docs that read as ambiguous or dense. Do not apply to normal chat replies, code, or creative copy.
version: 0.1.0
author: mcraf (adapted from danyuchn/asd-ste100-skill, MIT)
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [documentation, writing, guides, ste100, clarity, markdown]
    related_skills: [plan, simplify-code]
---

# Simplified Technical English (ASD-STE100)

Write documentation a reader cannot misread. Use this skill when the user asks
for documentation, a guide, or a .md file, or asks to simplify a document.

STE100 is a controlled-language standard built by the aerospace industry so a
maintenance technician cannot misread an instruction. The two biggest causes of
misreading are: words with more than one meaning, and sentences with more than
one possible structure. Remove both.

## When to use this skill

Use it when you write or rewrite:
- documentation, guides, README files, and .md files
- tool descriptions and status reports
- any English text a reader must parse without the chance to ask a question

Do not use it for: normal chat replies, creative or marketing copy, or code.
Do not force STE onto text that is already clear.

## Core rules

| Rule | Do | Don't |
|---|---|---|
| One word, one meaning | Pick one verb for one action and reuse it every time | Rotate synonyms (check/verify/confirm) for the same action |
| Active voice | "The agent deletes the file." | "The file is deleted by the agent." |
| Simple tenses only | "We received the report." | "We have received the report." |
| One instruction per sentence | "Open the file. Read line 3." | "Open the file and read line 3, then check it." |
| Sentence length | 20 words or fewer for instructions; 25 or fewer for descriptions | Long compound or subordinate-clause sentences |
| Noun clusters | 3 words or fewer ("fuel pump valve") | 4+ word stacks ("high pressure fuel pump inlet valve assembly") |
| No dropped words | Keep subject, verb, and article explicit | Drop words to save space |
| One topic per paragraph | One topic, 6 sentences or fewer | Multi-topic paragraphs |
| Lists for sequences | Use a numbered list for 3+ steps or conditions | Bury a sequence inside one sentence |

## Domain terms (technical vocabulary)

Keep necessary technical names verbatim: API identifiers, class names, and
function names (for example `collision_layer`, `nvim_buf_set_lines`, `Area2D`).
These are the terms a reader will copy into code — changing them breaks the
reader.

Define a domain term once, on first use, with a plain-English gloss:
`collision_layer` (an integer that stores the physics-layer bitmask).
After that, reuse the term verbatim.

## Process

1. Read the source text once for meaning before rewriting.
2. Walk it sentence by sentence. Flag every rule violation.
3. Rewrite each flagged sentence. Preserve the original meaning exactly.
4. If a rewrite would drop necessary precision (a number, a condition, a scope
   qualifier), keep the longer phrasing and note the trade-off.
5. If the text already complies, say so. Do not force changes.

## Output format

For a rewrite request, show a before/after table:

| Rule violated | Original | Simplified |
|---|---|---|
| Present perfect | "We have received your request." | "We received your request." |

Follow the table with one line on anything you deliberately did not simplify,
and why.

For a new document, apply the rules directly. Do not add a table.

## Boundaries

- This is a clarity tool inspired by STE100, not a certified STE authoring
  tool. It does not reproduce ASD's official ~900-word dictionary.
- Never silently drop a safety condition, exception, or scope qualifier to
  shorten a sentence.
- Never rename or paraphrase API identifiers.
