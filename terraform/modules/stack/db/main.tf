data "aws_iam_policy" "permission_boundary" {
  name = "PolarPermissionBoundary"
}

module "planetscale" {
  source = "../../planetscale_postgres"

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

module "planetscale_private_link" {
  source = "../../planetscale_private_link"

  name                      = "polar-${var.name}-planetscale"
  vpc_id                    = var.vpc_id
  subnet_ids                = var.private_subnet_ids
  service_name              = module.planetscale.private_connection_service_name
  client_security_group_ids = [var.tailscale_security_group_id]

  tags = {
    Environment = var.name
    Service     = "planetscale"
  }
}

resource "cloudflare_dns_record" "planetscale_private_link" {
  count = length(var.private_subnet_ids)

  zone_id = "22bcd1b07ec25452aab472486bc8df94"
  name    = var.database_internal_host
  type    = "A"
  content = module.planetscale_private_link.ip_addresses[count.index]
  proxied = false
  ttl     = 300
}

module "planetscale_metrics" {
  source = "../../planetscale_metrics"

  environment              = var.name
  organization             = var.planetscale_organization
  database                 = "polar-${var.name}"
  token                    = var.planetscale_metrics_token
  cluster_arn              = var.ecs_cluster_arn
  vpc_id                   = var.vpc_id
  subnet_ids               = var.private_subnet_ids
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn

  prometheus = {
    url      = var.grafana_cloud_prometheus_url
    username = var.grafana_cloud_prometheus_username
    password = var.grafana_cloud_prometheus_password
  }
}

module "redis" {
  source = "../../aws_redis"

  name       = "polar-${var.name}-worker"
  vpc_id     = var.vpc_id
  subnet_ids = var.private_subnet_ids
  node_type  = var.redis_node_type
  node_count = var.redis_node_count
  tags = {
    Environment = var.name
    Service     = "task-worker"
  }
}

resource "aws_vpc_security_group_ingress_rule" "redis_lambda" {
  security_group_id            = module.redis.security_group_id
  referenced_security_group_id = var.lambda_security_group_id
  from_port                    = module.redis.port
  to_port                      = module.redis.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "redis_tailscale" {
  security_group_id            = module.redis.security_group_id
  referenced_security_group_id = var.tailscale_security_group_id
  from_port                    = module.redis.port
  to_port                      = module.redis.port
  ip_protocol                  = "tcp"
}

module "redis_private_link" {
  source = "../../redis_private_link"

  name                     = "polar-${var.name}-worker-redis"
  vpc_id                   = var.vpc_id
  subnet_ids               = var.redis_private_link.secondary_subnets ? var.secondary_private_subnet_ids : var.primary_private_subnet_ids
  nlb_name                 = var.redis_private_link.nlb_name
  target_group_name        = var.redis_private_link.target_group_name
  redis_host               = module.redis.host
  redis_port               = module.redis.port
  redis_arn                = module.redis.arn
  allowed_principals       = ["arn:aws:iam::557508356783:root"]
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn
}

resource "aws_vpc_security_group_ingress_rule" "redis_nlb" {
  security_group_id            = module.redis.security_group_id
  referenced_security_group_id = module.redis_private_link.nlb_security_group_id
  from_port                    = module.redis.port
  to_port                      = module.redis.port
  ip_protocol                  = "tcp"
}

module "redis_private_link_b" {
  count  = var.redis_private_link_b_enabled ? 1 : 0
  source = "../../redis_private_link"

  name                     = "polar-${var.name}-worker-redis-b"
  vpc_id                   = var.vpc_id
  subnet_ids               = var.secondary_private_subnet_ids
  redis_host               = module.redis.host
  redis_port               = module.redis.port
  redis_arn                = module.redis.arn
  allowed_principals       = ["arn:aws:iam::557508356783:root"]
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn
}

resource "aws_vpc_security_group_ingress_rule" "redis_nlb_b" {
  count = var.redis_private_link_b_enabled ? 1 : 0

  security_group_id            = module.redis.security_group_id
  referenced_security_group_id = module.redis_private_link_b[0].nlb_security_group_id
  from_port                    = module.redis.port
  to_port                      = module.redis.port
  ip_protocol                  = "tcp"
}
