import asyncio
import sys

import chromadb
import ollama
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

DB_DIR="chroma_db"
COLLECTION_NAME="knowledge_base"
EMBEDDING_MODEL="nomic-embed-text"
DEFAULT_TOP_K=5

# --Setup chrome once at startup

print("Loading chroma collections...", file=sys.stderr)
client = chromadb.PersistentClient(path=DB_DIR)
collection = client.get_collection(COLLECTION_NAME)
print(f"Collection loaded: {collection.count()} chunks indexed", file=sys.stderr)

app = Server("knowledge_base")

@app.list_tools()
async def list_tools() -> list[Tool]:
    """Tell the LLM what tools are exposed"""
    return [
        Tool(
            name="search_knowledge_base",
            description=(
                 "Search the internal knowledge base for information relevant "
                "to a question. Returns the most relevant excerpts from the "
                "indexed documents, with source filenames. Use this whenever "
                "the user asks about company processes, internal documentation, "
                "or anything that might be in the knowledge base."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The question or topic to search for."
                    },
                    "top_k":{
                        "type": "integer",
                        "description": f"Number of results to return (default {DEFAULT_TOP_K}).",
                        "default": DEFAULT_TOP_K
                    },
                },
                "required": ["query"]
            },
        )
    ]
    
@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
        """Run a tool call from LLM."""
        
        if name!="search_knowledge_base":
            raise ValueError(f"Tool not found: {name}")
        
        query= arguments["query"]
        top_k = arguments.get("top_k", DEFAULT_TOP_K)
        
        query_embedding = ollama.embeddings(
            model = EMBEDDING_MODEL,
            prompt=query,
        )["embedding"]
        
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
        )
        
        #format results as readable text for the model
        docs = results["documents"][0]
        metas = results["metadatas"][0]
        distances = results["distances"][0]
        
        if not docs:
            return [TextContent(type="text", text="No relevant results found")]
        
        formatted = []
        for i, (doc, meta, dist) in enumerate(zip(docs, metas, distances), start =1):
            formatted.append(
                f"--- Result {i} (source: {meta['source']}, relevance: {1- dist:.2f}) ---\n"
                f"{doc}"
            )
            
        return [TextContent(type="text", text="\n\n".join(formatted))]

# -- Run the server ----

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options(),
        )
        
if __name__ == "__main__":
    asyncio.run(main())

