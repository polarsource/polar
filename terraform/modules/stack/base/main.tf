data "aws_iam_policy" "permission_boundary" {
  name = "PolarPermissionBoundary"
}

# =============================================================================
# Shared Lambda networking
# =============================================================================

module "egress_ip" {
  source = "../../static_egress_ip"

  name = "polar-${var.name}-egress"
}

module "vpc" {
  source = "../../vpc"

  name                 = "polar-${var.name}"
  availability_zones   = ["us-east-2a", "us-east-2b", "us-east-2c"]
  eip_allocation_id    = module.egress_ip.allocation_id
  secondary_cidr_block = var.vpc_secondary_cidr_block

  primary_private_subnets_enabled = var.vpc_primary_private_subnets_enabled
}

resource "aws_security_group" "lambda" {
  name        = "polar-${var.name}-lambda"
  description = "Shared egress security group for ${var.name} Lambdas."
  vpc_id      = module.vpc.vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

locals {
  # The subnets workloads run in.
  private_subnet_ids = var.vpc_secondary_cidr_block != null ? module.vpc.secondary_private_subnet_ids : module.vpc.private_subnet_ids
}

module "ecs_cluster" {
  source = "../../ecs_cluster"

  environment = var.name
}

resource "aws_secretsmanager_secret" "ec2_tailscale" {
  name                    = "polar-${var.name}-ec2-tailscale"
  recovery_window_in_days = var.secret_recovery_window_in_days

  tags = {
    Environment = var.name
    Service     = "tailscale-router"
  }
}

resource "aws_secretsmanager_secret_version" "ec2_tailscale" {
  secret_id     = aws_secretsmanager_secret.ec2_tailscale.id
  secret_string = var.ec2_tailscale_oauth_client_secret
}

module "ec2_tailscale" {
  source = "../../ec2_tailscale"

  name                        = "polar-${var.name}-aws-router"
  subnet_id                   = module.vpc.public_subnet_ids[0]
  associate_public_ip_address = true
  advertise_routes            = var.vpc_secondary_cidr_block != null ? module.vpc.secondary_private_subnet_cidr_blocks : module.vpc.private_subnet_cidr_blocks
  advertise_connector         = var.tailscale_advertise_connector
  advertise_tags              = concat(["tag:router", "tag:${var.name}"], var.tailscale_advertise_tags)
  tailscale_oauth_secret_arn  = aws_secretsmanager_secret_version.ec2_tailscale.arn
  tailscale_version           = var.tailscale_version
  permissions_boundary_arn    = data.aws_iam_policy.permission_boundary.arn

  tags = {
    Environment = var.name
    Service     = "tailscale-router"
  }
}

# =============================================================================
# Registry Credential
# =============================================================================

resource "render_registry_credential" "ghcr" {
  name       = "Registry Credentials for GHCR"
  registry   = "GITHUB"
  username   = var.ghcr_username
  auth_token = var.ghcr_auth_token
}
