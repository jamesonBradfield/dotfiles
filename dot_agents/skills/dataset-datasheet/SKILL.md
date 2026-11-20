---
name: dataset-datasheet
description: >
  Generate a Gebru et al. "Datasheet for Datasets" document. Use when the user says
  "datasheet", "dataset documentation", "document dataset", "Gebru", "dataset card",
  "data card", "dataset metadata", "training data documentation",
  "dataset transparency", "responsible AI documentation",
  "model card dataset section".
---

Produce a complete **Datasheet for Datasets** (Gebru et al. 2021) for the user's ML dataset. The datasheet is a structured markdown document covering motivation, composition, collection, preprocessing, uses, distribution, and maintenance — the standard documentation practice most venues now expect.

## Procedure

### 1. Identify the dataset

Ask the user for the path to their dataset file(s). Accept CSV, TSV, JSONL, or Parquet. If the user provides a directory, look for data files inside it. Confirm what you found before proceeding.

### 2. Auto-extract statistics

Run [`scripts/extract_dataset_stats.py`](scripts/extract_dataset_stats.py) against each data file:

```bash
python3 ~/.agents/skills/dataset-datasheet/scripts/extract_dataset_stats.py <path>
```

The script outputs JSON with: format, size, row count, schema, column types, distribution stats (category counts, text length percentiles, label balance), detected languages, and PII scan results (emails, phones, IPs). Capture this output — it populates the **Composition** and **Statistics Appendix** sections automatically.

### 3. Grill the user on what extraction cannot answer

Load the template at [`resources/datasheet_template.md`](resources/datasheet_template.md). For every field not filled by step 2, interview the user using the grilling format:

```
❓ **Q1** - **<question title>**: <question body>

➡️ <your recommended answer>
```

Batch questions by section. Ask the full frontier of a section in one round — never drip-feed single questions. Wait for answers before the next section. Seven sections means at most seven rounds, often fewer when sections share prerequisites.

The seven datasheet sections and their key questions:

| Section | Cannot be auto-extracted |
|---|---|
| **Motivation** | Purpose, creators, funders, prior uses |
| **Composition** | What instances represent, sampling strategy, missing data, confidentiality |
| **Collection Process** | Acquisition method, collectors, timeframe, consent/ethics review |
| **Preprocessing** | Cleaning steps, raw data availability, pipeline code |
| **Uses** | Intended tasks, out-of-scope uses, known unfairness risks |
| **Distribution** | Sharing venue, license, access controls, export restrictions |
| **Maintenance** | Maintainer, update cadence, errata process, deprecation plan |

Finding facts is your job. If a grilling question can be answered by inspecting the data (schema, distributions, file metadata), answer it yourself. Only ask the user for **decisions and context** you cannot look up.

### 4. Generate the datasheet

Assemble the final markdown document by filling the template with:
- Auto-extracted statistics from step 2
- User-provided answers from step 3
- YAML frontmatter (dataset name, version, date, creators)
- A **Statistics Appendix** with distribution tables and counts
- The Gebru et al. BibTeX citation (see [`references/gebru_et_al_2021.md`](references/gebru_et_al_2021.md))

Write the output to the user's project directory (e.g., `DATASHEET.md` alongside the dataset, or wherever they prefer). The document must be valid GitHub-flavored markdown.

### 5. Validate completeness

Run [`scripts/validate_datasheet.py`](scripts/validate_datasheet.py) against the generated file:

```bash
python3 ~/.agents/skills/dataset-datasheet/scripts/validate_datasheet.py <datasheet_path>
```

The script checks every required section and field. If gaps remain, report them to the user and ask for the missing answers. Iterate until the datasheet is complete.

Completion criterion: every required field answered, validation passes with zero gaps, and the user confirms the datasheet is accurate.
