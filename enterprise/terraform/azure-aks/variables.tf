# VergeDocs Airgap — Azure AKS Air-Gapped Variables
# © 2026 VergeDocs

variable "resource_group_name" {
  description = "Azure Resource Group name for the private AKS deployment."
  type        = string
  default     = "rg-vergedocs-airgap"
}

variable "location" {
  description = "Azure region for the air-gapped VNet and AKS cluster."
  type        = string
  default     = "eastus2"
}

variable "cluster_name" {
  description = "Private AKS cluster name."
  type        = string
  default     = "vergedocsairgap"
}

variable "kubernetes_version" {
  description = "Kubernetes version for AKS."
  type        = string
  default     = "1.30"
}

variable "vnet_cidr" {
  description = "Address space for the air-gapped Virtual Network."
  type        = string
  default     = "10.43.0.0/16"
}

variable "aks_subnet_cidr" {
  description = "Subnet CIDR for AKS worker nodes."
  type        = string
  default     = "10.43.1.0/24"
}

variable "private_endpoint_subnet_cidr" {
  description = "Subnet CIDR for private endpoints (e.g., private ACR)."
  type        = string
  default     = "10.43.2.0/24"
}

variable "service_cidr" {
  description = "Kubernetes cluster internal service CIDR."
  type        = string
  default     = "10.44.0.0/16"
}

variable "dns_service_ip" {
  description = "CoreDNS service IP inside service_cidr."
  type        = string
  default     = "10.44.0.10"
}

variable "node_vm_size" {
  description = "Azure VM size for AKS nodes."
  type        = string
  default     = "Standard_D4s_v5"
}

variable "node_count" {
  description = "Initial node count for the default pool."
  type        = number
  default     = 2
}

variable "node_min_count" {
  description = "Minimum node count for autoscaling."
  type        = number
  default     = 2
}

variable "node_max_count" {
  description = "Maximum node count for autoscaling."
  type        = number
  default     = 6
}

variable "node_os_disk_size_gb" {
  description = "Managed OS disk size in GiB."
  type        = number
  default     = 64
}

variable "enable_private_acr" {
  description = "Provision a private Azure Container Registry (public_network_access_enabled = false) with Private Link."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional Azure resource tags."
  type        = map(string)
  default     = {}
}
