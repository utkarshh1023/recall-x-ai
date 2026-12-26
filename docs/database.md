# Database

```mermaid
erDiagram
  USERS ||--o{ DOCUMENTS : owns
  USERS ||--|| USER_PREFERENCES : has
  USERS ||--o{ AUTH_TOKENS : has
  USERS ||--o{ MODEL_CONFIGURATIONS : chooses
  USERS ||--o{ CONVERSATIONS : has
  USERS ||--o{ SEARCH_HISTORY : has
  USERS ||--o{ AGENT_RUNS : starts
  USERS ||--o{ MEMORIES : approves
  USERS ||--o{ ENTITIES : has
  DOCUMENTS ||--o{ DOCUMENT_CHUNKS : "is split into"
  DOCUMENTS ||--o{ PROCESSING_JOBS : "is read by"
  DOCUMENTS ||--o{ INTERACTIONS : "is opened in"
  DOCUMENT_CHUNKS ||--o{ ENTITY_MENTIONS : contains
  ENTITIES ||--o{ ENTITY_MENTIONS : "appears in"
  ENTITIES ||--o{ RELATIONSHIPS : "source or target"
  DOCUMENT_CHUNKS ||--o{ RELATIONSHIPS : evidences
  MEMORIES ||--o{ MEMORY_SOURCES : "is backed by"
  DOCUMENTS ||--o{ MEMORY_SOURCES : supports
  MEMORIES ||--o{ MEMORY_LINKS : "is similar to"
  CONVERSATIONS ||--o{ MESSAGES : contains
  MESSAGES ||--o| FEEDBACK : receives
  DOCUMENTS {
    string id PK
    string user_id FK
    string content_hash "unique per user"
    string source_type
    string status
    string category
    string embedding_version
    json meta
  }
  DOCUMENT_CHUNKS {
    string id PK "also the Qdrant point id"
    string document_id FK
    int position
    text text
    int page
    float start_seconds
    bool injection_flag
  }
  MEMORIES {
    string id PK
    string kind
    string status "suggested, active, outdated"
    float confidence
    string superseded_by FK
  }
  RELATIONSHIPS {
    string id PK
    string predicate
    string method "dependency or cooccurrence"
    float confidence
    text evidence
  }
```

Models: `backend/app/models/tables.py`. Migrations: `backend/migrations`, applied with `python -m app.cli migrate`.
After changing a model: `python -m alembic revision --autogenerate -m "what changed"`, then read the generated file.

## Indexes

| Index | Serves |
|---|---|
| `documents (user_id, content_hash)` unique | duplicate detection, safe against two simultaneous uploads |
| `documents (user_id, created_at)` | library list, time filters |
| `document_chunks (document_id, position)` | reading a document in order |
| GIN on `to_tsvector('english', heading, text)` | keyword search on PostgreSQL |
| `chunk_fts`, an FTS5 table kept in step by triggers | keyword search on SQLite |
| `relationships (user_id, source_id)` and `(user_id, target_id)` | walking the graph in both directions |
| `processing_jobs (status, run_after)` | the worker's next job |
| `messages (conversation_id, created_at)`, `search_history (user_id, created_at)` | history, analytics |

## Qdrant

One collection for passages and one for memories, each named after the embedding model. The payload holds `user_id` (indexed as the
tenant key), `document_id`, `source_type`, `category` and `created_ts`. Text is not stored there. PostgreSQL is the source of truth and
the vectors can always be rebuilt.

## Retention and deletion

| Data | Kept until |
|---|---|
| Documents, memories | the user deletes them. Never automatic |
| Search history, conversations, agent runs | deleted by the user, or after the period chosen in Settings (the worker checks hourly) |
| Refresh tokens | 14 days; reset tokens 30 minutes, once |
| Audit log | kept by the operator. It holds actions, ids and IP addresses, never content |

Deleting a document removes its vectors, passages, mentions, edges, jobs, provenance, unapproved suggestions, agent runs that used it, and file. Quotes from it are
blanked in old conversations; the text of the old answers stays. Entities that no document mentions any more disappear. A backup still
contains deleted data until it expires.
