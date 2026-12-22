
# =============================================================================
# Registry Credential
# =============================================================================

resource "render_registry_credential" "ghcr" {
  name       = "Registry Credentials for GHCR"
  registry   = "GITHUB"
  username   = var.ghcr_username
  auth_token = var.ghcr_auth_token
}

# =============================================================================
# Locals
# =============================================================================

locals {
  # Redis connection info
  redis_host = var.redis_private_link_host
  redis_port = "6379"

  # Forwarded allow IPs: Cloudflare ranges + Render proxy
  render_proxy_cidr   = "10.0.0.0/8"
  forwarded_allow_ips = "${module.cloudflare_ips.all_ranges},${local.render_proxy_cidr}"

  api_allowed_hosts = jsonencode([var.frontend_host, var.private_backoffice_hostname])
  api_cors_origins  = "[\"https://${var.frontend_host}\", \"https://github.com\", \"https://docs.polar.sh\"]"
}

# =============================================================================
# Cloudflare IP Ranges
# =============================================================================

module "cloudflare_ips" {
  source = "../cloudflare_ips"
}

# =============================================================================
# Backend services
# =============================================================================

module "render" {
  source = "../render_service"

  environment = var.name
  private_backoffice = var.private_backoffice_enabled ? {
    hostname             = var.private_backoffice_hostname
    oauth_client_secret  = var.private_backoffice_tailscale_oauth_client_secret
    cloudflare_api_token = var.private_backoffice_cloudflare_api_token
  } : null
  render_environment_id  = var.render_environment_id
  registry_credential_id = render_registry_credential.ghcr.id

  postgres_config = local.planetscale_postgres_config

  redis_config = {
    host = local.redis_host
    port = local.redis_port
  }

  resend_domain = {
    zone_id         = "22bcd1b07ec25452aab472486bc8df94"
    dkim_public_key = var.resend_dkim_public_key
    spf_policy      = "\"v=spf1 include:amazonses.com ~all\""
  }

  api_service_config = merge(var.api_service_config, {
    allowed_hosts          = local.api_allowed_hosts
    cors_origins           = local.api_cors_origins
    forwarded_allow_ips    = local.forwarded_allow_ips
    postgres_database      = module.planetscale.database_name
    postgres_read_database = module.planetscale.database_name
    pre_deploy_command     = "env POLAR_POSTGRES_USER=${module.planetscale.app_role_username} POLAR_POSTGRES_PORT=5432 uv run task pre_deploy"
    redis_db               = "1"
  })

  workers = var.workers

  environment_groups = module.backend_environment.environment_groups
  email_from_domain  = local.backend_config.email_from_domain

  depends_on = [render_registry_credential.ghcr]
}

# =============================================================================
# Cloudflare DNS
# =============================================================================
resource "cloudflare_dns_record" "api" {
  zone_id = "22bcd1b07ec25452aab472486bc8df94"
  name    = var.api_host
  type    = "CNAME"
  content = replace(module.render.api_service_url, "https://", "")
  proxied = true
  ttl     = 1
}

resource "cloudflare_dns_record" "worker" {
  for_each = module.render.worker_urls

  zone_id = "22bcd1b07ec25452aab472486bc8df94"
  name    = "${each.key}.polar.sh"
  type    = "CNAME"
  content = replace(each.value, "https://", "")
  proxied = true
  ttl     = 1
}

resource "cloudflare_dns_record" "private_backoffice" {
  count = var.private_backoffice_enabled && var.private_backoffice_tailscale_ip != "" ? 1 : 0

  zone_id = "22bcd1b07ec25452aab472486bc8df94"
  name    = var.private_backoffice_hostname
  type    = "A"
  content = var.private_backoffice_tailscale_ip
  proxied = false
  ttl     = 300
}
