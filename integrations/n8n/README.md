# VergeDocs Airgap for n8n

Ready-to-import n8n workflow (`vergedocs-airgap-workflow.json`) for ingesting legacy enterprise documents (`.xer`, `.vsdx`, IRS FIRE 1099 `.txt`, `.ods`/`.odt`/`.odp`, `.rtf`, `.eml`/`.mbox`, `.xps`, `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, `.pst`) into any RAG vector database **100% inside your private Docker network with zero outbound egress**.

## Pipeline Architecture

```
Webhook Ingest (POST /vergedocs-ingest) ──┐
                                          ├──► VergeDocs Airgap Extract (POST http://vergedocs-airgap:8080/v1/extract)
Watch Folder (/data/inbox) → Read File ───┘                  │
                                                             ▼
                                                  Split RAG Chunks (Code)
                                                             │
                                                             ▼
                                            RAG Vector Chunk Output (Set → Qdrant / PGVector / Pinecone)
```

## Quick Setup (Docker Compose)

Run `vergedocs/airgap` alongside `n8n` on the same private Docker network so n8n can reach `http://vergedocs-airgap:8080`:

```bash
docker network create rag-internal

docker run -d --name vergedocs-airgap --network rag-internal \
  -e VERGEDOCS_EVAL_MODE=1 \
  vergedocs/airgap

docker run -d --name n8n --network rag-internal -p 5678:5678 \
  -v ./inbox:/data/inbox \
  n8nio/n8n
```

## Import Into n8n (3 Steps)

1. Open n8n (`http://localhost:5678`) → **Workflows** → **Import from File** → select `vergedocs-airgap-workflow.json`.
2. Connect the output of **RAG Vector Chunk Output** to your embedding & vector store node (Qdrant, Pinecone, PGVector, Supabase, or Ollama Embeddings).
3. Activate the workflow, then drop a file into `./inbox` or send one to the webhook:

```bash
curl -X POST http://localhost:5678/webhook/vergedocs-ingest \
  -F "data=@benchmarks/corpus/construction_schedule.xer"
```

Each emitted item has a clean, vector-store-ready schema:

```json
{
  "chunk_id": "chunk_0001",
  "page_content": "# Primavera P6 Schedule (XER)\n...",
  "section": "Primavera P6 Schedule (XER)",
  "metadata": {
    "format": "xer",
    "media_type": "text/plain",
    "engine": "vergedocs-native-xer",
    "table_count": 4,
    "chunk_count": 6,
    "chunk_id": "chunk_0001",
    "chunk_index": 0,
    "section": "Primavera P6 Schedule (XER)"
  }
}
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
