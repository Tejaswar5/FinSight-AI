# RAG Architecture

```mermaid
flowchart TD
  Upload[PDF / TXT / Markdown] --> Extract[Text extraction]
  Extract --> Clean[Whitespace cleanup / chunking]
  Clean --> Embed[all-MiniLM-L6-v2 embeddings]
  Embed --> Store[(Chroma collection)]
  Query[User question] --> Search[Similarity retrieval]
  Store --> Search
  Search --> Context[Retrieved chunks + source metadata]
  Context --> Answer[Agent answer stage]
```

PDF extraction uses pypdf; text files use UTF-8 with replacement/ignore handling. Chunking uses 900 characters with 150 overlap. Retrieval uses Chroma semantic similarity and returns up to four chunks in the agent path. The standalone search endpoint returns up to five. The agent includes source filename and chunk index labels. If retrieval is empty, the answer stage should not claim policy evidence was found.

Current implementation does not yet provide lexical/vector hybrid fusion, cross-encoder reranking, tenant-scoped collections, formal retrieval evaluation harness, document deletion UI or asynchronous ingestion. These are roadmap items, not active features.

## Implemented retrieval pipeline (Enterprise 2.0 enhancement)

1. PDF, TXT and Markdown files are extracted and split into overlapping chunks (900 characters, 150-character overlap).
2. Sentence Transformers (`all-MiniLM-L6-v2`) creates embeddings and ChromaDB persists the chunks with source/chunk metadata.
3. Retrieval runs semantic similarity search and BM25 lexical search against the indexed corpus.
4. Reciprocal Rank Fusion combines both ranked result lists so semantic matches and exact financial terms can contribute.
5. Optional cross-encoder reranking can be enabled with `RAG_RERANK=true`. The reranker is loaded lazily; if it cannot load, the hybrid retrieval results are retained.
6. Retrieved passages and source labels are provided to the LangGraph assistant for grounded responses.

The current ingestion endpoint indexes PDF/TXT/MD files. CSV/XLSX uploads are validated and loaded as the active financial dataset for analytics and agent tools; they are not treated as text documents in the vector index.
