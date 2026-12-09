# VergeDocs Airgap — Azure AKS Air-Gapped Outputs
# © 2026 VergeDocs

output "resource_group_name" {
  description = "Azure Resource Group hosting the air-gapped AKS cluster."
  value       = azurerm_resource_group.airgap.name
}

output "vnet_id" {
  description = "ID of the air-gapped Virtual Network."
  value       = azurerm_virtual_network.airgap.id
}

output "aks_subnet_id" {
  description = "ID of the isolated AKS node subnet."
  value       = azurerm_subnet.aks_nodes.id
}

output "aks_cluster_name" {
  description = "Name of the private AKS cluster."
  value       = azurerm_kubernetes_cluster.airgap.name
}

output "aks_private_fqdn" {
  description = "Private FQDN of the AKS API server."
  value       = azurerm_kubernetes_cluster.airgap.private_fqdn
}

output "nsg_id" {
  description = "Network Security Group ID enforcing DenyInternetOutbound."
  value       = azurerm_network_security_group.airgap.id
}

output "private_acr_login_server" {
  description = "Private ACR login server URL when enable_private_acr = true."
  value       = var.enable_private_acr ? azurerm_container_registry.airgap[0].login_server : null
}
