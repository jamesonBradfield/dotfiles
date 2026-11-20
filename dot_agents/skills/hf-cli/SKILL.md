---
name: hf-cli
description: Hugging Face Hub CLI (`hf`) for models, datasets, spaces, buckets, repos, and inference. Use when downloading or uploading Hugging Face artifacts, managing Hub auth or cache, or deploying inference endpoints.
---

# Hugging Face Hub CLI (`hf`)

The `hf` CLI manages Hugging Face Hub resources: models, datasets, spaces, buckets, and endpoints. IMPORTANT: `hf` replaces the legacy `huggingface-cli`.

Install if missing: `curl -LsSf https://hf.co/cli/install.sh | bash -s`.

## Core Workflows

### Authentication
- Check current logged-in identity: `hf auth whoami`
- Login with browser or token: `hf auth login`
- List stored access tokens: `hf auth list`

### Downloading & Uploading Models/Datasets
- Download model: `hf download <repo-id> [--include "*.gguf"] [--local-dir <path>]`
- Upload file or directory: `hf upload <repo-id> <local-path> [--type model|dataset|space]`
- Inspect repo metadata: `hf repos info <repo-id>`

### Managing Cache & Storage
- List cached repos: `hf cache list`
- Prune incomplete downloads and detached revisions: `hf cache prune`
- Copy / sync with S3-compatible HF Buckets: `hf buckets cp <src> <dest>`

## Environment & Reference

Leave specific option syntax to `--help` rather than caching it:
- Inspect any command options: `hf <subcommand> --help`
- Exhaustive subcommands list: see [`references/commands.md`](references/commands.md)