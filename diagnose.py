"""
diagnose.py — Inspect what python-docx actually sees in your document.
"""

from pathlib import Path
from docx import Document

doc_path = next(Path("docs").glob("*.docx"))
print(f"Inspecting: {doc_path.name}\n")

doc = Document(str(doc_path))

# Body paragraphs
paragraphs = [p.text for p in doc.paragraphs]
non_empty = [p for p in paragraphs if p.strip()]
total_chars = sum(len(p) for p in non_empty)

print(f"Total paragraphs (incl. empty): {len(paragraphs)}")
print(f"Non-empty paragraphs: {len(non_empty)}")
print(f"Total characters in body paragraphs: {total_chars}")

# Tables
print(f"\nNumber of tables: {len(doc.tables)}")
for i, table in enumerate(doc.tables):
    rows = len(table.rows)
    cols = len(table.columns) if rows else 0
    print(f"  Table {i + 1}: {rows} rows x {cols} cols")

# First few paragraphs preview
print("\n--- First 5 non-empty paragraphs ---")
for i, p in enumerate(non_empty[:5]):
    print(f"[{i}] ({len(p)} chars): {p[:150]}{'...' if len(p) > 150 else ''}")