# RAG system design decisions

Retrieval quality limits answer quality. We combine dense vectors with BM25 because embeddings miss exact identifiers such as error codes. Reciprocal rank fusion merges the two lists without tuning score scales. A cross-encoder then reranks the top 30 candidates. Chunks of about 200 words gave the best recall in our tests. When the reranker score is low the assistant should say that it does not know.
