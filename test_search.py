"""
test_search.py — Quick check that the knowledge base actually works.
Asks a question, retrieves the top-3 most relevant chunks, prints them.
"""

import chromadb
import ollama

DB_DIR = "chroma_db"
COLLECTION_NAME = "knowledge_base"
EMBEDDING_MODEL = "nomic-embed-text"

QUERY = "what is the threshold for an order to be considered late?"  # change this to something specific to your doc

client = chromadb.PersistentClient(path=DB_DIR)
collection = client.get_collection(COLLECTION_NAME)

query_embedding = ollama.embeddings(model=EMBEDDING_MODEL, prompt=QUERY)["embedding"]

results = collection.query(query_embeddings=[query_embedding], n_results=3)

print(f"\nQuery: {QUERY}\n")
print("=" * 60)
for i, (doc, meta, dist) in enumerate(zip(
    results["documents"][0],
    results["metadatas"][0],
    results["distances"][0],
)):
    print(f"\nResult {i + 1} (distance: {dist:.4f}, source: {meta['source']})")
    print("-" * 60)
    print(doc[:400] + ("..." if len(doc) > 400 else ""))