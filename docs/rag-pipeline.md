# RAG pipeline

```mermaid
flowchart TB
  Q[Question] --> F{Follow-up?} -->|yes| RW[Make it self-contained] --> U
  F -->|no| U[Understand: topic, intent, time window, source type]
  U -->|no topic, or a whole subject| OV[Pick documents, then their most central passages]
  U -->|specific topic| X[Expand: graph neighbours, 2 LLM rewrites if available]
  X --> D[Dense search: Qdrant, top 30]
  X --> K[Keyword search: PostgreSQL or BM25, top 30]
  D --> RRF[Reciprocal rank fusion]
  K --> RRF
  RRF --> CE[Cross-encoder scores 30 candidates]
  CE --> GATE{Enough evidence?}
  GATE -->|no| NO[Not enough information + closest documents]
  GATE -->|yes| CTX[Number sources, compress to the budget, add approved memories]
  OV --> CTX
  CTX --> LLM[Generate] --> CV[Validate citations] --> OUT[Answer with highlighted evidence]
```

| Step | How | Why |
|---|---|---|
| Understanding | rules in `understanding.py`, Hinglish words in `nlp/hinglish.py` | instant, testable, and no LLM call before searching |
| Contextual embedding | title + heading + passage are embedded together | "It costs 499 rupees" is useless without "FreshCart pricing" |
| Fusion | score = Σ weight / (60 + rank) | cosine and BM25 scores are on different scales; ranks are not |
| Reranking | reads question and passage together | more accurate than comparing two separate vectors, and too slow for the whole library |
| Gate | logistic regression on 4 scores; answer, warn or refuse | trained on libraries of 1 to 34 documents, because one threshold does not fit both |
| Named sections | "What are his skills?" goes to the section called Skills | structure is evidence that the scoring models cannot see |
| Compression | keeps the sentences closest to the question | cutting at a length may cut off the answer |
| Whole subjects | "my notes about cybersecurity" uses the category | no single passage says what a subject is, so passage search finds nothing |

**Context window.** 55% of `LLM_CONTEXT_TOKENS` goes to sources and 15% to conversation history. The rest is for the rules, the question
and the answer. Tokens are estimated at four characters each, and real usage is recorded when the provider reports it.

## Citation validation

1. Source numbers are assigned by the server. The model can only refer to them.
2. A number that does not exist is removed and reported.
3. For each cited sentence, every figure must appear in the source, and the cross-encoder must find a sentence relevant to it.
   That sentence is what the interface highlights.
4. Claims that fail are shown to the user as "not backed by the cited source". They are not hidden.

It is a filter, not proof. It checks relevance, not logic, so "does not use Kafka" would pass against "uses Kafka".
An entailment (NLI) model is the natural next step.

## Change something and measure it

Edit, run `python -m ml.evaluation.run_all`, and compare `experiments/results` in Git or in MLflow
(`mlflow ui --backend-store-uri experiments/mlruns`, after `pip install mlflow`).
