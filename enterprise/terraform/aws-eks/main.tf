# VergeDocs Airgap — Private Air-Gapped AWS EKS VPC Module
# © 2026 VergeDocs — https://vergedocs.com/airgap/
#
# Architecture:
#   - Isolated private subnets (map_public_ip_on_launch = false)
#   - Zero Internet Gateway (IGW) and zero NAT Gateway routes
#   - Customer-managed KMS key encrypting EKS secrets, EBS volumes, and logs
#   - Private-only EKS API endpoint (endpoint_public_access = false)
#   - Optional AWS PrivateLink VPC endpoints (ECR, STS, Logs, EC2, S3)

terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.40.0"
    }
  }
}

locals {
  common_tags = merge(
    {
      Application = "vergedocs-airgap"
      ManagedBy   = "terraform"
      Isolation   = "zero-egress"
    },
    var.tags
  )

  interface_endpoint_services = var.enable_vpc_endpoints ? toset([
    "ecr.api",
    "ecr.dkr",
    "sts",
    "logs",
    "ec2",
  ]) : toset([])
}

data "aws_caller_identity" "current" {}

# ---------------------------------------------------------------------------
# KMS Encryption (EKS Kubernetes Secrets + EBS + CloudWatch Logs)
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "kms_key_policy" {
  statement {
    sid       = "EnableRootAccountAdministration"
    effect    = "Allow"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  statement {
    sid    = "AllowCloudWatchLogsAndEKS"
    effect = "Allow"
    actions = [
      "kms:Encrypt*",
      "kms:Decrypt*",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:Describe*",
    ]
    resources = ["*"]

    principals {
      type = "Service"
      identifiers = [
        "logs.${var.aws_region}.amazonaws.com",
        "eks.amazonaws.com",
      ]
    }
  }
}

resource "aws_kms_key" "airgap" {
  description             = "${var.cluster_name} KMS key for EKS secrets, EBS volumes, and logs"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.kms_key_policy.json
  tags                    = local.common_tags
}

resource "aws_kms_alias" "airgap" {
  name          = "alias/${var.cluster_name}-airgap"
  target_key_id = aws_kms_key.airgap.key_id
}

resource "aws_ebs_encryption_by_default" "enabled" {
  enabled = true
}

resource "aws_ebs_default_kms_key" "airgap" {
  key_arn = aws_kms_key.airgap.arn
}

# ---------------------------------------------------------------------------
# Air-Gapped VPC & Isolated Subnets (Zero IGW / Zero NAT / Zero 0.0.0.0/0)
# ---------------------------------------------------------------------------

resource "aws_vpc" "airgap" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = merge(local.common_tags, {
    Name = "${var.cluster_name}-airgap-vpc"
  })
}

# Lock down the default VPC security group to deny all ingress and egress.
resource "aws_default_security_group" "airgap_default_deny" {
  vpc_id = aws_vpc.airgap.id
  tags   = merge(local.common_tags, { Name = "${var.cluster_name}-default-deny" })
}

resource "aws_subnet" "isolated" {
  count = length(var.isolated_subnet_cidrs)

  vpc_id                  = aws_vpc.airgap.id
  cidr_block              = var.isolated_subnet_cidrs[count.index]
  availability_zone       = var.availability_zones[count.index]
  map_public_ip_on_launch = false

  tags = merge(local.common_tags, {
    Name                              = "${var.cluster_name}-isolated-${count.index}"
    "kubernetes.io/role/internal-elb" = "1"
  })
}

resource "aws_route_table" "isolated" {
  vpc_id = aws_vpc.airgap.id

  # Intentionally contains ONLY the local VPC CIDR route (no IGW, no NAT, no 0.0.0.0/0).
  tags = merge(local.common_tags, {
    Name = "${var.cluster_name}-isolated-rt"
  })
}

resource "aws_route_table_association" "isolated" {
  count = length(aws_subnet.isolated)

  subnet_id      = aws_subnet.isolated[count.index].id
  route_table_id = aws_route_table.isolated.id
}

# ---------------------------------------------------------------------------
# Security Groups (Zero Internet Egress)
# ---------------------------------------------------------------------------

resource "aws_security_group" "eks_cluster" {
  name_prefix = "${var.cluster_name}-eks-cp-"
  description = "Private EKS control plane security group with VPC-only traffic"
  vpc_id      = aws_vpc.airgap.id

  ingress {
    description = "Kubernetes API access strictly from within VPC CIDR"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "VPC-internal control plane to node communication only"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = [var.vpc_cidr]
  }

  tags = merge(local.common_tags, { Name = "${var.cluster_name}-eks-cp-sg" })
}

resource "aws_security_group" "vpc_endpoints" {
  count = var.enable_vpc_endpoints ? 1 : 0

  name_prefix = "${var.cluster_name}-vpce-"
  description = "PrivateLink interface endpoint access from isolated VPC subnets"
  vpc_id      = aws_vpc.airgap.id

  ingress {
    description = "HTTPS from isolated VPC subnets"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    description = "VPC-internal return traffic only"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  tags = merge(local.common_tags, { Name = "${var.cluster_name}-vpce-sg" })
}

# ---------------------------------------------------------------------------
# Optional AWS PrivateLink VPC Endpoints (Private ECR Pulls Without Internet)
# ---------------------------------------------------------------------------

resource "aws_vpc_endpoint" "interface" {
  for_each = local.interface_endpoint_services

  vpc_id              = aws_vpc.airgap.id
  service_name        = "com.amazonaws.${var.aws_region}.${each.value}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.isolated[*].id
  security_group_ids  = [aws_security_group.vpc_endpoints[0].id]

  tags = merge(local.common_tags, {
    Name = "${var.cluster_name}-vpce-${replace(each.value, ".", "-")}"
  })
}

resource "aws_vpc_endpoint" "s3_gateway" {
  count = var.enable_vpc_endpoints ? 1 : 0

  vpc_id            = aws_vpc.airgap.id
  service_name      = "com.amazonaws.${var.aws_region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.isolated.id]

  tags = merge(local.common_tags, {
    Name = "${var.cluster_name}-vpce-s3"
  })
}

# ---------------------------------------------------------------------------
# IAM Roles for Private EKS Cluster & Worker Nodes
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "eks_cluster_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_cluster" {
  name               = "${var.cluster_name}-eks-cluster-role"
  assume_role_policy = data.aws_iam_policy_document.eks_cluster_assume.json
  tags               = local.common_tags
}

resource "aws_iam_role_policy_attachment" "eks_cluster_policy" {
  role       = aws_iam_role.eks_cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

data "aws_iam_policy_document" "eks_nodes_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_nodes" {
  name               = "${var.cluster_name}-eks-nodes-role"
  assume_role_policy = data.aws_iam_policy_document.eks_nodes_assume.json
  tags               = local.common_tags
}

resource "aws_iam_role_policy_attachment" "eks_worker_node" {
  role       = aws_iam_role.eks_nodes.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy"
}

resource "aws_iam_role_policy_attachment" "eks_cni" {
  role       = aws_iam_role.eks_nodes.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy"
}

resource "aws_iam_role_policy_attachment" "ecr_readonly" {
  role       = aws_iam_role.eks_nodes.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

# ---------------------------------------------------------------------------
# Private EKS Cluster + Encrypted Launch Template Node Group
# ---------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "eks" {
  name              = "/aws/eks/${var.cluster_name}/cluster"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.airgap.arn
  tags              = local.common_tags
}

resource "aws_eks_cluster" "airgap" {
  name     = var.cluster_name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.eks_cluster.arn

  enabled_cluster_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]

  vpc_config {
    subnet_ids              = aws_subnet.isolated[*].id
    security_group_ids      = [aws_security_group.eks_cluster.id]
    endpoint_private_access = true
    endpoint_public_access  = false
  }

  encryption_config {
    provider {
      key_arn = aws_kms_key.airgap.arn
    }
    resources = ["secrets"]
  }

  depends_on = [
    aws_iam_role_policy_attachment.eks_cluster_policy,
    aws_cloudwatch_log_group.eks,
  ]

  tags = local.common_tags
}

resource "aws_launch_template" "airgap_nodes" {
  name_prefix = "${var.cluster_name}-node-"

  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = var.node_disk_size_gb
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = aws_kms_key.airgap.arn
      delete_on_termination = true
    }
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  monitoring {
    enabled = true
  }

  tag_specifications {
    resource_type = "instance"
    tags          = merge(local.common_tags, { Name = "${var.cluster_name}-airgap-node" })
  }

  tags = local.common_tags
}

resource "aws_eks_node_group" "airgap" {
  cluster_name    = aws_eks_cluster.airgap.name
  node_group_name = "${var.cluster_name}-isolated-nodes"
  node_role_arn   = aws_iam_role.eks_nodes.arn
  subnet_ids      = aws_subnet.isolated[*].id
  instance_types  = var.node_instance_types

  scaling_config {
    desired_size = var.node_desired_size
    min_size     = var.node_min_size
    max_size     = var.node_max_size
  }

  launch_template {
    id      = aws_launch_template.airgap_nodes.id
    version = "$Latest"
  }

  update_config {
    max_unavailable = 1
  }

  depends_on = [
    aws_iam_role_policy_attachment.eks_worker_node,
    aws_iam_role_policy_attachment.eks_cni,
    aws_iam_role_policy_attachment.ecr_readonly,
  ]

  tags = local.common_tags
}
