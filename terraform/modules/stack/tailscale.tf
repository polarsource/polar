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
  source = "../ec2_tailscale"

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
