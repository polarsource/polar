# =============================================================================
# Shared Lambda networking
# =============================================================================

module "egress_ip" {
  source = "../static_egress_ip"

  name = "polar-${var.name}-egress"
}

module "vpc" {
  source = "../vpc"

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
  private_subnet_ids        = var.vpc_secondary_cidr_block != null ? module.vpc.secondary_private_subnet_ids : module.vpc.private_subnet_ids
  lambda_subnet_ids         = local.private_subnet_ids
  lambda_security_group_ids = [aws_security_group.lambda.id]
}
