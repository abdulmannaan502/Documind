"""
Hybrid retrieval pipeline.

DenseRetriever (Qdrant, via EmbeddingProvider) and LexicalRetriever
(PostgreSQL full-text search) are independent and independently
testable; RetrievalService coordinates them and RRFFusion combines their
results. Cross-encoder reranking is reserved for a later phase.
"""
