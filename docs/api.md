# API

While the server runs in development, try every endpoint at <http://localhost:8000/api/docs>. The full machine-readable description is in
[openapi.json](openapi.json). Send `Authorization: Bearer <access token>` with every request except those marked *public*.

```bash
curl -X POST localhost:8000/api/auth/login -H 'Content-Type: application/json' -d '{"email":"you@example.com","password":"..."}'
curl -X POST localhost:8000/api/search -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"query":"database connection limit"}'
```

Errors are `{"detail": "..."}`. 401 means signed out, 404 means missing **or not yours**, 422 invalid input, 429 too many requests.

`POST /api/chat` answers with server-sent events, one JSON object per `data:` line: `start`, `status`, `sources`, `delta` (text), then `done` with the stored, checked message, or `error`. Show the text from `done` at the end: invented citations are removed there.

## Auth

| | Path | |
|---|---|---|
| `POST` | `/api/auth/register` | Register *(public)* |
| `POST` | `/api/auth/login` | Login *(public)* |
| `POST` | `/api/auth/refresh` | Rotating refresh tokens: each works once *(public)* |
| `POST` | `/api/auth/logout` | Logout *(public)* |
| `POST` | `/api/auth/password/forgot` | Forgot *(public)* |
| `POST` | `/api/auth/password/reset` | Reset *(public)* |
| `POST` | `/api/auth/password/change` | Change |

## Documents

| | Path | |
|---|---|---|
| `POST` | `/api/documents/upload` | Queue files |
| `POST` | `/api/documents/note` | Note |
| `POST` | `/api/documents/url` | Url |
| `POST` | `/api/documents/samples` | Add the sample library |
| `GET` | `/api/documents` | List Documents |
| `GET` | `/api/documents/categories` | Categories |
| `GET` | `/api/documents/{document_id}` | Get Document |
| `PATCH` | `/api/documents/{document_id}` | Update |
| `DELETE` | `/api/documents/{document_id}` | Delete |
| `GET` | `/api/documents/{document_id}/related` | Related |
| `GET` | `/api/documents/{document_id}/file` | Download |
| `POST` | `/api/documents/{document_id}/reprocess` | Reprocess |

## Search

| | Path | |
|---|---|---|
| `POST` | `/api/search` | Search |
| `GET` | `/api/search/history` | History |
| `DELETE` | `/api/search/history` | Clear History |

## Chat

| | Path | |
|---|---|---|
| `POST` | `/api/chat` | Server-sent events |
| `GET` | `/api/conversations` | Conversations |
| `GET` | `/api/conversations/{conversation_id}` | Messages |
| `PATCH` | `/api/conversations/{conversation_id}` | Rename |
| `DELETE` | `/api/conversations/{conversation_id}` | Delete Conversation |
| `POST` | `/api/messages/{message_id}/feedback` | Feedback |
| `GET` | `/api/chat/suggestions` | Questions the library can answer |

## Memories

| | Path | |
|---|---|---|
| `GET` | `/api/memories` | List Memories |
| `POST` | `/api/memories` | Create |
| `GET` | `/api/memories/duplicates` | Duplicates |
| `POST` | `/api/memories/merge` | Merge |
| `PATCH` | `/api/memories/{memory_id}` | Update |
| `DELETE` | `/api/memories/{memory_id}` | Delete |
| `POST` | `/api/memories/{memory_id}/approve` | Approve |
| `POST` | `/api/memories/{memory_id}/supersede` | Supersede |

## Knowledge graph

| | Path | |
|---|---|---|
| `GET` | `/api/graph` | Graph |
| `GET` | `/api/graph/entities` | Entities |
| `GET` | `/api/graph/entities/{entity_id}` | Entity |
| `GET` | `/api/graph/path` | Path |

## Dashboard

| | Path | |
|---|---|---|
| `GET` | `/api/dashboard` | Dashboard |

## Insights

| | Path | |
|---|---|---|
| `GET` | `/api/insights/topics` | Topics |
| `GET` | `/api/insights/duplicates` | Duplicates |
| `GET` | `/api/insights/recommendations` | Recommendations |
| `GET` | `/api/insights/inconsistencies` | Inconsistencies |

## Analytics

| | Path | |
|---|---|---|
| `GET` | `/api/analytics` | Analytics |
| `GET` | `/api/analytics/evaluation` | The last offline benchmark, exactly as ml/evaluation wrote it |

## Agents

| | Path | |
|---|---|---|
| `POST` | `/api/agents/{agent}` | Run Agent |
| `GET` | `/api/agents/runs` | Agent Runs |

## Account

| | Path | |
|---|---|---|
| `GET` | `/api/account` | Me |
| `PATCH` | `/api/account` | Update Profile |
| `GET` | `/api/account/export` | Everything stored about the user, as JSON |
| `POST` | `/api/account/delete` | Delete Account |

## Settings

| | Path | |
|---|---|---|
| `GET` | `/api/settings` | Settings |
| `PATCH` | `/api/settings` | Update Settings |
| `PUT` | `/api/settings/model` | Set Model |

## Admin

| | Path | |
|---|---|---|
| `GET` | `/api/admin/overview` | Operational numbers and security events only |

## Health

| | Path | |
|---|---|---|
| `GET` | `/api/health` | Health *(public)* |
