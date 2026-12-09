"""Tests for VergeDocs AI Framework Drop-In Integrations.

Covers: LangChain, LlamaIndex, n8n, CrewAI, AutoGen, Haystack v2,
OpenAI Agents SDK, and Dify / Flowise schemas.
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml

INTEGRATIONS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = INTEGRATIONS_DIR.parent
PYTHON_PKG_DIR = REPO_ROOT / "packages" / "python"
CORPUS_DIR = REPO_ROOT / "benchmarks" / "corpus"

for _p in (
    str(PYTHON_PKG_DIR),
    str(INTEGRATIONS_DIR / "langchain"),
    str(INTEGRATIONS_DIR / "llamaindex"),
    str(INTEGRATIONS_DIR / "autogen"),
    str(INTEGRATIONS_DIR / "haystack"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from vergedocs import extract_document  # noqa: E402
from vergedocs_converter import (  # noqa: E402
    Document as HaystackDocument,
    VergeDocsConverter,
    VergeDocsConverterError,
)
from vergedocs_function import (  # noqa: E402
    VERGEDOCS_TOOL_SCHEMA as AUTOGEN_TOOL_SCHEMA,
    VergeDocsFunctionError,
    create_vergedocs_function,
    register_vergedocs_tool,
    vergedocs_extract as autogen_extract,
)
from vergedocs_loader import (  # noqa: E402
    Document as LangChainDocument,
    VergeDocsLoader,
    VergeDocsLoaderError,
)
from vergedocs_reader import (  # noqa: E402
    Document as LlamaDocument,
    VergeDocsReader,
    VergeDocsReaderError,
)

# Load crewai/vergedocs_tool.py and openai-agents/vergedocs_tool.py explicitly
# since both modules are named vergedocs_tool.py for standalone drop-in use.
import importlib.util as _importlib_util  # noqa: E402


def _load_module(name: str, path: Path) -> Any:
    spec = _importlib_util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = _importlib_util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


crewai_mod = _load_module(
    "crewai_vergedocs_tool",
    INTEGRATIONS_DIR / "crewai" / "vergedocs_tool.py",
)
openai_agents_mod = _load_module(
    "openai_agents_vergedocs_tool",
    INTEGRATIONS_DIR / "openai-agents" / "vergedocs_tool.py",
)

FIXTURE_XER = CORPUS_DIR / "construction_schedule.xer"
FIXTURE_VSDX = CORPUS_DIR / "network_architecture.vsdx"
FIXTURE_FIRE = CORPUS_DIR / "irs_fire_1099.txt"
N8N_WORKFLOW_PATH = INTEGRATIONS_DIR / "n8n" / "vergedocs-airgap-workflow.json"
DIFY_OPENAPI_PATH = INTEGRATIONS_DIR / "dify-flowise" / "vergedocs-openapi-tool.yaml"
FLOWISE_TOOL_PATH = INTEGRATIONS_DIR / "dify-flowise" / "flowise-custom-tool.json"


# ---------------------------------------------------------------------------
# Local Airgap-Compatible Mock HTTP Server Fixture
# ---------------------------------------------------------------------------


@pytest.fixture()
def airgap_mock_server():
    """Spin up a lightweight local HTTP server implementing POST /v1/extract."""
    recorded_requests: list[dict[str, Any]] = []

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            req_meta = {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "filename": self.headers.get("X-Filename"),
                "format": self.headers.get("X-Format"),
                "chunk_size": self.headers.get("X-Chunk-Size"),
                "unmask_tin": self.headers.get("X-Unmask-Tin"),
                "bytes": len(body),
            }
            recorded_requests.append(req_meta)

            if self.path != "/v1/extract":
                self._write_json(
                    HTTPStatus.NOT_FOUND,
                    {"status": "error", "error": {"code": "not_found", "message": "Unknown endpoint."}},
                )
                return

            if self.headers.get("Authorization") == "Bearer invalid_key":
                self._write_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"status": "error", "error": {"code": "unauthorized", "message": "Invalid API key."}},
                )
                return

            chunk_size = int(self.headers.get("X-Chunk-Size") or "1500")
            unmask_tin = (self.headers.get("X-Unmask-Tin") or "").lower() == "true"
            result = extract_document(
                body,
                filename=self.headers.get("X-Filename"),
                format_hint=self.headers.get("X-Format"),
                chunk_size=chunk_size,
                unmask_tin=unmask_tin,
            )
            self._write_json(HTTPStatus.OK, {"status": "ok", "mode": "airgap", **result})

        def _write_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", recorded_requests
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# 1. LangChain VergeDocsLoader Tests
# ---------------------------------------------------------------------------


def test_langchain_loader_local_xer_chunks_and_single():
    loader = VergeDocsLoader(FIXTURE_XER, api_url="", api_key="")
    docs = loader.load()

    assert len(docs) >= 2
    assert all(isinstance(d, LangChainDocument) for d in docs)
    assert all(d.page_content.strip() for d in docs)

    first = docs[0]
    assert first.metadata["format"] == "xer"
    assert first.metadata["filename"] == "construction_schedule.xer"
    assert first.metadata["chunk_id"] == "chunk_0001"
    assert first.metadata["chunk_index"] == 0
    assert first.metadata["document_metadata"]["task_count"] == 60
    assert first.metadata["document_metadata"]["wbs_count"] == 8
    assert first.metadata["table_count"] >= 1

    # Single-document mode returns full Markdown in one Document
    single_docs = VergeDocsLoader(FIXTURE_XER, mode="single", api_url="", api_key="").load()
    assert len(single_docs) == 1
    assert "# Primavera P6 Schedule (XER)" in single_docs[0].page_content
    assert "chunk_id" not in single_docs[0].metadata


def test_langchain_loader_local_vsdx_and_fire():
    vsdx_docs = VergeDocsLoader(FIXTURE_VSDX, api_url="", api_key="").load()
    assert len(vsdx_docs) >= 1
    assert vsdx_docs[0].metadata["format"] == "vsdx"
    assert vsdx_docs[0].metadata["document_metadata"]["page_count"] == 2
    assert vsdx_docs[0].metadata["document_metadata"]["connector_count"] == 20

    # IRS FIRE 1099 defaults to masked TINs and preserves leading-zero ZIPs
    fire_docs = VergeDocsLoader(FIXTURE_FIRE, mode="single", api_url="", api_key="").load()
    assert len(fire_docs) == 1
    fire_doc = fire_docs[0]
    assert fire_doc.metadata["format"] == "fire"
    assert fire_doc.metadata["document_metadata"]["payee_count"] == 25
    assert fire_doc.metadata["document_metadata"]["validation"]["tin_masked"] is True
    assert "02108" in fire_doc.page_content


def test_langchain_loader_lazy_load_and_multi_file():
    loader = VergeDocsLoader(
        [FIXTURE_XER, FIXTURE_VSDX, FIXTURE_FIRE],
        mode="single",
        extra_metadata={"pipeline": "rag_ingest"},
        api_url="",
        api_key="",
    )
    gen = loader.lazy_load()
    assert iter(gen) is gen  # true iterator / generator
    docs = list(gen)

    assert len(docs) == 3
    assert [d.metadata["format"] for d in docs] == ["xer", "vsdx", "fire"]
    assert all(d.metadata["pipeline"] == "rag_ingest" for d in docs)


def test_langchain_loader_remote_airgap_http(airgap_mock_server):
    base_url, recorded = airgap_mock_server
    loader = VergeDocsLoader(
        FIXTURE_VSDX,
        api_url=base_url,
        api_key="vd_test_token",
        format_hint="vsdx",
        chunk_size=1200,
    )
    docs = loader.load()

    assert len(docs) >= 1
    assert docs[0].metadata["format"] == "vsdx"
    assert len(recorded) == 1
    assert recorded[0]["path"] == "/v1/extract"
    assert recorded[0]["authorization"] == "Bearer vd_test_token"
    assert recorded[0]["filename"] == "network_architecture.vsdx"
    assert recorded[0]["format"] == "vsdx"
    assert recorded[0]["chunk_size"] == "1200"

    # Error propagation on HTTP 401
    bad_loader = VergeDocsLoader(FIXTURE_VSDX, api_url=base_url, api_key="invalid_key")
    with pytest.raises(VergeDocsLoaderError) as exc_info:
        bad_loader.load()
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "unauthorized"


# ---------------------------------------------------------------------------
# 2. LlamaIndex VergeDocsReader Tests
# ---------------------------------------------------------------------------


def test_llamaindex_reader_chunks_and_single_modes():
    reader = VergeDocsReader(mode="chunks", api_url="", api_key="")
    extra = {"tenant": "engineering", "batch": 7}
    chunk_docs = reader.load_data(FIXTURE_XER, extra_info=extra)

    assert len(chunk_docs) >= 2
    assert all(isinstance(d, LlamaDocument) for d in chunk_docs)
    assert chunk_docs[0].id_ == "construction_schedule.xer#chunk_0001"
    assert chunk_docs[0].get_content() == chunk_docs[0].text
    assert chunk_docs[0].metadata["format"] == "xer"
    assert chunk_docs[0].metadata["tenant"] == "engineering"
    assert chunk_docs[0].metadata["batch"] == 7
    assert extra == {"tenant": "engineering", "batch": 7}  # caller dict unchanged

    # Single-Document mode override
    single_docs = reader.load_data(FIXTURE_VSDX, mode="single")
    assert len(single_docs) == 1
    assert single_docs[0].id_ == "network_architecture.vsdx"
    assert single_docs[0].metadata["format"] == "vsdx"
    assert single_docs[0].metadata["document_metadata"]["connector_count"] == 20


def test_llamaindex_reader_fire_fixture_and_unmask_option():
    reader = VergeDocsReader(mode="single", api_url="", api_key="")
    masked = reader.load_data(FIXTURE_FIRE)[0]
    assert masked.metadata["format"] == "fire"
    assert masked.metadata["document_metadata"]["validation"]["tin_masked"] is True

    unmasked = reader.load_data(FIXTURE_FIRE, unmask_tin=True)[0]
    assert unmasked.metadata["document_metadata"]["validation"]["tin_masked"] is False


def test_llamaindex_reader_remote_airgap_http(airgap_mock_server):
    base_url, recorded = airgap_mock_server
    reader = VergeDocsReader(api_url=base_url, api_key="vd_llama_key", chunk_size=1000)
    docs = reader.load_data(FIXTURE_FIRE, extra_info={"source_queue": "tax-1099"})

    assert len(docs) >= 1
    assert docs[0].metadata["format"] == "fire"
    assert docs[0].metadata["source_queue"] == "tax-1099"
    assert recorded[-1]["authorization"] == "Bearer vd_llama_key"
    assert recorded[-1]["filename"] == "irs_fire_1099.txt"
    assert recorded[-1]["chunk_size"] == "1000"

    bad_reader = VergeDocsReader(api_url=base_url, api_key="invalid_key")
    with pytest.raises(VergeDocsReaderError) as exc_info:
        bad_reader.load_data(FIXTURE_FIRE)
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "unauthorized"


# ---------------------------------------------------------------------------
# 3. n8n Airgap Workflow JSON Validation
# ---------------------------------------------------------------------------


def test_n8n_workflow_json_structure_and_graph_integrity():
    assert N8N_WORKFLOW_PATH.is_file()
    workflow = json.loads(N8N_WORKFLOW_PATH.read_text(encoding="utf-8"))

    assert isinstance(workflow.get("name"), str) and "VergeDocs Airgap" in workflow["name"]
    assert isinstance(workflow.get("nodes"), list) and len(workflow["nodes"]) >= 5
    assert isinstance(workflow.get("connections"), dict)
    assert isinstance(workflow.get("settings"), dict)

    nodes_by_name: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    for node in workflow["nodes"]:
        assert node["id"] not in seen_ids, f"Duplicate node id: {node['id']}"
        seen_ids.add(node["id"])
        assert node["name"] not in nodes_by_name, f"Duplicate node name: {node['name']}"
        nodes_by_name[node["name"]] = node
        assert isinstance(node.get("type"), str)
        assert isinstance(node.get("position"), list) and len(node["position"]) == 2

    # Required node types: Webhook, Watch Folder, HTTP Request to Airgap, Code chunk splitter, Output
    node_types = {n["type"] for n in workflow["nodes"]}
    assert "n8n-nodes-base.webhook" in node_types
    assert "n8n-nodes-base.localFileTrigger" in node_types
    assert "n8n-nodes-base.httpRequest" in node_types
    assert "n8n-nodes-base.code" in node_types
    assert "n8n-nodes-base.set" in node_types

    # Validate HTTP Request node hits POST http://vergedocs-airgap:8080/v1/extract
    http_node = next(n for n in workflow["nodes"] if n["type"] == "n8n-nodes-base.httpRequest")
    assert http_node["parameters"]["method"] == "POST"
    assert http_node["parameters"]["url"] == "http://vergedocs-airgap:8080/v1/extract"
    assert http_node["parameters"]["contentType"] == "multipart-form-data"

    # Validate every connection references existing source & target node names
    connections = workflow["connections"]
    assert len(connections) >= 4
    for src_name, port_map in connections.items():
        assert src_name in nodes_by_name, f"Unknown source node in connections: {src_name}"
        for branches in port_map.values():
            for branch in branches:
                for edge in branch:
                    assert edge["node"] in nodes_by_name, f"Unknown target node in connections: {edge['node']}"

    # Verify end-to-end wiring from both triggers to Airgap Extract -> Split RAG Chunks -> RAG Vector Chunk Output
    assert connections["Webhook Ingest"]["main"][0][0]["node"] == "VergeDocs Airgap Extract"
    assert connections["Watch Folder Trigger"]["main"][0][0]["node"] == "Read Watch File"
    assert connections["Read Watch File"]["main"][0][0]["node"] == "VergeDocs Airgap Extract"
    assert connections["VergeDocs Airgap Extract"]["main"][0][0]["node"] == "Split RAG Chunks"
    assert connections["Split RAG Chunks"]["main"][0][0]["node"] == "RAG Vector Chunk Output"



# ---------------------------------------------------------------------------
# 4. CrewAI VergeDocsExtractTool Tests
# ---------------------------------------------------------------------------


def test_crewai_tool_markdown_json_and_cli_fallback():
    tool = crewai_mod.VergeDocsExtractTool(api_url="", api_key="")
    assert tool.name == "vergedocs_extract"
    assert "Primavera P6" in tool.description
    schema = tool.args_schema.model_json_schema()
    assert schema["required"] == ["file_path"]
    assert "file_path" in schema["properties"]

    md_out = tool.run(file_path=str(FIXTURE_XER))
    assert "# Primavera P6 Schedule (XER)" in md_out

    json_out = tool(file_path=str(FIXTURE_FIRE), output_format="json", max_chunks=2)
    parsed = json.loads(json_out)
    assert parsed["ok"] is True
    assert parsed["format"] == "fire"
    assert parsed["metadata"]["payee_count"] == 25
    assert parsed["metadata"]["validation"]["tin_masked"] is True
    assert parsed["returned_chunks"] <= 2

    # Callable wrapper + CLI routing fallback
    cli_json = crewai_mod.vergedocs_extract(
        FIXTURE_VSDX,
        output_format="json",
        api_url="",
        prefer_cli=True,
    )
    cli_parsed = json.loads(cli_json)
    assert cli_parsed["format"] == "vsdx"
    assert cli_parsed["metadata"]["connector_count"] == 20


def test_crewai_tool_remote_airgap_http(airgap_mock_server):
    base_url, recorded = airgap_mock_server
    tool = crewai_mod.VergeDocsExtractTool(
        api_url=base_url,
        api_key="vd_crew_key",
        output_format="json",
        chunk_size=1100,
    )
    res = json.loads(tool.run(file_path=str(FIXTURE_VSDX), format_hint="vsdx"))
    assert res["ok"] is True
    assert res["format"] == "vsdx"
    assert recorded[-1]["authorization"] == "Bearer vd_crew_key"
    assert recorded[-1]["chunk_size"] == "1100"

    bad_tool = crewai_mod.VergeDocsExtractTool(api_url=base_url, api_key="invalid_key")
    with pytest.raises(crewai_mod.VergeDocsToolError) as exc_info:
        bad_tool.run(file_path=str(FIXTURE_VSDX))
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "unauthorized"


# ---------------------------------------------------------------------------
# 5. AutoGen Tool Function & Schema Tests
# ---------------------------------------------------------------------------


def test_autogen_schema_local_extraction_and_registration():
    assert AUTOGEN_TOOL_SCHEMA["type"] == "function"
    fn_spec = AUTOGEN_TOOL_SCHEMA["function"]
    assert fn_spec["name"] == "vergedocs_extract"
    assert fn_spec["parameters"]["required"] == ["file_path"]
    assert fn_spec["parameters"]["additionalProperties"] is False

    res = autogen_extract(str(FIXTURE_XER), max_chunks=3, api_url="", api_key="")
    assert res["ok"] is True
    assert res["format"] == "xer"
    assert res["metadata"]["task_count"] == 60
    assert res["returned_chunks"] <= 3
    assert len(res["chunks"]) == res["returned_chunks"]

    # Mock AutoGen v0.2 ConversableAgent registration contract
    class _MockAgent:
        def __init__(self) -> None:
            self.llm_tools: list[tuple[str, str, Any]] = []
            self.exec_tools: list[tuple[str, Any]] = []

        def register_for_llm(self, *, name: str, description: str):
            def _dec(fn):
                self.llm_tools.append((name, description, fn))
                return fn

            return _dec

        def register_for_execution(self, *, name: str):
            def _dec(fn):
                self.exec_tools.append((name, fn))
                return fn

            return _dec

    caller = _MockAgent()
    executor = _MockAgent()
    bound = create_vergedocs_function(api_url="", api_key="", max_chunks=2)
    registered = register_vergedocs_tool(caller, executor, func=bound)

    assert len(caller.llm_tools) == 1
    assert len(executor.exec_tools) == 1
    assert caller.llm_tools[0][0] == "vergedocs_extract"
    fire_res = registered(str(FIXTURE_FIRE))
    assert fire_res["format"] == "fire"
    assert fire_res["returned_chunks"] <= 2


def test_autogen_remote_airgap_http(airgap_mock_server):
    base_url, recorded = airgap_mock_server
    bound = create_vergedocs_function(api_url=base_url, api_key="vd_ag_key", chunk_size=1300)
    res = bound(str(FIXTURE_VSDX), format_hint="vsdx")

    assert res["ok"] is True
    assert res["format"] == "vsdx"
    assert recorded[-1]["authorization"] == "Bearer vd_ag_key"
    assert recorded[-1]["chunk_size"] == "1300"

    with pytest.raises(VergeDocsFunctionError) as exc_info:
        autogen_extract(str(FIXTURE_VSDX), api_url=base_url, api_key="invalid_key")
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "unauthorized"


# ---------------------------------------------------------------------------
# 6. Haystack v2 @component Converter Tests
# ---------------------------------------------------------------------------


def test_haystack_converter_normalized_dicts_and_provenance():
    assert getattr(VergeDocsConverter, "__haystack_component__", False) is True
    assert getattr(VergeDocsConverter.run, "__haystack_output_types__", None) == {
        "documents": list[dict[str, Any]]
    }

    converter = VergeDocsConverter(mode="chunks", api_url="", api_key="")
    out = converter.run(
        sources=[FIXTURE_XER, FIXTURE_FIRE],
        meta=[{"tenant": "infra"}, {"tenant": "tax"}],
    )
    docs = out["documents"]
    assert len(docs) >= 3
    assert all(isinstance(d, dict) for d in docs)

    first = docs[0]
    assert set(["id", "content", "meta"]).issubset(first.keys())
    assert first["meta"]["format"] == "xer"
    assert first["meta"]["tenant"] == "infra"
    prov = first["meta"]["provenance"]
    assert prov["filename"] == "construction_schedule.xer"
    assert len(prov["sha256"]) == 64
    assert prov["byte_size"] > 0
    assert prov["extraction_mode"] == "local"
    assert prov["chunk_id"] == "chunk_0001"

    # Optional Document object output mode
    doc_converter = VergeDocsConverter(mode="single", as_documents=True, api_url="", api_key="")
    doc_objs = doc_converter.run(sources=[FIXTURE_VSDX])["documents"]
    assert len(doc_objs) == 1
    assert isinstance(doc_objs[0], HaystackDocument)
    assert doc_objs[0].meta["format"] == "vsdx"
    assert doc_objs[0].meta["provenance"]["chunk_id"] == "full"


def test_haystack_converter_remote_airgap_http_and_errors(airgap_mock_server):
    base_url, recorded = airgap_mock_server
    converter = VergeDocsConverter(api_url=base_url, api_key="vd_hs_key", chunk_size=900)
    docs = converter.run(sources=[FIXTURE_VSDX], meta={"pipeline": "haystack-v2"})["documents"]

    assert len(docs) >= 1
    assert docs[0]["meta"]["provenance"]["extraction_mode"] == "airgap_http"
    assert docs[0]["meta"]["pipeline"] == "haystack-v2"
    assert recorded[-1]["authorization"] == "Bearer vd_hs_key"
    assert recorded[-1]["chunk_size"] == "900"

    with pytest.raises(ValueError):
        converter.run(sources=[FIXTURE_VSDX], meta=[{"a": 1}, {"b": 2}])

    bad_conv = VergeDocsConverter(api_url=base_url, api_key="invalid_key")
    with pytest.raises(VergeDocsConverterError) as exc_info:
        bad_conv.run(sources=[FIXTURE_VSDX])
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "unauthorized"


# ---------------------------------------------------------------------------
# 7. OpenAI Agents SDK @function_tool Tests
# ---------------------------------------------------------------------------


def test_openai_agents_function_tool_sync_and_async():
    tool = openai_agents_mod.vergedocs_extract
    assert tool.name == "vergedocs_extract"
    assert tool.strict_json_schema is True
    schema = tool.params_json_schema
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert "file_path" in schema["required"]

    sync_res = openai_agents_mod.extract_document_sync(
        str(FIXTURE_XER),
        max_chunks=2,
        api_url="",
        api_key="",
    )
    assert sync_res["ok"] is True
    assert sync_res["format"] == "xer"
    assert sync_res["returned_chunks"] <= 2

    async_res = asyncio.run(
        openai_agents_mod.extract_document_async(
            str(FIXTURE_FIRE),
            unmask_tin=False,
            api_url="",
            api_key="",
        )
    )
    assert async_res["format"] == "fire"
    assert async_res["metadata"]["validation"]["tin_masked"] is True

    # Simulate OpenAI Agents Runner invoking FunctionTool.on_invoke_tool
    bound_tool = openai_agents_mod.create_vergedocs_agent_tool(
        api_url="",
        api_key="",
        max_chunks=1,
    )
    raw_json = asyncio.run(
        bound_tool.on_invoke_tool(None, json.dumps({"file_path": str(FIXTURE_VSDX)}))
    )
    invoked = json.loads(raw_json)
    assert invoked["ok"] is True
    assert invoked["format"] == "vsdx"
    assert invoked["returned_chunks"] == 1


def test_openai_agents_remote_airgap_http(airgap_mock_server):
    base_url, recorded = airgap_mock_server
    tool = openai_agents_mod.create_vergedocs_agent_tool(
        api_url=base_url,
        api_key="vd_oa_key",
        chunk_size=1000,
    )
    raw_json = asyncio.run(
        tool.on_invoke_tool(None, json.dumps({"file_path": str(FIXTURE_VSDX), "format_hint": "vsdx"}))
    )
    payload = json.loads(raw_json)
    assert payload["ok"] is True
    assert payload["format"] == "vsdx"
    assert recorded[-1]["authorization"] == "Bearer vd_oa_key"
    assert recorded[-1]["chunk_size"] == "1000"

    with pytest.raises(openai_agents_mod.VergeDocsAgentToolError) as exc_info:
        openai_agents_mod.extract_document_sync(
            str(FIXTURE_VSDX),
            api_url=base_url,
            api_key="invalid_key",
        )
    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "unauthorized"


# ---------------------------------------------------------------------------
# 8. Dify OpenAPI 3.1 & Flowise Custom Tool Validation
# ---------------------------------------------------------------------------


def test_dify_openapi_yaml_and_flowise_custom_tool_json():
    assert DIFY_OPENAPI_PATH.is_file()
    spec = yaml.safe_load(DIFY_OPENAPI_PATH.read_text(encoding="utf-8"))
    assert spec["openapi"] == "3.1.0"
    assert "VergeDocs Airgap" in spec["info"]["title"]
    server_urls = [s["url"] for s in spec["servers"]]
    assert "http://localhost:8080" in server_urls
    assert "http://vergedocs-airgap:8080" in server_urls

    paths = spec["paths"]
    assert "/v1/extract" in paths and "post" in paths["/v1/extract"]
    assert "/v1/jobs" in paths and "post" in paths["/v1/jobs"]
    assert "/v1/jobs/{jobId}" in paths and "get" in paths["/v1/jobs/{jobId}"]
    assert "/v1/health" in paths and "/v1/formats" in paths
    assert "bearerAuth" in spec["components"]["securitySchemes"]

    assert FLOWISE_TOOL_PATH.is_file()
    flowise = json.loads(FLOWISE_TOOL_PATH.read_text(encoding="utf-8"))
    assert flowise["name"] == "vergedocs_airgap_extract"
    assert isinstance(flowise["description"], str) and "/v1/extract" in flowise["description"]
    schema_fields = json.loads(flowise["schema"])
    prop_names = {item["property"] for item in schema_fields}
    assert {"filePath", "format", "chunkSize", "unmaskTin", "useJobs"}.issubset(prop_names)
    assert "/v1/extract" in flowise["func"]
    assert "/v1/jobs" in flowise["func"]
