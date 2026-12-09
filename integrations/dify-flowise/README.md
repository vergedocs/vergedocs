# VergeDocs Airgap for Dify & Flowise

Ready-to-import low-code tool definitions for **Dify** (OpenAPI 3.1 Custom Tool schema) and **Flowise** (Custom Tool JSON), connecting directly to your self-hosted **VergeDocs Airgap** container (`/v1/extract` and `/v1/jobs`) or **VergeDocs Cloud API** (`https://api.vergedocs.com`).

## 1. Start VergeDocs Airgap

Run `vergedocs/airgap` on the same Docker network as Dify or Flowise so zero document bytes ever leave your VPC:

```bash
docker run -d --name vergedocs-airgap -p 8080:8080 \
  -e VERGEDOCS_EVAL_MODE=1 \
  vergedocs/airgap
```

## 2. Import Into Dify (OpenAPI 3.1 Custom Tool)

1. Open Dify → **Tools** → **Custom** → **Create Custom Tool**.
2. Paste or import `vergedocs-openapi-tool.yaml`.
3. Set the server URL to `http://vergedocs-airgap:8080` (Docker network) or `http://localhost:8080` (local), and optionally configure Bearer API key auth for `https://api.vergedocs.com`.
4. Use `extractDocument` (`POST /v1/extract`) for immediate extraction or `createExtractionJob` / `getExtractionJob` (`/v1/jobs`) for queued workloads inside Dify Chatflows and Workflows.

## 3. Import Into Flowise (Custom Tool JSON)

1. Open Flowise → **Tools** → **Load** (or **Create** → **Import JSON**) and select `flowise-custom-tool.json`.
2. Set `VERGEDOCS_URL` (e.g. `http://vergedocs-airgap:8080` or `http://localhost:8080`) and optional `VERGEDOCS_API_KEY` in Flowise Variables (`$vars`) or environment variables.
3. Attach **vergedocs_airgap_extract** to a **Tool Agent** or **Conversational Agent** node. Set `useJobs: true` when routing through async `/v1/jobs`.

---

<sub>© 2026 VergeDocs · [vergedocs.com](https://vergedocs.com)</sub>
