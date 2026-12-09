# VergeDocs Airgap — AWS EKS Air-Gapped VPC Module

Terraform module provisioning an isolated, zero-internet-egress AWS VPC and private EKS cluster for **VergeDocs Airgap** (`vergedocs/airgap`).

## Security Controls

- **Zero Internet Egress:** Provisions private isolated subnets with **no** `aws_internet_gateway`, **no** `aws_nat_gateway`, and **no** `0.0.0.0/0` route.
- **Private EKS Control Plane:** Sets `endpoint_public_access = false` and `endpoint_private_access = true`, restricting API access strictly to `var.vpc_cidr`.
- **KMS Encryption Everywhere:** Creates a customer-managed KMS key with automatic annual rotation (`enable_key_rotation = true`) encrypting EKS Kubernetes `secrets`, default `gp3` EBS worker volumes, and CloudWatch control-plane logs.
- **IMDSv2 Hardening:** Enforces `http_tokens = "required"` and `http_put_response_hop_limit = 1` on worker nodes.
- **Optional PrivateLink Endpoints:** When `enable_vpc_endpoints = true` (default), provisions PrivateLink interface endpoints (`ecr.api`, `ecr.dkr`, `sts`, `logs`, `ec2`) and an S3 gateway endpoint so nodes pull mirrored `vergedocs/airgap` images from private ECR without internet access.

## Usage

```hcl
module "vergedocs_airgap_eks" {
  source = "./enterprise/terraform/aws-eks"

  aws_region            = "us-east-1"
  cluster_name          = "vergedocs-airgap-prod"
  vpc_cidr              = "10.42.0.0/16"
  availability_zones    = ["us-east-1a", "us-east-1b"]
  isolated_subnet_cidrs = ["10.42.1.0/24", "10.42.2.0/24"]
  enable_vpc_endpoints  = true
}
```

After provisioning, deploy the Helm chart at `enterprise/helm/vergedocs-airgap/` with `NetworkPolicy` (`egress: []`) enabled and your mirrored ECR image digest pinned.

---

*© 2026 VergeDocs — https://vergedocs.com/airgap/ — `support@vergedocs.com`*
