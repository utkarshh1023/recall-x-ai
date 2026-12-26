# ML models

## What is pretrained and what is trained here

| Task | Model | Status |
|---|---|---|
| Embeddings | `BAAI/bge-small-en-v1.5`, 384 dimensions (compared with `all-MiniLM-L6-v2`) | pretrained, not fine-tuned |
| Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2` | pretrained, not fine-tuned |
| NER and grammar | spaCy `en_core_web_sm` + a hand-written list of about 160 technologies and concepts | pretrained + rules |
| OCR | RapidOCR (PP-OCR models on ONNX) | pretrained |
| Speech | Whisper base (int8), Silero VAD, pyannote segmentation, WeSpeaker embeddings, through sherpa-onnx | pretrained |
| Category | logistic regression on frozen embeddings | **trained here** |
| Answerability gate | logistic regression on 4 retrieval scores | **trained here** |
| Learning to rank | pairwise logistic regression | trained here, **not used**: it did not beat the baseline |
| Topics | k-means + class-based TF-IDF | fitted on each user's library |

Say it this way in an interview: "I used pretrained encoders and trained small heads on top of them."

## Every module, the same questions

| | Classification | Gate / ranking | Topics | Duplicates | Inconsistencies | Recommendations |
|---|---|---|---|---|---|---|
| Data | 160 snippets, 8 classes, written for this project | 86 questions, 34 documents | the user's documents | 10 rewritten pairs | 2 versions of a price list | the user's opens and citations |
| Preprocessing | embedding | scaled scores | mean of passage vectors | mean of passage vectors | sentences with figures masked | time-decayed weights, 14-day half-life |
| Baseline | TF-IDF | fixed threshold, cross-encoder | HDBSCAN | exact hash | – | random |
| Metric | accuracy, macro F1 | kept / refused, MRR | V-measure | precision, recall | precision, recall | precision@3 |
| Saved as | `.npz`, plain arrays | `.json` | not saved | – | – | – |
| Code | `ml/classification` | `ml/reranking` | `services/insights.py` | `services/insights.py` | `services/insights.py` | `services/insights.py` |
| API | runs at import | runs at every question | `/insights/topics` | `/insights/duplicates` | `/insights/inconsistencies` | `/insights/recommendations` |

Results and their limits: [evaluation-report.md](evaluation-report.md).

## Trade-offs

**NER.** `en_core_web_sm` (12 MB) is fast on a CPU but weak on product names and sentence starts, so a gazetteer and a grammar check
correct it. `en_core_web_trf` is more accurate and about ten times larger. GLiNER accepts any label without training, but needs a GPU to be
pleasant. An LLM gives the best relations and is the slowest and least predictable.

**Why not BERTopic?** Its default clustering, HDBSCAN, called about half of the test documents noise. It is built for thousands of
documents and a personal library may have forty. RecallX keeps BERTopic's labelling idea, class-based TF-IDF, and swaps the clustering.

**Why no pickle?** Loading a pickle can run code. Weights are stored as arrays and JSON, so a tampered model file can be wrong but not dangerous.

**What counts as an anomaly?** "Unusual document" detectors flag anything new, which is noise in a library that is supposed to grow. Two documents
that say the same sentence with different figures are worth your attention, so that is what is detected.

## Hardware: 16 GB RAM and an RTX 4050

The laptop RTX 4050 has 6 GB of video memory. The two search models use a few hundred megabytes. For an Ollama model, these are estimates, so
measure with `ollama ps` and `nvidia-smi`:

| Model size (4-bit) | Weights | Expect |
|---|---|---|
| 3–4B, for example `llama3.2:3b` | 2–3 GB | fits on the GPU with an 8k context |
| 7–8B | 4.5–5 GB | tight; part of it may run on the CPU, which is much slower |
| 13B and up | 8 GB or more | does not fit |

`setup.bat -Gpu` installs the CUDA build of PyTorch, which mainly speeds up reranking. If the LLM then runs short of memory, set `DEVICE=cpu` for search.

## Versions and monitoring

- The embedding version is stored on every document and in the collection name, so vectors of two models never mix. After changing
  `EMBEDDING_MODEL`, stop the app, run `python -m app.cli reindex`, start it, and retrain with `python -m ml.evaluation.run_all`.
- Datasets are versioned by content hash, and the hash is stored with every result.
- Runs are tracked in MLflow under `experiments/mlruns`, and as JSON in Git.
- In production, every question stores its latency per stage, tokens, cost, top score and whether it was answered. Analytics shows them,
  together with the questions that could not be answered.
