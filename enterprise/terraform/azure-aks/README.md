# VergeDocs Airgap — Azure AKS Air-Gapped Module

Terraform module provisioning a private, zero-internet-egress Azure Kubernetes Service (AKS) cluster for **VergeDocs Airgap** (`vergedocs/airgap`).

## Security Controls

- **Zero Outbound Internet Routing:** Configures `outbound_type = "none"` on the AKS `network_profile`, `default_outbound_access_enabled = false` on subnets, and attaches an NSG rule (`DenyInternetOutbound`, priority `4096`) explicitly denying outbound traffic to `Internet`.
- **Private Control Plane:** Sets `private_cluster_enabled = true` and `local_account_disabled = true`.
- **Calico NetworkPolicy Support:** Enables `network_policy = "calico"` so the Helm chart's `NetworkPolicy` (`egress: []`) enforces pod-level zero-egress isolation.
- **Private Container Registry:** Optionally creates a Premium ACR with `public_network_access_enabled = false` connected strictly via Azure Private Link (`privatelink.azurecr.io`).

## Usage

```hcl
module "vergedocs_airgap_aks" {
  source = "./enterprise/terraform/azure-aks"

  resource_group_name = "rg-vergedocs-airgap-prod"
  location            = "eastus2"
  cluster_name        = "vergedocsairgap"
  enable_private_acr  = true
}
```

---

*© 2026 VergeDocs — https://vergedocs.com/airgap/ — `support@vergedocs.com`*
