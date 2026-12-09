# VergeDocs Airgap — AWS EKS Air-Gapped VPC Variables
# © 2026 VergeDocs

variable "aws_region" {
  description = "AWS region for the isolated air-gapped VPC and EKS cluster."
  type        = string
  default     = "us-east-1"
}

variable "cluster_name" {
  description = "Name of the private EKS cluster."
  type        = string
  default     = "vergedocs-airgap-eks"
}

variable "kubernetes_version" {
  description = "Kubernetes control plane version for EKS."
  type        = string
  default     = "1.30"
}

variable "vpc_cidr" {
  description = "CIDR block for the isolated VPC."
  type        = string
  default     = "10.42.0.0/16"
}

variable "availability_zones" {
  description = "Availability zones matching isolated_subnet_cidrs."
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "isolated_subnet_cidrs" {
  description = "Private isolated subnet CIDRs (zero NAT, zero IGW routes)."
  type        = list(string)
  default     = ["10.42.1.0/24", "10.42.2.0/24"]
}

variable "enable_vpc_endpoints" {
  description = "Provision AWS PrivateLink VPC endpoints (ECR, STS, Logs, EC2, S3) for internet-free image pulls."
  type        = bool
  default     = true
}

variable "node_instance_types" {
  description = "EC2 instance types for the EKS managed node group."
  type        = list(string)
  default     = ["m6i.large"]
}

variable "node_desired_size" {
  description = "Desired number of worker nodes."
  type        = number
  default     = 2
}

variable "node_min_size" {
  description = "Minimum number of worker nodes."
  type        = number
  default     = 2
}

variable "node_max_size" {
  description = "Maximum number of worker nodes."
  type        = number
  default     = 6
}

variable "node_disk_size_gb" {
  description = "KMS-encrypted gp3 EBS root disk size per worker node (GiB)."
  type        = number
  default     = 50
}

variable "log_retention_days" {
  description = "CloudWatch control plane log retention in days."
  type        = number
  default     = 90
}

variable "tags" {
  description = "Additional resource tags applied to all AWS resources."
  type        = map(string)
  default     = {}
}
