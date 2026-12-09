# VergeDocs Airgap — Enterprise Procurement & Security Pack

**Self-Hosted, Zero-Egress VPC Document Extraction Engine**  
**Website:** https://vergedocs.com/airgap/ | **Engineering & Security:** support@vergedocs.com | **Billing & POs:** billing@vergedocs.com  

This package contains everything CTOs, CISOs, InfoSec teams, and procurement departments need to evaluate, approve, and deploy **VergeDocs Airgap** (`vergedocs/airgap`) inside private VPCs, Kubernetes clusters, or physically air-gapped enclaves.

---

## Package Index

| File | Audience | Purpose |
| --- | --- | --- |
| [`k8s/vergedocs-airgap-deployment.yaml`](k8s/vergedocs-airgap-deployment.yaml) | Platform / DevSecOps | Production-hardened Kubernetes manifest (`Namespace`, `ServiceAccount`, `Secret` template, `Deployment`, `ClusterIP` `Service`, and strict zero-egress `NetworkPolicy` with `egress: []`). |
| [`SECURITY-ARCHITECTURE-BRIEF.md`](SECURITY-ARCHITECTURE-BRIEF.md) | CISO / CTO / Cloud Security | Executive 2-page technical security brief covering zero-egress data flow, RAM/`tmpfs` zero-retention processing, offline Ed25519 (RFC 8032) licensing, container hardening, SHA-256 supply chain, and honest HIPAA/Legal/GovCloud deployment notes. |
| [`ENTERPRISE-SECURITY-FAQ.md`](ENTERPRISE-SECURITY-FAQ.md) | InfoSec / TPRM / Legal | Pre-answered 20-question enterprise security questionnaire (data residency, encryption, zero logging/PII, zero telemetry, subprocessors = none, container hardening, vulnerability SLAs). |
| [`AIRGAP-ORDER-FORM-TEMPLATE.md`](AIRGAP-ORDER-FORM-TEMPLATE.md) | Procurement / Finance / CTO | Crisp 1-page Annual Enterprise VPC Order Form (`Standard VPC $12,000/yr` vs. `Enterprise Unlimited $25,000/yr`) with Net-30 Invoice/ACH, PO, and Stripe Card options. |

---

## Kubernetes Quickstart (Zero-Egress Deployment)

### 1. Mirror Image to Your Private Registry (Recommended)

Pull or load the verified `vergedocs/airgap:1.0.0` OCI image into your internal registry and pin the digest in `k8s/vergedocs-airgap-deployment.yaml`:

```bash
# Example: verify tarball checksum (Enterprise Unlimited airgap delivery)
sha256sum -c vergedocs-airgap-1.0.0.tar.sha256
docker load -i vergedocs-airgap-1.0.0.tar
docker tag vergedocs/airgap:1.0.0 registry.internal.example/vergedocs/airgap:1.0.0
docker push registry.internal.example/vergedocs/airgap:1.0.0
```

### 2. Deploy the Hardened Manifest

Update the placeholder values in the `vergedocs-airgap-license` Secret (or manage via External Secrets Operator / SealedSecrets / Vault), then apply:

```bash
kubectl apply -f k8s/vergedocs-airgap-deployment.yaml
```

Alternatively, apply the manifest and inject your offline Ed25519 license directly from files without storing tokens in Git:

```bash
kubectl -n vergedocs-airgap create secret generic vergedocs-airgap-license \
  --from-file=VERGEDOCS_LICENSE_KEY=./vergedocs.lic \
  --from-file=VERGEDOCS_PUBLIC_KEY=./vergedocs_pub.pem \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl -n vergedocs-airgap rollout restart deployment/vergedocs-airgap
kubectl -n vergedocs-airgap rollout status deployment/vergedocs-airgap
```

### 3. Authorize Internal Caller Pods

Because `NetworkPolicy/vergedocs-airgap-zero-egress` denies all unauthorized ingress and **100% of outbound egress (`egress: []`)**, label only the internal RAG/ETL/application pods permitted to call port `8080`:

```bash
kubectl label pod <your-app-pod> vergedocs.com/airgap-client=true
```

### 4. Verify Health, Offline License & Extraction

```bash
# Port-forward locally for smoke testing
kubectl -n vergedocs-airgap port-forward svc/vergedocs-airgap 8080:8080 &

# Verify offline Ed25519 license status and airgap posture
curl -s http://127.0.0.1:8080/v1/health | python3 -m json.tool

# List supported native & optional adapter formats
curl -s http://127.0.0.1:8080/v1/formats | python3 -m json.tool

# Extract a proprietary legacy schedule (Primavera P6 .xer) strictly inside your VPC
curl -s -X POST http://127.0.0.1:8080/v1/extract \
  -F "file=@schedule.xer" \
  -F "chunk_size=1500"
```

### 5. Verify Zero-Egress Enforcement

Confirm the `NetworkPolicy` is active and blocks outbound traffic at the CNI layer:

```bash
kubectl -n vergedocs-airgap describe networkpolicy vergedocs-airgap-zero-egress
```

Expected posture:
- `PolicyTypes`: `Ingress`, `Egress`
- `Allowing egress traffic`: `<none>` (100% outbound traffic blocked)
- `Pod Security Standards`: `restricted` (`UID/GID 10001`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`)

---

## Requesting Evaluation Keys or Annual Procurement

- **Offline Evaluation Keys & Technical Reviews:** `support@vergedocs.com`
- **Annual Purchase Orders, Net-30 Invoicing & W-9:** `billing@vergedocs.com`
- **Product Overview & Tier Details:** https://vergedocs.com/airgap/

---

*© 2026 VergeDocs. All rights reserved.*
