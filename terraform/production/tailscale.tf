variable "tailscale_version" {
  description = "Shared Tailscale release from the Global Settings variable set."
  type        = string
}

resource "aws_secretsmanager_secret" "ec2_tailscale" {
  name = "polar-production-ec2-tailscale"

  tags = {
    Environment = "production"
    Service     = "tailscale-router"
  }
}

resource "aws_secretsmanager_secret_version" "ec2_tailscale" {
  secret_id     = aws_secretsmanager_secret.ec2_tailscale.id
  secret_string = var.ec2_tailscale_oauth_client_secret
}

module "ec2_tailscale" {
  source = "../modules/ec2_tailscale"

  name                        = "polar-production-aws-router"
  subnet_id                   = module.vpc.public_subnet_ids[0]
  associate_public_ip_address = true
  advertise_routes            = module.vpc.private_subnet_cidr_blocks
  advertise_connector         = true
  advertise_tags              = ["tag:router", "tag:production", "tag:mcp-gateway-connector"]
  tailscale_oauth_secret_arn  = aws_secretsmanager_secret_version.ec2_tailscale.arn
  tailscale_version           = var.tailscale_version
  permissions_boundary_arn    = data.aws_iam_policy.permission_boundary.arn

  tags = {
    Environment = "production"
    Service     = "tailscale-router"
  }
}
