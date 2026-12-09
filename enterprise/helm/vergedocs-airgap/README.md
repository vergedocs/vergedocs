# VergeDocs Airgap Helm Chart (`vergedocs-airgap`)

Production-hardened Kubernetes Helm chart for **VergeDocs Airgap** (`vergedocs/airgap`, `v1.0.0`) — a zero-egress, zero-retention deterministic document extraction engine for regulated VPCs and physically air-gapped Kubernetes clusters.

## Security Posture

- **Pod Security Standards (`restricted`):** `runAsNonRoot: true`, `UID/GID 10001`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `seccompProfile.type: RuntimeDefault`, `automountServiceAccountToken: false`.
- **Zero Disk Persistence:** `/tmp` is mounted as a RAM-backed `emptyDir` (`medium: Memory`, `256Mi`).
- **Strict Zero-Egress CNI Firewall:** `NetworkPolicy` sets `policyTypes: [Ingress, Egress]` and `egress: []` (blocks 100% of outbound network connections, including DNS and internet).
- **Offline Ed25519 Licensing:** Verified 100% locally in memory using `VERGEDOCS_LICENSE_KEY` and `VERGEDOCS_PUBLIC_KEY`.
- **Health & Observability:** Startup, readiness, and liveness probes target `GET /v1/health`. Includes a `ServiceMonitor` (`path: /metrics`) for Prometheus Operator environments running a sidecar or metrics exporter.

## Quickstart (Disconnected Private Registry)

1. Mirror and verify the signed OCI image in your private registry:

```bash
sha256sum -c vergedocs-airgap-1.0.0.tar.sha256
docker load -i vergedocs-airgap-1.0.0.tar
docker tag vergedocs/airgap:1.0.0 registry.internal.example/vergedocs/airgap:1.0.0
docker push registry.internal.example/vergedocs/airgap:1.0.0
```

2. Create the namespace with `restricted` Pod Security Admission labels and inject your offline Ed25519 license secret:

```bash
kubectl create namespace vergedocs-airgap
kubectl label namespace vergedocs-airgap \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/audit=restricted \
  pod-security.kubernetes.io/warn=restricted

kubectl -n vergedocs-airgap create secret generic vergedocs-airgap-license \
  --from-file=VERGEDOCS_LICENSE_KEY=./vergedocs.lic \
  --from-file=VERGEDOCS_PUBLIC_KEY=./vergedocs_pub.pem
```

3. Install the chart pinning the immutable image digest:

```bash
helm upgrade --install vergedocs-airgap ./enterprise/helm/vergedocs-airgap \
  --namespace vergedocs-airgap \
  --set image.repository=registry.internal.example/vergedocs/airgap \
  --set image.tag=1.0.0 \
  --set image.digest=sha256:<verified-digest> \
  --set license.existingSecret=vergedocs-airgap-license
```

4. Label authorized caller pods so `NetworkPolicy` permits inbound `:8080` requests:

```bash
kubectl label pod <your-rag-or-etl-pod> vergedocs.com/airgap-client=true
```

## Key Configuration Values

| Parameter | Default | Description |
| --- | --- | --- |
| `image.repository` | `vergedocs/airgap` | Private or OCI registry image path |
| `image.tag` | `"1.0.0"` | Container tag |
| `image.digest` | `""` | Optional immutable `@sha256:...` digest |
| `service.type` | `ClusterIP` | Internal-only Kubernetes Service type |
| `service.port` | `8080` | HTTP extraction API port |
| `license.existingSecret` | `""` | Existing Secret with `VERGEDOCS_LICENSE_KEY` & `VERGEDOCS_PUBLIC_KEY` |
| `networkPolicy.enabled` | `true` | Enforces `egress: []` zero-outbound NetworkPolicy |
| `autoscaling.enabled` | `true` | Enables HorizontalPodAutoscaler (`2`–`10` replicas) |
| `serviceMonitor.enabled` | `true` | Creates Prometheus Operator `ServiceMonitor` scraping `/metrics` |

---

*© 2026 VergeDocs — https://vergedocs.com/airgap/ — `support@vergedocs.com`*
