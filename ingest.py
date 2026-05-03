from pathlib import Path

import chromadb
import ollama
from docx import Document
from docx.document import Document as _Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

#-- Configuration----

DOCS_DIR= Path("docs")
DB_DIR=Path("chroma_db")
COLLECTION_NAME="knowledge_base"
EMBEDDING_MODEL="nomic-embed-text"

CHUNK_SIZE=1200
CHUNK_OVERLAP=150

#---Read docs---

def iter_block_items(parent):
    """Yield paragraphs and tables in document order."""
    parent_elm = parent.element.body if isinstance(parent, _Document) else parent._element
    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def table_to_text(table: Table) -> str:
    """Render a table as 'cell | cell | cell' lines."""
    lines = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        if any(cells):
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def read_docx(path: Path) -> str:
    """Extract paragraphs and tables in document order."""
    doc = Document(str(path))
    parts = []
    for block in iter_block_items(doc):
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if text:
                # Detect headings either by Word style or by short numbered/labelled lines.
                style_name = (block.style.name if block.style else "") or ""
                is_heading_style = style_name.lower().startswith("heading")
                is_short_section_label = (
                    len(text) < 80
                    and (text[0].isdigit() or text.isupper() or text.endswith(":"))
                )
                if is_heading_style or is_short_section_label:
                    parts.append(f"[HEADING]{text}")
                else:
                    parts.append(text)
        elif isinstance(block, Table):
            text = table_to_text(block)
            if text:
                parts.append(f"[TABLE]\n{text}\n[/TABLE]")
    return "\n\n".join(parts)

def chunk_text(text: str, chunk_size: int, overlap_paragraphs: int = 1) -> list[str]:
    """
    Split text into chunks of roughly chunk_size characters.

    Behavior:
    - Headings (marked with [HEADING] prefix) are NEVER chunks of their own;
      they always merge forward into the next chunk.
    - Tables ([TABLE]...[/TABLE]) are atomic — never split mid-table.
    - Consecutive tables are grouped into one chunk up to chunk_size, so
      lookup tables that belong together stay together.
    - Overlap is one whole paragraph, not a character slice.
    """
    MIN_PARAGRAPH_LEN = 30

    raw = [p for p in text.split("\n\n") if p.strip()]
    paragraphs: list[str] = []
    for p in raw:
        is_heading = p.startswith("[HEADING]")
        is_table = p.startswith("[TABLE]")
        if is_heading or is_table or len(p) >= MIN_PARAGRAPH_LEN:
            paragraphs.append(p)

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def is_heading(p: str) -> bool:
        return p.startswith("[HEADING]")

    def is_table(p: str) -> bool:
        return p.startswith("[TABLE]")

    def render(p: str) -> str:
        # Strip the [HEADING] marker before saving; keep [TABLE] markers intact.
        if is_heading(p):
            return p[len("[HEADING]"):]
        return p

    def flush():
        nonlocal current, current_len
        if not current:
            return
        # Don't emit a chunk that's only headings with no body content.
        if all(is_heading(p) for p in current):
            return
        rendered = [render(p) for p in current]
        new_chunk = "\n\n".join(rendered).strip()
        if not chunks or chunks[-1] != new_chunk:
            chunks.append(new_chunk)
        tail = current[-overlap_paragraphs:] if overlap_paragraphs else []
        # Don't carry headings forward as overlap — they go with their original section.
        tail = [p for p in tail if not is_heading(p)]
        current = list(tail)
        current_len = sum(len(p) for p in current) + 2 * max(len(current) - 1, 0)

    for para in paragraphs:
        if is_heading(para):
            # Headings always start (or join) a chunk; never end one.
            # If we have non-heading content already, flush first so the heading
            # opens a fresh chunk with what follows it.
            if current and not all(is_heading(p) for p in current):
                flush()
            current.append(para)
            current_len += len(para) + 2
            continue

        # Normal paragraph or table.
        if current_len + len(para) > chunk_size and current and not all(is_heading(p) for p in current):
            flush()

        current.append(para)
        current_len += len(para) + 2

    if current and not all(is_heading(p) for p in current):
        rendered = [render(p) for p in current]
        chunks.append("\n\n".join(rendered).strip())

    return chunks
    
# --  Step 3: embed each chunk via ollama ------

def embed(text: str) -> list[float]:
    """Generate an embedding vector for a piece of text"""
    response = ollama.embeddings(model=EMBEDDING_MODEL, prompt=text)
    return response["embedding"]

# --- Step 4: orchestrate ----------------

def main():
    # Initialize Chroma. PersistantClient saves to disk so the db
    # survives between runs.
    client = chromadb.PersistentClient(path=str(DB_DIR))
    
    #Reset the collection on every run so re-ingesting is clean and
    #idempotent. For incremental updates later, we'd change this
     
    if COLLECTION_NAME in [c.name for c in client.list_collections()]:
       client.delete_collection(COLLECTION_NAME)
    collection = client.create_collection(COLLECTION_NAME, metadata={
        "hnsw:space" : "cosine",
    })
    
    docx_files = sorted(DOCS_DIR.glob("*.docx"))
    if not docx_files:
        print(f"No .docx files found in ${DOCS_DIR}")
        return
    
    total_chunks = 0
    for doc_path in docx_files:
        print(f"\nProcessing: {doc_path.name}")
        text = read_docx(doc_path)
        if not text:
            print("  (empty document, skipping)")
            continue

        print(f"  Extracted {len(text)} characters of text")
        chunks = chunk_text(text, CHUNK_SIZE, overlap_paragraphs=0)
        
        # Embed and add each chunk one at a time. Slow but simple.
        # if there is performance issue, we can implement batch.
        
        ids=[]
        embeddings=[]
        documents=[]
        metadatas=[]
        
        for i, chunk in enumerate(chunks):
            ids.append(f"{doc_path.stem}_{i}")
            embeddings.append(embed(chunk))
            documents.append(chunk)
            metadatas.append({
                "source": doc_path.name,
                "chunk_index": i,
            })
            if(i+1) % 10 == 0:
                print(f" Embedded {i+1}/{len(chunks)} chunks")
                
                
        collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )
        total_chunks += len(chunks)
        
        print(f"\n Done. Indexed {total_chunks} chunks from {len(docx_files)} document(s)")
        print(f"Database stored at: {DB_DIR.absolute()}")
        
        
if __name__ == "__main__":
    main()
        