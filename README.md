# mcp-knowledgebase

A local Model Context Protocol (MCP) server that exposes an internal knowledge base built from `.docx` documents. Documents are chunked, embedded with Ollama, and stored in a persistent Chroma vector database. An LLM client connected over MCP can call `search_knowledge_base` to retrieve the most relevant excerpts.

## Components

- `ingest.py` — Reads `.docx` files from `docs/`, chunks them (headings/tables are kept intact), embeds each chunk with Ollama, and writes them to Chroma at `chroma_db/`.
- `mcp-server.py` — MCP stdio server exposing the `search_knowledge_base` tool.
- `test_search.py` — Quick sanity check: runs a hard-coded query and prints the top-3 results.
- `diagnose.py` — Prints what `python-docx` parses from the first `.docx` in `docs/` (paragraphs, tables, samples).

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com) running locally with the `nomic-embed-text` model pulled
- Python packages: `chromadb`, `ollama`, `python-docx`, `mcp`

```bash
python -m venv venv
source venv/bin/activate
pip install chromadb ollama python-docx mcp
ollama pull nomic-embed-text
```

## Usage

1. Drop `.docx` files into `docs/`.
2. Build the index:

   ```bash
   python ingest.py
   ```

3. (Optional) verify retrieval:

   ```bash
   python test_search.py
   ```

4. Run the MCP server:

   ```bash
   python mcp-server.py
   ```

   Wire it into an MCP-capable client (e.g. Claude Desktop) by pointing the client at this command via stdio.

## Configuration

Defaults are defined at the top of `ingest.py` and `mcp-server.py`:

| Setting | Value |
| --- | --- |
| Docs directory | `docs/` |
| Chroma directory | `chroma_db/` |
| Collection name | `knowledge_base` |
| Embedding model | `nomic-embed-text` |
| Chunk size | 1200 chars |
| Default `top_k` | 5 |

## Notes

- `ingest.py` resets the collection on each run — re-ingest is a full rebuild, not incremental.
- Headings are merged forward into the next chunk; tables are atomic and never split.
- Distance is converted to a relevance score (`1 - distance`) in the MCP tool output.