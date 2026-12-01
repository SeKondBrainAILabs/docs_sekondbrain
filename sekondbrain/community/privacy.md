---
title: Privacy Policy
---

# Privacy Policy

SeKondBrain Community Edition is local-first software for personal AI-agent
memory. The community build is designed to run on your machine and keep
your data under your control.

## What SeKondBrain keeps on your machine

SeKondBrain keeps memory records, namespaces, chats, artifacts, configuration,
indexes, and operational metadata on your local machine. By default:

- Database data is stored under `~/.kemory-community/data/pgdata/`.
- Artifacts are stored under `~/.kemory-community/artifacts/`.
- Configuration is stored under `~/.kemory-community/`.

If you opt into an external Postgres database, your database provider's
own privacy and security practices apply to that database.

## What SeKondBrain sends out

SeKondBrain Community Edition does not include hosted telemetry.

The community build may send data to external services only when needed
for features you configure:

- Groq or Vertex AI receives prompts and related context for model-backed
  features only when you select that provider and supply its API key.
- A configured llama.cpp endpoint receives the same prompts. It stays local
  only when that endpoint is operated on infrastructure you control.
- Hugging Face may be contacted on first run to download the default local
  embedding model, `BAAI/bge-small-en-v1.5`.
- If you configure a non-default embedding or model provider, requests are
  sent to that provider according to the provider settings you choose.

SeKondBrain does not send your local memories, chats, or artifacts to the hosted
SeKondBrain service.

## API keys

API keys are used only for the providers you configure. Do not share your
local SeKondBrain configuration directory with untrusted users.

## Logs

Logs may contain request metadata, error details, and local diagnostic
information. Avoid sharing logs publicly if they may include private content
or secrets.

## Contact

For privacy questions, open a GitHub Discussion:
https://github.com/SeKondBrainAILabs/kemory-community/discussions

For security issues, email security@sekondbrain.ai instead of opening a
public issue.
