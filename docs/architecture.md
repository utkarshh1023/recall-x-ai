# Architecture

```mermaid
flowchart TB
  UI[React frontend] -->|HTTPS, JWT| API[FastAPI]
  API --> AUTH[Authentication, rate limits, ownership check]
  AUTH --> UP[Upload: validate type and size, hash, store]
  UP --> JOBS[(Job queue table)]
  JOBS --> W[Background worker]
  subgraph Ingestion
    W --> PARSE[Parsers: PDF, DOCX, CSV, HTML, text]
    W --> OCR[OCR: RapidOCR]
    W --> ASR[Speech: Silero VAD, Whisper, speaker diarization]
    PARSE --> CLEAN[Normalise, detect language, extract metadata]
    OCR --> CLEAN
    ASR --> CLEAN
    CLEAN --> CHUNK[Semantic chunking]
    CHUNK --> EMB[Embeddings]
    CHUNK --> NLP[NER, relations, keywords, category]
  end
  EMB --> QD[(Qdrant: chunk and memory vectors)]
  CHUNK --> PG[(PostgreSQL: documents, chunks, full-text index)]
  NLP --> KG[(PostgreSQL: entities, relationships)]
  AUTH --> ASK[Assistant and agents]
  ASK --> UND[Query understanding and expansion]
  UND --> HYB[Hybrid search and rank fusion]
  QD --> HYB
  PG --> HYB
  KG --> UND
  HYB --> RR[Cross-encoder reranking] --> GATE[Answerability gate] --> CTX[Context assembly]
  MEM[(Approved memories)] --> CTX
  CTX --> GEN[LLM or extractive answer] --> VAL[Citation validation] -->|server-sent events| UI
```

## Components and data flow

| Component | Input → output | Where |
|---|---|---|
| Frontend | user actions → API calls; reads a stream of events for answers | `frontend/src` |
| API | HTTP → ownership check → service → JSON | `app/api` |
| Validation | bytes → real file type, or a refusal | `app/ingestion/validation.py` |
| Job queue | a row per document; `SELECT … FOR UPDATE SKIP LOCKED` | `app/services/documents.py` |
| Parsers | file → blocks with page, heading or timestamp | `app/ingestion/parsers.py`, `audio.py`, `web.py` |
| Chunker | blocks → passages that never cross a page or heading | `app/ingestion/chunking.py` |
| Embeddings | text → 384 numbers; the model version is part of the collection name | `app/embeddings/engine.py` |
| Vector store | every call takes a `user_id` and filters by it | `app/embeddings/store.py` |
| Knowledge graph | passages → entities and evidence-backed edges | `app/knowledge_graph` |
| Memory engine | user-approved statements → recall, merge, supersede | `app/memory/engine.py` |
| RAG | question → plan → passages → answer → checked citations | `app/rag` |
| Agents | a bounded loop over read-only tools → answer or proposal | `app/agents/runtime.py` |

**A file.** Upload checks the bytes, hashes them, saves the file under a random name and adds a job. The request ends in
milliseconds. The worker extracts, normalises, chunks and embeds. Only then does it write, so no database transaction stays open
during slow model work. If the process dies, the job is picked up again.

**A question.** See [rag-pipeline.md](rag-pipeline.md).

## Two ways to run

| | Lite | Server |
|---|---|---|
| For | your laptop, demos, tests | several users, a real deployment |
| Database | SQLite, FTS5 (BM25) | PostgreSQL 16, GIN full-text index |
| Vectors | Qdrant inside the process | Qdrant server |
| Worker | a thread | its own container; add more to go faster |
| Rate limits | in memory | Redis |

The code is the same. Only the connection settings differ, and CI runs the tests on both.

## Decisions you may be asked to defend

- **Relational graph instead of Neo4j.** A personal graph has thousands of nodes and needs two or three hops. Recursive SQL does
  that, and an edge disappears in the same transaction as the document that produced it. Neo4j would add a second database to
  run, back up and keep consistent. It becomes worthwhile for deep path queries over millions of edges.
- **A jobs table instead of Celery.** The job and the document are saved in one transaction, so neither can exist without the
  other. The limit is throughput: thousands of jobs per second would need a real broker.
- **No LangChain.** The RAG package is about 700 lines, each step is testable, and nothing is hidden. A framework would help with many
  third-party integrations, which this project does not have.
- **LLM behind one method.** `stream(messages)` is all a provider implements. Ollama and any `/v1/chat/completions` server are
  included, and the product still works with none.
- **Synchronous Python.** The heavy work is CPU or GPU bound, so async would not make it faster. FastAPI runs the handlers in threads.
