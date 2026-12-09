# VergeDocs for Vercel AI SDK

Zero-dependency ESM tool definition (`vergeDocsExtractTool`) for Vercel AI SDK `generateText` and `streamText`. Gives your LLM agent deterministic, offline-capable extraction for Primavera P6 (`.xer`), Microsoft Visio (`.vsdx`), IRS Pub. 1220 FIRE 1099 (`.txt`/`.fire`), OpenDocument, RTF, `.eml`/`.mbox`, CSV, plus enterprise formats (`.mpp`, `.pub`, `.mdb`/`.accdb`, `.wpd`, `.pst`) via **VergeDocs Airgap** or **VergeDocs Cloud API**.

## 3-Line Quickstart

```js
import { generateText } from "ai";
import { vergeDocsExtractTool } from "./integrations/vercel-ai/tool.mjs";

const { text } = await generateText({
  model,
  tools: { extractDocument: vergeDocsExtractTool },
  prompt: "Extract ./construction_schedule.xer and list the critical-path WBS phases.",
});
```

> **Note for Vercel AI SDK v4/v5 strict schema wrappers:** If your provider expects a wrapped schema helper, pass `parameters: jsonSchema(vergeDocsExtractTool.parameters)` (or `inputSchema: jsonSchema(vergeDocsExtractTool.parameters)`) using `jsonSchema` from `"ai"`.

## Pointing at Self-Hosted VergeDocs Airgap

Use `createVergeDocsExtractTool` (or set `VERGEDOCS_URL=http://localhost:8080`) to route extraction through your zero-egress `docker run vergedocs/airgap` container:

```bash
docker run --rm -p 8080:8080 -e VERGEDOCS_EVAL_MODE=1 vergedocs/airgap
```

```js
import { streamText } from "ai";
import { createVergeDocsExtractTool } from "./integrations/vercel-ai/tool.mjs";

const extractDocument = createVergeDocsExtractTool({
  url: "http://localhost:8080",
  maxChunks: 12,
});

const result = streamText({
  model,
  tools: { extractDocument },
  prompt: "Summarize the network topology inside ./network_architecture.vsdx.",
});
```

## Tool Parameters & Return Shape

| Parameter | Type | Required | Description |
|---|---|---|---|
| `filePath` | `string` | Yes | Local path to the document file |
| `format` | `string` | No | Explicit format hint (`xer`, `vsdx`, `fire`, `csv`, `ods`, `mpp`, etc.) |
| `chunkSize` | `integer` | No | Target RAG chunk size in characters (`200`–`32000`, default `1500`) |
| `unmaskTin` | `boolean` | No | Disable default IRS FIRE 1099 TIN masking (default `false`) |
| `maxChunks` | `integer` | No | Cap the number of returned chunks to keep LLM context compact |

`execute()` returns:

```json
{
  "ok": true,
  "filePath": "./construction_schedule.xer",
  "format": "xer",
  "mediaType": "text/plain",
  "engine": "vergedocs-js-xer",
  "elapsedMs": 2.4,
  "metadata": { "project_count": 1, "wbs_count": 8, "task_count": 60 },
  "markdown": "# Primavera P6 Schedule (XER)...",
  "tableCount": 4,
  "tables": [],
  "chunkCount": 6,
  "returnedChunks": 6,
  "chunks": []
}
```

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
