# VergeDocs Airgap — Private Air-Gapped Azure AKS Module
# © 2026 VergeDocs — https://vergedocs.com/airgap/
#
# Architecture:
#   - Private Virtual Network & subnet with default_outbound_access_enabled = false
#   - Network Security Group explicitly denying all Internet-bound egress
#   - Private AKS cluster (private_cluster_enabled = true, outbound_type = "none")
#   - Optional private Azure Container Registry (ACR) with Private Endpoint

terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = ">= 3.100.0"
    }
  }
}

locals {
  common_tags = merge(
    {
      application = "vergedocs-airgap"
      managed_by  = "terraform"
      isolation   = "zero-egress"
    },
    var.tags
  )
}

resource "azurerm_resource_group" "airgap" {
  name     = var.resource_group_name
  location = var.location
  tags     = local.common_tags
}

# ---------------------------------------------------------------------------
# Virtual Network & Isolated Subnet (No Default Outbound Internet Access)
# ---------------------------------------------------------------------------

resource "azurerm_virtual_network" "airgap" {
  name                = "${var.cluster_name}-vnet"
  location            = azurerm_resource_group.airgap.location
  resource_group_name = azurerm_resource_group.airgap.name
  address_space       = [var.vnet_cidr]
  tags                = local.common_tags
}

resource "azurerm_subnet" "aks_nodes" {
  name                            = "${var.cluster_name}-aks-subnet"
  resource_group_name             = azurerm_resource_group.airgap.name
  virtual_network_name            = azurerm_virtual_network.airgap.name
  address_prefixes                = [var.aks_subnet_cidr]
  default_outbound_access_enabled = false
}

resource "azurerm_subnet" "private_endpoints" {
  name                              = "${var.cluster_name}-pe-subnet"
  resource_group_name               = azurerm_resource_group.airgap.name
  virtual_network_name              = azurerm_virtual_network.airgap.name
  address_prefixes                  = [var.private_endpoint_subnet_cidr]
  default_outbound_access_enabled   = false
  private_endpoint_network_policies = "Disabled"
}

# ---------------------------------------------------------------------------
# Locked Network Security Group (Explicit Deny Internet Egress)
# ---------------------------------------------------------------------------

resource "azurerm_network_security_group" "airgap" {
  name                = "${var.cluster_name}-nsg"
  location            = azurerm_resource_group.airgap.location
  resource_group_name = azurerm_resource_group.airgap.name
  tags                = local.common_tags

  security_rule {
    name                       = "AllowVnetInbound"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "VirtualNetwork"
  }

  security_rule {
    name                       = "DenyAllOtherInbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "AllowVnetOutbound"
    priority                   = 100
    direction                  = "Outbound"
    access                     = "Allow"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "VirtualNetwork"
  }

  security_rule {
    name                       = "DenyInternetOutbound"
    priority                   = 4096
    direction                  = "Outbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "Internet"
  }
}

resource "azurerm_subnet_network_security_group_association" "aks_nodes" {
  subnet_id                 = azurerm_subnet.aks_nodes.id
  network_security_group_id = azurerm_network_security_group.airgap.id
}

# ---------------------------------------------------------------------------
# Private AKS Cluster (outbound_type = "none", private_cluster_enabled = true)
# ---------------------------------------------------------------------------

resource "azurerm_kubernetes_cluster" "airgap" {
  name                      = var.cluster_name
  location                  = azurerm_resource_group.airgap.location
  resource_group_name       = azurerm_resource_group.airgap.name
  dns_prefix                = var.cluster_name
  kubernetes_version        = var.kubernetes_version
  private_cluster_enabled   = true
  local_account_disabled    = true
  role_based_access_control_enabled = true

  default_node_pool {
    name                = "airgap"
    node_count          = var.node_count
    vm_size             = var.node_vm_size
    vnet_subnet_id      = azurerm_subnet.aks_nodes.id
    os_disk_size_gb     = var.node_os_disk_size_gb
    os_disk_type        = "Managed"
    enable_auto_scaling = true
    min_count           = var.node_min_count
    max_count           = var.node_max_count
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin    = "azure"
    network_policy    = "calico"
    outbound_type     = "none"
    service_cidr      = var.service_cidr
    dns_service_ip    = var.dns_service_ip
  }

  tags = local.common_tags
}

# ---------------------------------------------------------------------------
# Optional Private Azure Container Registry (ACR) + Private Link
# ---------------------------------------------------------------------------

resource "azurerm_container_registry" "airgap" {
  count = var.enable_private_acr ? 1 : 0

  name                          = replace("${var.cluster_name}acr", "-", "")
  resource_group_name           = azurerm_resource_group.airgap.name
  location                      = azurerm_resource_group.airgap.location
  sku                           = "Premium"
  admin_enabled                 = false
  public_network_access_enabled = false
  tags                          = local.common_tags
}

resource "azurerm_private_dns_zone" "acr" {
  count = var.enable_private_acr ? 1 : 0

  name                = "privatelink.azurecr.io"
  resource_group_name = azurerm_resource_group.airgap.name
  tags                = local.common_tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "acr" {
  count = var.enable_private_acr ? 1 : 0

  name                  = "${var.cluster_name}-acr-dns-link"
  resource_group_name   = azurerm_resource_group.airgap.name
  private_dns_zone_name = azurerm_private_dns_zone.acr[0].name
  virtual_network_id    = azurerm_virtual_network.airgap.id
}

resource "azurerm_private_endpoint" "acr" {
  count = var.enable_private_acr ? 1 : 0

  name                = "${var.cluster_name}-acr-pe"
  location            = azurerm_resource_group.airgap.location
  resource_group_name = azurerm_resource_group.airgap.name
  subnet_id           = azurerm_subnet.private_endpoints.id

  private_service_connection {
    name                           = "${var.cluster_name}-acr-psc"
    private_connection_resource_id = azurerm_container_registry.airgap[0].id
    subresource_names              = ["registry"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "acr-dns-zone-group"
    private_dns_zone_ids = [azurerm_private_dns_zone.acr[0].id]
  }

  tags = local.common_tags
}

resource "azurerm_role_assignment" "aks_acr_pull" {
  count = var.enable_private_acr ? 1 : 0

  scope                = azurerm_container_registry.airgap[0].id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_kubernetes_cluster.airgap.kubelet_identity[0].object_id
}
