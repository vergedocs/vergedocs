# VergeDocs Airgap — AWS EKS Air-Gapped VPC Outputs
# © 2026 VergeDocs

output "vpc_id" {
  description = "ID of the isolated air-gapped VPC."
  value       = aws_vpc.airgap.id
}

output "isolated_subnet_ids" {
  description = "IDs of the isolated private subnets with zero internet routes."
  value       = aws_subnet.isolated[*].id
}

output "kms_key_arn" {
  description = "ARN of the KMS CMK encrypting EKS secrets, EBS volumes, and logs."
  value       = aws_kms_key.airgap.arn
}

output "eks_cluster_name" {
  description = "Private EKS cluster name."
  value       = aws_eks_cluster.airgap.name
}

output "eks_cluster_endpoint" {
  description = "Private-only Kubernetes API server endpoint."
  value       = aws_eks_cluster.airgap.endpoint
}

output "eks_cluster_security_group_id" {
  description = "Security group ID attached to the EKS control plane."
  value       = aws_security_group.eks_cluster.id
}

output "vpc_endpoint_ids" {
  description = "Map of PrivateLink interface endpoint IDs when enable_vpc_endpoints = true."
  value       = { for svc, ep in aws_vpc_endpoint.interface : svc => ep.id }
}
