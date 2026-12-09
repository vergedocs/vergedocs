# VergeDocs for AutoGen

Standalone AutoGen tool function (`vergedocs_extract`), OpenAI/AutoGen JSON tool schema (`VERGEDOCS_TOOL_SCHEMA`), and multi-agent registration helpers for legacy enterprise documents — Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument (`.ods`/`.odt`/`.odp`), RTF, `.eml`/`.mbox`, XPS, plus `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst` via **VergeDocs Airgap** or **VergeDocs Cloud API**.

- **Zero mandatory dependencies** — works offline via `pip install vergedocs` or against `vergedocs/airgap` without requiring AutoGen to import the schema/function.
- **Drop-in AutoGen v0.2 & v0.4+ support** — pass `vergedocs_extract` to `register_for_llm`/`register_for_execution`, `autogen.register_function`, or `autogen_core.tools.FunctionTool`.
- **LLM-ready JSON schema** — `VERGEDOCS_TOOL_SCHEMA` ships with strict parameter constraints (`chunk_size`, `format_hint`, `unmask_tin`, `max_chunks`).

## 3-Line Quickstart

```bash
pip install vergedocs
```

```python
from vergedocs_function import vergedocs_extract

result = vergedocs_extract("construction_schedule.xer")
print(result["format"], result["table_count"], result["chunk_count"])
```

## Multi-Agent Registration (AutoGen v0.2)

```python
from autogen import ConversableAgent
from vergedocs_function import create_vergedocs_function, register_vergedocs_tool

extract_fn = create_vergedocs_function(api_url="http://localhost:8080", max_chunks=12)

assistant = ConversableAgent("doc_analyst", llm_config=llm_config)
executor = ConversableAgent("tool_runner", human_input_mode="NEVER")

register_vergedocs_tool(assistant, executor, func=extract_fn)
```

## AutoGen v0.4 (`autogen_core` / `autogen_agentchat`)

```python
from autogen_core.tools import FunctionTool
from vergedocs_function import create_vergedocs_function

tool = FunctionTool(
    create_vergedocs_function(api_url="http://localhost:8080"),
    description="Extract structured Markdown, tables, and RAG chunks from legacy enterprise files.",
)
```

## Tool Schema

Import `VERGEDOCS_TOOL_SCHEMA` directly when configuring raw `llm_config["tools"]`:

```python
from vergedocs_function import VERGEDOCS_TOOL_SCHEMA
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
