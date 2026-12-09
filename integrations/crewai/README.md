# VergeDocs for CrewAI

Standalone CrewAI-compatible `BaseTool` (`VergeDocsExtractTool`) and callable wrapper (`vergedocs_extract`) for legacy enterprise documents — Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument (`.ods`/`.odt`/`.odp`), RTF, `.eml`/`.mbox`, XPS, plus `.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, and `.pst` via **VergeDocs Airgap** or **VergeDocs Cloud API**.

- **Zero mandatory dependencies** — subclasses `crewai.tools.BaseTool` automatically when `crewai` is installed, or runs standalone with a clean duck-typed `BaseTool` fallback.
- **Triple execution routing** — 100% offline via the `vergedocs` Python package, offline via `vergedocs extract --json` CLI subprocess, or over HTTP via `VERGEDOCS_URL` (`http://localhost:8080` Airgap).
- **Markdown or structured JSON output** — return clean RAG-ready Markdown directly to CrewAI agents or structured JSON (`tables`, `chunks`, `metadata`) for downstream crew tasks.

## 3-Line Quickstart

```bash
pip install vergedocs
```

```python
from vergedocs_tool import VergeDocsExtractTool

tool = VergeDocsExtractTool()
markdown = tool.run(file_path="construction_schedule.xer")
```

## Using Inside a CrewAI Agent

```python
from crewai import Agent, Crew, Task
from vergedocs_tool import VergeDocsExtractTool

extract_tool = VergeDocsExtractTool(
    api_url="http://localhost:8080",  # omit for 100% offline local extraction
    output_format="json",
    max_chunks=10,
)

analyst = Agent(
    role="Project Controls Analyst",
    goal="Inspect Primavera P6 (.xer) and MS Project (.mpp) schedules accurately.",
    backstory="Specializes in critical-path scheduling and risk review.",
    tools=[extract_tool],
)
```

## Callable Wrapper & CLI Fallback

```python
from vergedocs_tool import vergedocs_extract

# Route through offline `vergedocs` package (or CLI with prefer_cli=True)
result_json = vergedocs_extract(
    "irs_fire_1099.txt",
    output_format="json",
    api_url="",
)
```

## Self-Hosted VergeDocs Airgap (Zero-Egress VPC)

```bash
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
```

```python
from vergedocs_tool import VergeDocsExtractTool

tool = VergeDocsExtractTool(api_url="http://localhost:8080")
print(tool.run(file_path="master_schedule.mpp"))
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
