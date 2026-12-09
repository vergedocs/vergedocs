# VergeDocs for OpenAI Agents SDK

`@function_tool`-compatible schema and sync/async runner wrappers (`vergedocs_extract`, `create_vergedocs_agent_tool`, `extract_document_sync`, `extract_document_async`) for the OpenAI Agents SDK (`openai-agents`). Extracts legacy enterprise documents — Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument (`.ods`/`.odt`/`.odp`), RTF, `.eml`/`.mbox`, XPS, plus `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst` via **VergeDocs Airgap** or **VergeDocs Cloud API**.

- **Zero mandatory dependencies** — uses `agents.function_tool` when `openai-agents` is installed, or provides a clean duck-typed `FunctionTool` (`name`, `description`, `params_json_schema`, `strict_json_schema`, `on_invoke_tool`) offline.
- **Sync & Async runners** — run synchronously via `extract_document_sync` or non-blocking async via `extract_document_async` / `on_invoke_tool`.
- **Airgap or Local** — runs 100% offline with `pip install vergedocs` or routes to `http://localhost:8080` (`VERGEDOCS_URL`).

## 3-Line Quickstart

```bash
pip install vergedocs
```

```python
from vergedocs_tool import extract_document_sync

result = extract_document_sync("construction_schedule.xer")
print(result["format"], result["metadata"]["task_count"])
```

## Using With OpenAI Agents SDK (`Agent` & `Runner`)

```python
from agents import Agent, Runner
from vergedocs_tool import create_vergedocs_agent_tool

extract_tool = create_vergedocs_agent_tool(
    api_url="http://localhost:8080",  # omit for 100% offline local extraction
    max_chunks=10,
)

agent = Agent(
    name="Enterprise Document Analyst",
    instructions="Use vergedocs_extract to parse legacy enterprise files before answering.",
    tools=[extract_tool],
)

result = Runner.run_sync(agent, "Inspect ./network_architecture.vsdx and list every core switch.")
print(result.final_output)
```

## Async Usage

```python
import asyncio
from vergedocs_tool import extract_document_async

async def main():
    doc = await extract_document_async("irs_fire_1099.txt", max_chunks=4)
    print(doc["format"], doc["returned_chunks"])

asyncio.run(main())
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
