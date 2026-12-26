# Six-week study plan

The code is finished, so the plan is about **understanding it well enough to rebuild and defend it**. Each day has one goal, the
files to read, something to run, and one change to make yourself. The change is the important part.

**Terminals.** *Terminal 1* is PowerShell in the project folder. *Terminal 2* is another one, used while the app runs in the first.
Activate the environment in each: `.venv\Scripts\Activate.ps1`. If Windows blocks it, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

**A day is done when** you can explain the file without looking, your change works, the tests pass (`cd backend; python -m pytest`), and you committed it.

## Week 1: foundations

| Day | Goal and concepts | Read | Run (expected result) | Change it yourself |
|---|---|---|---|---|
| 1 | Run the app. Virtual environments, `.env` | `README.md`, `core/config.py` | `setup.bat`, `start.bat` (login page on port 8000) | Create a Git repository: `git init -b main`, `git add .`, `git commit -m "RecallX AI"` |
| 2 | FastAPI: routes, dependencies, validation | `main.py`, `api/deps.py`, `schemas/api.py` | open `/api/docs`, register and search there | Add `GET /api/version` with a test |
| 3 | Tables, keys, migrations | `models/tables.py`, `docs/database.md` | `python -m alembic history` (0001, 0002) | Add a `pinned` column to documents and generate a migration |
| 4 | Sign-in: hashing, JWT, refresh rotation | `core/security.py`, `api/auth.py` | `pytest tests/test_auth.py -v` | Make a token expire after 1 minute and watch the refresh in the browser's Network tab |
| 5 | React: components, queries, routing | `lib/api.ts`, `lib/auth.tsx`, `pages/Library.tsx` | `npm run dev` in `frontend` (port 5173) | Show the word count in the library list |

## Week 2: from file to vector

| Day | Goal and concepts | Read | Run (expected result) | Change it yourself |
|---|---|---|---|---|
| 6 | Safe uploads: signatures, zip bombs | `ingestion/validation.py` | `pytest tests/test_ingestion.py -k bad -v` | Support `.json` files |
| 7 | Parsing and OCR | `ingestion/parsers.py` | import `japan.png` (text appears) | Extract a DOCX with your own headings |
| 8 | Text: Unicode, languages, sentences | `nlp/text.py` | `pytest tests/test_nlp_graph.py -v` | Add an injection phrase that is missed, with a test |
| 9 | Chunking: why size matters | `ingestion/chunking.py` | import a long PDF of yours and read its passages | Set `MAX_WORDS` to 80, run the benchmark, write down what changed |
| 10 | Embeddings, cosine similarity, Qdrant | `embeddings/engine.py`, `store.py` | in Python: compare three sentences of your own | Plot your documents in 2D with PCA in a notebook |

## Week 3: retrieval and answers

| Day | Goal and concepts | Read | Run (expected result) | Change it yourself |
|---|---|---|---|---|
| 11 | Keyword search: BM25, inverted index | `keyword_search` in `rag/retrieval.py` | search an exact code in "Exact words" mode | Explain why FTS5 and PostgreSQL rank differently |
| 12 | Fusion and reranking | rest of `rag/retrieval.py` | `python -m ml.evaluation.retrieval` (a table) | Set `RRF_K` to 10 and compare |
| 13 | Prompts, context budget, streaming | `rag/generation.py`, `llm/providers.py` | connect Ollama and ask something | Improve one rule in `SYSTEM` and compare ten answers |
| 14 | Citation checks | `validate_citations` | `pytest tests/test_rag.py -v` | Find a wrong claim that passes, and write it as a failing test |
| 15 | The whole turn, end to end | `rag/assistant.py`, `pages/Assistant.tsx` | follow one question through the Network tab | Draw the pipeline from memory, then compare |

## Week 4: memory and graph

| Day | Goal and concepts | Read | Run (expected result) | Change it yourself |
|---|---|---|---|---|
| 16 | Memory types, provenance, consent | `memory/engine.py` | `pytest tests/test_memory_agents.py -v` | Add a word to the sensitive list, with a test |
| 17 | Merge, replace, outdated | `api/memories.py` | replace a memory, then ask about it | Show the old version under the new one |
| 18 | NER and entity resolution | `knowledge_graph/extraction.py` | `extract("...")` on your own sentence | Add ten technologies you use |
| 19 | Dependency parsing for relations | `_subjects`, `_objects` | `spacy.displacy.serve(nlp()("..."))` | Improve one predicate that reads badly |
| 20 | Graph queries: recursive SQL | `knowledge_graph/service.py` | compare 1, 2 and 3 steps in the interface | Write the two-hop query in Cypher on paper |

## Week 5: machine learning

| Day | Goal and concepts | Read | Run (expected result) | Change it yourself |
|---|---|---|---|---|
| 21 | Classification, cross-validation, leakage | `ml/classification/train.py` | `python -m ml.classification.train` | Add 20 examples to the weakest class and retrain |
| 22 | Metrics: recall@k, MRR, confidence intervals | `ml/evaluation/harness.py` | `python -m ml.evaluation.run_all` | Write 20 questions about your own documents |
| 23 | Learning to rank, negative results | `ml/reranking/train.py` | read the ranking table in the report | Add one feature and see if it helps |
| 24 | Clustering, topics, recommendations | `services/insights.py` | `python -m ml.evaluation.insights` | Change the diversity weight and judge the result |
| 25 | Tracking experiments | `ml/common.py` | `mlflow ui --backend-store-uri experiments/mlruns` | **Benchmark an LLM** with `python -m ml.evaluation.rag`: the biggest gap in the project |

## Week 6: agents, security, shipping

| Day | Goal and concepts | Read | Run (expected result) | Change it yourself |
|---|---|---|---|---|
| 26 | Agents: tools, limits, approval | `agents/runtime.py` | run every agent and open "What the agent did" | Add a read-only tool |
| 27 | Attack it: isolation, injection, SSRF | `docs/security.md`, `tests/test_isolation.py` | try to read another account's document | Write one more attack as a test |
| 28 | Docker and CI | `docker-compose.yml`, `ci.yml` | `docker compose up -d --build`, then push to GitHub (three green jobs) | Fix whatever fails, and write down why |
| 29 | Deploy | `docs/deployment.md` | your domain with HTTPS | Take a backup and restore it |
| 30 | Tell the story | README and demo | record the 3-minute demo | Update the résumé bullets with numbers **you** measured |
