# VergeDocs Airgap — AWS Marketplace Seller Submission Guide

**Product:** VergeDocs Airgap (`vergedocs/airgap`)  
**Target Marketplace:** AWS Marketplace (Container Product — Amazon EKS & Amazon ECS)  
**Pricing Dimensions:** `airgap_core_annual` (`$12,000/yr`) · `airgap_regulated_annual` (`$25,000/yr`)  
**Support Contact:** `support@vergedocs.com` · **Security Portal:** https://vergedocs.com/security/  
**Copyright:** `© 2026 VergeDocs`

---

## 1. Day-1 Prerequisites (When Operating LLC Tax & Banking Clear)

Complete these account-level checks in the AWS Marketplace Management Portal before creating the public product listing:

1. **Seller Registration & Tax Profile:**
   - Sign into the AWS Partner / AWS Marketplace Management Portal with your root or dedicated Marketplace Admin IAM account.
   - Submit the **Operating LLC tax profile** (W-9 / EIN legal name and business address).
   - Link the **Operating LLC business checking account** for AWS Marketplace disbursements and verify banking status shows `Verified`.
2. **Seller IAM Permissions:**
   - Attach `AWSMarketplaceSellerFullAccess` (or scoped `aws-marketplace:*` seller catalog + ECR repository request permissions) to your release operator IAM role.
   - Verify `aws sts get-caller-identity` and `aws ecr get-login-password --region us-east-1` work locally.
3. **Verify Pre-Launch Clean-Room Packaging:**
   - Confirm `enterprise/aws-marketplace/aws-marketplace-listing.json`, `cloudformation-eks.yaml`, `metering.py`, and `package_ecr.sh` pass automated tests and clean-room checks (`EXIT 0`).

---

## 2. Create Container Product & Request AWS Marketplace ECR Repo

1. Open **AWS Marketplace Management Portal -> Products -> Container products -> Create container product**.
2. Generate a new **Product ID / Product Code** and record it (replacing `REPLACE_WITH_AWS_MARKETPLACE_PRODUCT_CODE` in deployment examples).
3. Under **Container Images -> Request new repository**, request an AWS Marketplace ECR repository in `us-east-1` (`709825985650.dkr.ecr.us-east-1.amazonaws.com/<repo>`).
4. Record the assigned `<repo>` path (for example `vergedocs-airgap/airgap`).

---

## 3. Build SBOM & Push `linux/amd64` Container Image

Run the packaging script from a Linux/macOS/WSL2 Docker host with `aws` CLI v2 and `python3` installed:

```bash
chmod +x enterprise/aws-marketplace/package_ecr.sh
./enterprise/aws-marketplace/package_ecr.sh <repo> 1.0.0
```

What `package_ecr.sh` verifies and executes automatically:
1. Runs `enterprise/sbom/generate_sbom.py` to refresh `enterprise/sbom/vergedocs-airgap-sbom.cdx.json` (CycloneDX 1.5).
2. Builds `vergedocs/airgap:1.0.0` strictly for `linux/amd64` from `airgap-engine/Dockerfile`.
3. Logs into `709825985650.dkr.ecr.us-east-1.amazonaws.com` via `aws ecr get-login-password`.
4. Tags and pushes `709825985650.dkr.ecr.us-east-1.amazonaws.com/<repo>:1.0.0` and prints the immutable `@sha256:...` digest.

In the AWS Marketplace Portal, wait for AWS automated CVE scanning on the pushed tag to report **Ready for publishing**.

---

## 4. Populate Listing Metadata & Pricing Dimensions

Copy values directly from [`aws-marketplace-listing.json`](aws-marketplace-listing.json):

| Portal Field | Exact Value |
| --- | --- |
| **Product Title** | `VergeDocs Airgap` |
| **Architecture** | `x86_64/linux` (`linux/amd64`) |
| **Supported Formats** | `19` formats (`.xer`, `.vsdx`, `.mpp`, `.pub`, `.wpd`, `.mdb`, `.accdb`, `.pst`, `.eml`, `.mbox`, `.rtf`, `.ods`/`.odt`/`.odp`, `.docx`, `.xlsx`, `.csv`, `.xps`, IRS FIRE 1099) |
| **Support Email** | `support@vergedocs.com` |
| **Security Highlights URL** | `https://vergedocs.com/security/` |
| **Pricing Model** | Contract with Consumption (Annual VPC Subscription) |
| **Dimension 1 (`airgap_core_annual`)** | `$12000/yr` — Standard VPC (up to 8 vCPU cores, all 19 formats, offline Ed25519 license) |
| **Dimension 2 (`airgap_regulated_annual`)** | `$25000/yr` — Enterprise Unlimited / Regulated (unlimited cores, GovCloud/HIPAA/enclave delivery, SBOM + priority SLAs) |
| **EULA / Contract** | Standard Contract for AWS Marketplace (SCMP) or VergeDocs MSLA (`https://vergedocs.com/terms/`) |

---

## 5. Configure Delivery Options (Helm + CloudFormation + Zero-Egress)

Add two delivery options in the portal:

1. **Helm Chart (Amazon EKS):**
   - Package `enterprise/helm/vergedocs-airgap/` (`Chart.yaml` v1.0.0).
   - Reference the AWS Marketplace ECR image `709825985650.dkr.ecr.us-east-1.amazonaws.com/<repo>:1.0.0`.
   - Document the Pod Security Standard `restricted` posture (`UID 10001`, `readOnlyRootFilesystem: true`, `capabilities.drop: [ALL]`, `NetworkPolicy` `egress: []`).
2. **CloudFormation Stack (Private VPC + KMS + Scoped IAM):**
   - Upload or link [`cloudformation-eks.yaml`](cloudformation-eks.yaml).
   - Note that `AWS_MARKETPLACE_METERING` defaults to `"0"` so strict zero-egress `--network none` / `egress: []` enclaves remain 100% offline using Ed25519 keys, while Marketplace-metered VPC deployments set `AWS_MARKETPLACE_METERING=1` using the scoped `MarketplaceWorkloadRole` (`aws-marketplace:RegisterUsage` and `aws-marketplace:MeterUsage` ONLY).

---

## 6. Pre-Submission Verification & Publish

Before clicking **Submit for review**:

1. **Dry-Run Staging Check (Zero-Egress Mode):**
   - Run container with `--network none` and verify `AWS_MARKETPLACE_METERING` unset returns `disabled` in `metering.py` and makes `0` outbound calls.
   - Verify `/v1/health`, `/v1/formats` (19 formats), and `/v1/extract` succeed.
2. **Dry-Run Staging Check (AWS Marketplace Metering Opt-In Mode):**
   - Deploy `cloudformation-eks.yaml` in a test account with PrivateLink endpoints enabled and `EnableMarketplaceMetering=1`.
   - Verify IRSA / ECS task role invokes `RegisterUsage` and `MeterUsage` cleanly without extra IAM permissions.
3. **Clean-Room OpSec Check:**
   - Run `python -m pytest enterprise/tests -v` and `scan_cleanroom.py` (`EXIT 0`).
4. **Submit for AWS Marketplace Catalog Review:**
   - Submit the product in AWS Marketplace Management Portal and respond to any catalog scanner feedback via `support@vergedocs.com`.

---

*© 2026 VergeDocs — https://vergedocs.com/airgap/*
