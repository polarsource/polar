module "planetscale" {
  source = "../planetscale_postgres"

  organization      = var.planetscale_organization
  database          = "polar-${var.name}"
  app_database_name = "polar_${var.name}"
  app_role_name     = "polar_${var.name}"
  region            = "aws-us-east-2"
  cluster_size      = var.planetscale.cluster_size

  deletion_protected      = var.planetscale.deletion_protected
  storage                 = var.planetscale.storage
  parameters              = var.planetscale.parameters
  dedicated_read_replicas = var.planetscale.dedicated_read_replicas
  bouncers                = var.planetscale.bouncers
}

locals {
  planetscale_postgres_config = {
    host               = module.planetscale.host
    port               = "6432"
    user               = module.planetscale.bouncer_usernames["app"]
    password           = var.planetscale_app_password
    read_host          = module.planetscale.host
    read_port          = "6432"
    read_user          = module.planetscale.bouncer_usernames["read"]
    read_password      = var.planetscale_app_password
    migration_user     = module.planetscale.migrator_role_username
    migration_password = var.planetscale_migrator_password
    sslmode            = "verify-full"
    sslrootcert        = "/etc/ssl/certs/ca-certificates.crt"
  }
}

module "planetscale_private_link" {
  source = "../planetscale_private_link"

  name                      = "polar-${var.name}-planetscale"
  vpc_id                    = module.vpc.vpc_id
  subnet_ids                = local.private_subnet_ids
  service_name              = module.planetscale.private_connection_service_name
  client_security_group_ids = concat([module.ec2_tailscale.security_group_id], var.planetscale_client_security_group_ids)

  tags = {
    Environment = var.name
    Service     = "planetscale"
  }
}

resource "cloudflare_dns_record" "planetscale_private_link" {
  count = length(local.private_subnet_ids)

  zone_id = "22bcd1b07ec25452aab472486bc8df94"
  name    = var.database_internal_host
  type    = "A"
  content = module.planetscale_private_link.ip_addresses[count.index]
  proxied = false
  ttl     = 300
}

module "planetscale_metrics" {
  source = "../planetscale_metrics"

  environment              = var.name
  organization             = var.planetscale_organization
  database                 = "polar-${var.name}"
  token                    = var.planetscale_metrics_token
  cluster_arn              = module.ecs_cluster.cluster_arn
  vpc_id                   = module.vpc.vpc_id
  subnet_ids               = local.private_subnet_ids
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn

  prometheus = {
    url      = var.grafana_cloud_prometheus_url
    username = var.grafana_cloud_prometheus_username
    password = var.grafana_cloud_prometheus_password
  }
}
