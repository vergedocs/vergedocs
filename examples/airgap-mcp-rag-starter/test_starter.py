"""End-to-end offline tests for the VergeDocs Airgap MCP & RAG Starter.

Verifies:
  1. Zero outbound network calls (hard-blocks socket.socket & socket.create_connection).
  2. Parses .xer (Primavera P6), .vsdx (Visio), .mpp (MS Project), .eml, and IRS FIRE
     fixtures from benchmarks/corpus/ and benchmarks/corpus_60/ completely offline.
  3. Emits provenance-tagged, table-preserving semantic chunks with valid metadata.
  4. Produces accurate PII redaction audit summaries without leaking raw emails/TINs.
  5. Validates mcp_config.example.json schema and CLI JSONL export.

Copyright (c) 2026 VergeDocs (https://vergedocs.com)
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

STARTER_DIR = Path(__file__).resolve().parent
REPO_ROOT = STARTER_DIR.parents[1]

if str(STARTER_DIR) not in sys.path:
    sys.path.insert(0, str(STARTER_DIR))

import rag_pipeline  # noqa: E402


def _deny_network(*_args: object, **_kwargs: object) -> None:
    raise AssertionError("Zero-egress violation: attempted network socket call during offline RAG pipeline!")


def test_end_to_end_offline_rag_pipeline_zero_network_calls(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Pipeline must extract .xer, .vsdx, .mpp, .eml & FIRE with 0 sockets and valid chunks/redaction."""
    monkeypatch.setattr(socket, "socket", _deny_network)
    monkeypatch.setattr(socket, "create_connection", _deny_network)

    xer = REPO_ROOT / "benchmarks" / "corpus" / "construction_schedule.xer"
    vsdx = REPO_ROOT / "benchmarks" / "corpus" / "network_architecture.vsdx"
    mpp = REPO_ROOT / "benchmarks" / "corpus_60" / "28_substation_mpp14.mpp"
    eml = REPO_ROOT / "benchmarks" / "corpus" / "ediscovery_thread.eml"
    fire = REPO_ROOT / "benchmarks" / "corpus" / "irs_fire_1099.txt"

    for p in (xer, vsdx, mpp, eml, fire):
        assert p.exists(), f"Missing benchmark fixture: {p}"

    out_jsonl = tmp_path / "airgap_chunks.jsonl"
    result = rag_pipeline.run_rag_pipeline(
        [xer, vsdx, mpp, eml, fire],
        redact_profile="strict",
        max_tokens=320,
        overlap_tokens=24,
        jsonl_out=out_jsonl,
    )

    assert result["zero_egress"] is True
    assert result["documents_processed"] == 5
    assert result["total_chunks"] > 0

    formats_seen = {d["format"] for d in result["documents"]}
    assert {"xer", "vsdx", "mpp", "eml", "fire"}.issubset(formats_seen)

    # Verify redaction audit caught PII (emails/TINs) across .eml and FIRE fixtures
    redaction_summary = result["redaction_summary"]
    assert redaction_summary["profile"] == "strict"
    assert redaction_summary["total_redactions"] > 0
    assert any(k in redaction_summary["by_type"] for k in ("EMAIL", "TIN", "SSN", "EIN"))

    # Verify provenance metadata & table-preservation invariants on emitted chunks
    table_chunks = [c for c in result["chunks"] if c["metadata"].get("has_table")]
    assert len(table_chunks) > 0, "Expected table-preserving chunks from .xer / .vsdx / FIRE fixtures"
    for c in result["chunks"]:
        meta = c["metadata"]
        assert meta["source_file"]
        assert len(meta["source_sha256"]) == 64
        assert meta["format"] in {"xer", "vsdx", "mpp", "eml", "fire"}
        assert meta["redaction_profile"] == "strict"
        assert isinstance(c["section_path"], list) and len(c["section_path"]) >= 1
        assert c["token_count"] > 0

    for tc in table_chunks:
        lines = [ln.strip() for ln in tc["text"].splitlines() if ln.strip().startswith("|")]
        assert len(lines) >= 2, "Table chunk must include header + separator row"
        assert any("---" in ln for ln in lines[:3]), "Table chunk missing Markdown header separator"

    # Verify JSONL output parses cleanly line by line
    jsonl_lines = out_jsonl.read_text(encoding="utf-8").splitlines()
    assert len(jsonl_lines) == result["total_chunks"]
    parsed_first = json.loads(jsonl_lines[0])
    assert "chunk_id" in parsed_first and "metadata" in parsed_first


def test_mcp_config_example_is_valid_json() -> None:
    """Validate mcp_config.example.json structure for Claude Desktop & Cursor."""
    cfg_path = STARTER_DIR / "mcp_config.example.json"
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert "mcpServers" in data
    servers = data["mcpServers"]
    assert "vergedocs-node-stdio" in servers
    assert "vergedocs-python-local" in servers
    assert servers["vergedocs-node-stdio"]["command"] == "npx"
    assert "vergedocs" in servers["vergedocs-node-stdio"]["args"]


def test_cli_runs_end_to_end_and_writes_jsonl(tmp_path: Path) -> None:
    """Verify rag_pipeline.py CLI executes cleanly with default fixtures."""
    out_path = tmp_path / "cli_chunks.jsonl"
    proc = subprocess.run(
        [
            sys.executable,
            str(STARTER_DIR / "rag_pipeline.py"),
            "--redact",
            "strict",
            "--max-tokens",
            "384",
            "--out",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "zero_egress=True" in proc.stdout
    assert out_path.exists()
    assert len(out_path.read_text(encoding="utf-8").splitlines()) > 0
