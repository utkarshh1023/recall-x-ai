# RecallX AI

**Ask your own files a question and see the exact line the answer came from.**

RecallX is a personal knowledge system. It reads PDFs, Word files, notes, spreadsheets, photos, recordings and web articles,
finds the right passages by meaning and by exact words, answers with checked citations, and says "I couldn't find enough
information" when your files don't contain the answer.

![Assistant with citations](screenshots/assistant.png)

| Overview | Knowledge graph | Agents and insights |
|---|---|---|
| ![](screenshots/dashboard.png) | ![](screenshots/graph.png) | ![](screenshots/agents.png) |

## Start it

**Windows, without Docker** (one process, one port, SQLite and embedded Qdrant):

1. Install [Node.js 22](https://nodejs.org) (it builds the interface once), then double-click `setup.bat`. It installs Python 3.12 and the packages into this folder and downloads the search models. About 2 GB, once.
2. Double-click `start.bat`. Your browser opens at <http://localhost:8000>. If another app uses that port, RecallX takes the next free one and prints it.
3. Create an account, press **Add**, and drop in the files from `datasets/samples`.

**In VS Code:** open the folder and choose **Terminal > Run Build Task** (Ctrl+Shift+B). It runs setup, then starts the app.
Later, choose **Terminal > Run Task > RecallX: Start**. To stop it, click the terminal and press Ctrl+C.

**Linux or macOS:** the same scripts run with PowerShell 7 (`pwsh scripts/setup.ps1`), or use Docker.

**Docker** (PostgreSQL, Qdrant server, Redis, separate worker):

```bash
cp .env.example .env          # then fill in SECRET_KEY and POSTGRES_PASSWORD
docker compose up -d --build
```

Open <http://localhost:8080>.

**Put it online.** On an Ubuntu server with 8 GB of memory, `./deploy.sh` installs everything and prints an HTTPS address, with or without a
domain. On Render, choose New > Blueprint and pick this repository. Steps: [docs/deployment.md](docs/deployment.md).

**Add a language model.** RecallX works without one by quoting sentences. To get written answers, install
[Ollama](https://ollama.com), run `ollama pull llama3.2:3b`, then choose Ollama and `llama3.2:3b` under Settings. Hosted models
work through any `/v1/chat/completions` API: see `.env.example`.

**Audio** needs one extra download: `setup.bat -Speech`.

## What it does

- **Import**: PDF (with OCR for scans), DOCX (headings and tables), TXT, Markdown, CSV, images, audio with timestamps and speaker
  labels, SRT/VTT transcripts, web articles. Exact duplicates are caught by content hash.
- **Ask**: hybrid retrieval, cross-encoder reranking, streamed answers, follow-up questions, time phrases such as "last month",
  and a citation check that removes invented references and flags claims the source does not support.
- **Remember**: five kinds of memory with source, confidence, duplicates, links and history. Agents only suggest; you approve.
- **Connect**: a knowledge graph of people, organizations, technologies, projects and concepts, with evidence for every edge.
- **Understand**: categories, topics, near-duplicates, contradicting numbers, recommendations.
- **Control**: export, retention, hard delete, and no administrator access to content.

## How it works

```mermaid
flowchart LR
  F[Files, notes, URLs] --> P[Parse, OCR, speech to text] --> C[Semantic chunks] --> E[Embeddings]
  E --> Q[(Qdrant)]
  C --> S[(PostgreSQL: text, full-text index, graph, memories)]
  U[Question] --> H[Dense + keyword search] --> R[Cross-encoder] --> G{Good enough?}
  Q --> H
  S --> H
  G -- no --> N[Say so, show closest documents]
  G -- yes --> L[LLM or quoted sentences] --> V[Check every citation] --> A[Answer]
```

Details: [architecture](docs/architecture.md) · [RAG pipeline](docs/rag-pipeline.md) · [ML models](docs/ml-models.md) ·
[database](docs/database.md) · [security](docs/security.md) · [API](docs/api.md)

## Measured results

34 short documents and 86 questions written for this project, on a 2-thread CPU. Small on purpose, so read the
[full report](docs/evaluation-report.md) with its confidence intervals before quoting a number.

| | MRR | Right document in top 3 |
|---|---|---|
| Keyword search | 0.82 | 89% |
| Semantic search (bge-small) | 0.87 | 94% |
| Hybrid | 0.90 | 96% |
| Hybrid + cross-encoder | 0.93 | 97% |

Of 70 questions the files can answer, 84% of the quoted answers contain the expected fact and 86% of the cited documents are right.
Of 16 they cannot answer, it declines 9, answers 5 with a "not a sure match" warning, and gets 2 wrong without one.

Reproduce everything: `python -m ml.evaluation.run_all` (from the repository root, inside the environment).

## Tests

```bash
cd backend
python -m pytest                        # fast: small stand-ins replace the neural models
RUN_MODEL_TESTS=1 python -m pytest      # the same suite on the real models
```

The suite also runs against PostgreSQL and a Qdrant server; see `tests/conftest.py` and `.github/workflows/ci.yml`.

## Honest limits

- The embedding, reranking, NER, OCR and speech models are pretrained. Trained here: the category classifier and the small
  model that decides whether there is enough evidence.
- Quality with an LLM has not been benchmarked. The published numbers are for quoted answers.
- Hinglish questions ("iski skills kya hai") are understood through a small dictionary, not a translator.
- NER, relations and memory suggestions work for English. Other languages get search and answers, but a multilingual embedding
  model (`intfloat/multilingual-e5-small`) should be configured first.
- The citation check measures relevance and compares numbers. It does not detect a negated claim.

## Layout

```
backend/app      api, core, models, schemas, ingestion, nlp, embeddings, rag, memory, knowledge_graph, agents, llm, services
backend/tests    unit, API, isolation, ingestion, RAG and model tests
ml               training and evaluation (classification, reranking, retrieval, RAG, insights)
frontend         React, TypeScript, Tailwind, Motion, Recharts, React Flow
datasets         sample files, evaluation set, classifier training data
experiments      results as JSON; MLflow runs are local
docs             design documents and study plan
```

New to the code? Follow the [six-week study plan](docs/roadmap.md).
