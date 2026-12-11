#!/usr/bin/env python3
"""VergeDocs Airgap — Zero-Egress Local RAG & MCP Ingestion Starter.

Demonstrates an end-to-end, 100% offline ingestion pipeline for legacy enterprise
formats that standard PDF-first RAG loaders drop or corrupt:
  - Primavera P6 schedules (.xer)
  - Microsoft Visio architecture diagrams (.vsdx)
  - Microsoft Project schedules (.mpp)
  - Plus any of VergeDocs' 19 supported formats (IRS FIRE 1099, .eml, .ods, .rtf, .pub, .wpd, .pst)

Pipeline Stages (0 external dependencies, 0 outbound network calls, 0 temp files):
  1. In-memory extraction via `airgap-engine/extractors.py`
  2. Deterministic PII/HIPAA/Tax redaction via `airgap-engine/redactor.py`
  3. Table-preserving, token-aware semantic chunking via `airgap-engine/chunker.py`
  4. Provenance-tagged JSONL output ready for local vector stores (Qdrant, Chroma,
     pgvector), Ollama, or Claude Desktop / Cursor MCP (`mcp_config.example.json`).

License: MIT
Copyright (c) 2026 VergeDocs (https://vergedocs.com)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

STARTER_DIR = Path(__file__).resolve().parent
REPO_ROOT = STARTER_DIR.parents[1]
AIRGAP_ENGINE_DIR = REPO_ROOT / "airgap-engine"

if str(AIRGAP_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(AIRGAP_ENGINE_DIR))

import chunker  # noqa: E402
import extractors  # noqa: E402
import redactor  # noqa: E402


def default_sample_files(repo_root: Path = REPO_ROOT) -> list[Path]:
    """Return the built-in synthetic enterprise fixtures (.xer, .vsdx, .mpp, .eml, 1099 FIRE)."""
    candidates = [
        repo_root / "benchmarks" / "corpus" / "construction_schedule.xer",
        repo_root / "benchmarks" / "corpus" / "network_architecture.vsdx",
        repo_root / "benchmarks" / "corpus_60" / "28_substation_mpp14.mpp",
        repo_root / "benchmarks" / "corpus" / "ediscovery_thread.eml",
        repo_root / "benchmarks" / "corpus" / "irs_fire_1099.txt",
    ]
    return [p for p in candidates if p.exists()]


def process_document(
    file_path: str | Path,
    *,
    redact_profile: str = "strict",
    max_tokens: int = 384,
    overlap_tokens: int = 32,
) -> dict[str, Any]:
    """Extract, redact, and chunk one document completely in memory with full provenance."""
    path = Path(file_path)
    raw_bytes = path.read_bytes()
    source_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    # Stage 1: Deterministic in-memory extraction (no cloud calls, no temp files)
    extracted = extractors.extract_document(
        raw_bytes,
        filename=path.name,
        redact="off",  # We run Stage 2 explicitly below to showcase redactor.py directly
    )

    # Stage 2: Deterministic indexed-placeholder PII/HIPAA/Tax redaction
    redacted_md, redacted_tables, redacted_meta, redaction_audit = redactor.redact_extraction_payload(
        extracted["markdown"],
        extracted["tables"],
        extracted["metadata"],
        profile=redact_profile,
    )

    # Stage 3: Table-preserving token-aware semantic chunking
    raw_chunks = chunker.chunk_markdown(
        redacted_md,
        max_tokens=max_tokens,
        overlap_tokens=overlap_tokens,
    )

    # Stage 4: Attach immutable provenance metadata to every chunk for vector DB upsert
    tagged_chunks: list[dict[str, Any]] = []
    for c in raw_chunks:
        chunk_meta = dict(c.get("metadata", {}))
        chunk_meta.update(
            {
                "source_file": path.name,
                "source_sha256": source_sha256,
                "format": extracted["format"],
                "engine": extracted["engine"],
                "redaction_profile": redaction_audit["profile"],
            }
        )
        tagged_chunks.append(
            {
                "doc_id": f"{path.stem}_{source_sha256[:12]}",
                "chunk_id": f"{path.stem}:{c['id']}",
                "index": c["index"],
                "section": c["section"],
                "section_path": c["section_path"],
                "token_count": c["token_count"],
                "char_count": c["char_count"],
                "text": c["text"],
                "metadata": chunk_meta,
            }
        )

    return {
        "source_file": path.name,
        "source_sha256": source_sha256,
        "format": extracted["format"],
        "engine": extracted["engine"],
        "elapsed_ms": extracted["elapsed_ms"],
        "table_count": len(redacted_tables),
        "chunk_count": len(tagged_chunks),
        "metadata": redacted_meta,
        "redaction_audit": redaction_audit,
        "chunks": tagged_chunks,
    }


def run_rag_pipeline(
    input_paths: list[str | Path],
    *,
    redact_profile: str = "strict",
    max_tokens: int = 384,
    overlap_tokens: int = 32,
    jsonl_out: str | Path | None = None,
) -> dict[str, Any]:
    """Run the zero-egress extraction + redaction + chunking pipeline across multiple files."""
    documents: list[dict[str, Any]] = []
    all_chunks: list[dict[str, Any]] = []
    aggregate_by_type: dict[str, int] = {}
    total_redactions = 0

    for p in input_paths:
        doc_res = process_document(
            p,
            redact_profile=redact_profile,
            max_tokens=max_tokens,
            overlap_tokens=overlap_tokens,
        )
        documents.append(
            {
                "source_file": doc_res["source_file"],
                "source_sha256": doc_res["source_sha256"],
                "format": doc_res["format"],
                "engine": doc_res["engine"],
                "elapsed_ms": doc_res["elapsed_ms"],
                "table_count": doc_res["table_count"],
                "chunk_count": doc_res["chunk_count"],
                "redaction_audit": doc_res["redaction_audit"],
            }
        )
        all_chunks.extend(doc_res["chunks"])
        audit = doc_res["redaction_audit"]
        total_redactions += int(audit.get("total_redactions", 0))
        for etype, cnt in audit.get("by_type", {}).items():
            aggregate_by_type[etype] = aggregate_by_type.get(etype, 0) + int(cnt)

    if jsonl_out is not None:
        out_path = Path(jsonl_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(chunk, ensure_ascii=False) for chunk in all_chunks]
        out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    return {
        "pipeline": "vergedocs-airgap-rag-starter",
        "zero_egress": True,
        "redact_profile": redact_profile,
        "max_tokens": max_tokens,
        "overlap_tokens": overlap_tokens,
        "documents_processed": len(documents),
        "total_chunks": len(all_chunks),
        "redaction_summary": {
            "profile": redact_profile,
            "total_redactions": total_redactions,
            "by_type": dict(sorted(aggregate_by_type.items())),
        },
        "documents": documents,
        "chunks": all_chunks,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="rag_pipeline.py",
        description="Zero-egress local RAG ingestion pipeline for .xer, .vsdx, .mpp & legacy enterprise files.",
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Document paths to ingest (defaults to built-in .xer, .vsdx, .mpp, .eml & 1099 FIRE fixtures).",
    )
    parser.add_argument(
        "--redact",
        choices=redactor.VALID_PROFILES,
        default="strict",
        help="Deterministic redaction profile before chunking (default: strict).",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=384,
        help="Maximum tokens per semantic chunk (default: 384).",
    )
    parser.add_argument(
        "--overlap-tokens",
        type=int,
        default=32,
        help="Clean boundary overlap tokens between consecutive chunks (default: 32).",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional output path for vector-ready provenance-tagged JSONL chunks.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    targets = [Path(f) for f in args.files] if args.files else default_sample_files()
    if not targets:
        print("No input files provided and no default benchmark fixtures found.", file=sys.stderr)
        return 1

    summary = run_rag_pipeline(
        targets,
        redact_profile=args.redact,
        max_tokens=args.max_tokens,
        overlap_tokens=args.overlap_tokens,
        jsonl_out=args.out,
    )

    print(
        f"VergeDocs Airgap RAG Starter | zero_egress=True | docs={summary['documents_processed']} | "
        f"chunks={summary['total_chunks']} | redactions={summary['redaction_summary']['total_redactions']} "
        f"({summary['redaction_summary']['by_type']})"
    )
    for doc in summary["documents"]:
        print(
            f"  - {doc['source_file']} [{doc['format']}] -> {doc['chunk_count']} chunks, "
            f"{doc['table_count']} tables, {doc['redaction_audit']['total_redactions']} redactions "
            f"({doc['elapsed_ms']} ms)"
        )
    if args.out:
        print(f"Wrote {summary['total_chunks']} provenance-tagged chunks to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
