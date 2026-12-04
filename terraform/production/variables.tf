# =============================================================================
# Variables
# =============================================================================

variable "planetscale_organization" {
  description = "PlanetScale organization slug."
  type        = string
  sensitive   = true
}

variable "planetscale_app_password" {
  description = "Password for the PlanetScale app role returned by module.planetscale.app_role_username."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.planetscale_app_password) > 0
    error_message = "Set planetscale_app_password before switching production to PlanetScale."
  }
}

variable "planetscale_migrator_password" {
  description = "Password for the PlanetScale migrator role returned by module.planetscale.migrator_role_username."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.planetscale_migrator_password) > 0
    error_message = "Set planetscale_migrator_password before running production migrations as the migrator role."
  }
}

variable "planetscale_metrics_token" {
  description = "PlanetScale service token with read_metrics_endpoints, as <token id>:<token>."
  type        = string
  sensitive   = true
}

variable "planetscale_audit_log_token" {
  description = "PlanetScale service token with read_audit_logs."
  type        = string
  sensitive   = true
}

variable "render_audit_log_api_key" {
  description = "Render API key with read access to the workspace audit log."
  type        = string
  sensitive   = true
}

variable "ghcr_auth_token" {
  description = "GitHub Container Registry auth token (Personal Access Token with read:packages scope)"
  type        = string
  sensitive   = true
}

variable "ghcr_username" {
  description = "GitHub username for GHCR authentication"
  type        = string
  sensitive   = true
}

# Google
variable "google_client_id_production" {
  description = "Google Client ID for production"
  type        = string
  sensitive   = true
}

variable "google_client_secret_production" {
  description = "Google Client Secret for production"
  type        = string
  sensitive   = true
}

variable "google_service_account_json" {
  description = "Google service account JSON key for fetching the organization review AUP"
  type        = string
  sensitive   = true
}

# Pydantic AI Gateway
variable "pydantic_ai_gateway_api_key_production" {
  description = "Pydantic AI Gateway API Key for production"
  type        = string
  sensitive   = true
}

# Backend - Production
variable "backend_discord_bot_token_production" {
  description = "Discord Bot Token for production"
  type        = string
  sensitive   = true
}

variable "backend_discord_client_id_production" {
  description = "Discord Client ID for production"
  type        = string
  sensitive   = true
}

variable "backend_discord_client_secret_production" {
  description = "Discord Client Secret for production"
  type        = string
  sensitive   = true
}

variable "backend_discord_proxy_url" {
  description = "Discord Proxy URL"
  type        = string
  sensitive   = true
}

variable "backend_posthog_project_api_key_production" {
  description = "PostHog Project API Key for production"
  type        = string
  sensitive   = true
}

variable "backend_resend_api_key_production" {
  description = "Resend API Key for production"
  type        = string
  sensitive   = true
}

variable "resend_active_users_segment_id" {
  description = "Resend ACTIVE_USERS segment ID; empty disables contact synchronization"
  type        = string
  default     = ""
}

variable "backend_resend_webhook_secret" {
  description = "Resend Webhook Secret for production"
  type        = string
  sensitive   = true
  default     = ""
}

variable "backend_logo_dev_publishable_key_production" {
  description = "Logo.dev Publishable Key for production"
  type        = string
  sensitive   = true
}

variable "backend_sentry_dsn_production" {
  description = "Sentry DSN for production"
  type        = string
  sensitive   = true
}

variable "backend_plain_request_signing_secret_production" {
  description = "Plain Request Signing Secret for production"
  type        = string
  sensitive   = true
}

variable "backend_plain_token_production" {
  description = "Plain Token for production"
  type        = string
  sensitive   = true
}

variable "backend_plain_chat_secret_production" {
  description = "Plain Chat Secret for production"
  type        = string
  sensitive   = true
}

# AWS S3 - Production
variable "s3_files_download_salt_production" {
  description = "S3 Files Download Salt for production"
  type        = string
  sensitive   = true
}

variable "s3_files_download_secret_production" {
  description = "S3 Files Download Secret for production"
  type        = string
  sensitive   = true
}

# GitHub - Production
variable "github_client_id_production" {
  description = "GitHub Client ID for production"
  type        = string
  sensitive   = true
}

variable "github_client_secret_production" {
  description = "GitHub Client Secret for production"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_identifier_production" {
  description = "GitHub Repository Benefits App Identifier for production"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_namespace_production" {
  description = "GitHub Repository Benefits App Namespace for production"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_private_key_production" {
  description = "GitHub Repository Benefits App Private Key for production"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_client_id_production" {
  description = "GitHub Repository Benefits Client ID for production"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_client_secret_production" {
  description = "GitHub Repository Benefits Client Secret for production"
  type        = string
  sensitive   = true
}

# Stripe - Production
variable "stripe_connect_webhook_secret_production" {
  description = "Stripe Connect Webhook Secret for production"
  type        = string
  sensitive   = true
}

variable "stripe_secret_key_production" {
  description = "Stripe Secret Key for production"
  type        = string
  sensitive   = true
}

variable "stripe_publishable_key_production" {
  description = "Stripe Publishable Key for production"
  type        = string
  sensitive   = true
}

variable "stripe_webhook_secret_production" {
  description = "Stripe Webhook Secret for production"
  type        = string
  sensitive   = true
}

variable "stripe_account_risk_webhook_secret_production" {
  description = "Stripe Account Risk Webhook Secret for production"
  type        = string
  sensitive   = true
  default     = ""
}

# Logfire
variable "logfire_token" {
  description = "Logfire Token"
  type        = string
  sensitive   = true
}

# Apple (shared across environments)
variable "apple_client_id" {
  description = "Apple Client ID"
  type        = string
  sensitive   = true
}

variable "apple_team_id" {
  description = "Apple Team ID"
  type        = string
  sensitive   = true
}

variable "apple_key_id" {
  description = "Apple Key ID"
  type        = string
  sensitive   = true
}

variable "apple_key_value" {
  description = "Apple Key Value"
  type        = string
  sensitive   = true
}

# App Review
variable "backend_app_review_email" {
  description = "App Review Email for testing"
  type        = string
  sensitive   = true
}

variable "backend_app_review_otp_code" {
  description = "App Review OTP Code for testing"
  type        = string
  sensitive   = true
}

# Grafana Cloud Prometheus (shared across environments)
variable "grafana_cloud_prometheus_url" {
  description = "Grafana Cloud Prometheus base URL"
  type        = string
  sensitive   = true
}

variable "grafana_cloud_prometheus_username" {
  description = "Grafana Cloud Prometheus username (numeric stack ID)"
  type        = string
  sensitive   = true
}

variable "grafana_cloud_prometheus_password" {
  description = "Grafana Cloud Prometheus write API key"
  type        = string
  sensitive   = true
}

variable "grafana_cloud_prometheus_query_key" {
  description = "Grafana Cloud Prometheus query API key (read-only)"
  type        = string
  sensitive   = true
}

# SLO Report
variable "slo_report_slack_bot_token" {
  description = "Slack Bot Token for SLO reports"
  type        = string
  sensitive   = true
}

variable "slo_report_slack_channel" {
  description = "Slack channel ID for SLO reports"
  type        = string
  sensitive   = false
}

# ChargebackStop Webhook Secret
variable "backend_chargebackstop_webhook_secret_production" {
  description = "ChargebackStop Webhook Secret for production"
  type        = string
  sensitive   = true
}

variable "numeral_api_key_production" {
  description = "Numeral API Key for production"
  type        = string
  sensitive   = true
}

# Tinybird
variable "tinybird_api_token" {
  description = "Tinybird API Token"
  type        = string
  sensitive   = true
}

variable "tinybird_clickhouse_username" {
  description = "Tinybird ClickHouse Username"
  type        = string
  sensitive   = true
}

variable "tinybird_clickhouse_token" {
  description = "Tinybird ClickHouse Token"
  type        = string
  sensitive   = true
}

variable "tinybird_workspace" {
  description = "Tinybird Workspace name"
  type        = string
}

variable "tinybird_read_token" {
  description = "Tinybird Read Token"
  type        = string
  sensitive   = true
}

# Polar
variable "polar_access_token" {
  description = "Polar API access token"
  type        = string
  sensitive   = true
}

variable "polar_webhook_secret" {
  description = "Polar webhook secret"
  type        = string
  sensitive   = true
}

variable "polar_organization_id" {
  description = "Polar organization ID"
  type        = string
}

variable "polar_scale_product_id" {
  description = "Polar Scale-tier product ID"
  type        = string
}

variable "customer_portal_url_overrides" {
  description = "JSON object mapping organization IDs to custom customer portal URLs"
  type        = string
  default     = "{}"
}

# Tailscale
variable "tailscale_authkey" {
  description = "Tailscale auth key for the subnet router"
  type        = string
  sensitive   = true
}

variable "tailscale_advertise_routes" {
  description = "IP routes that should go via Tailscale"
  type        = string
}

variable "lambda_worker_tailscale_token" {
  description = "Tailscale auth token for production Lambda workers"
  type        = string
  sensitive   = true
}

variable "ec2_tailscale_oauth_client_secret" {
  description = "Tailscale OAuth client secret with Auth Keys write permission for tag:router and tag:production, and DNS write permission"
  type        = string
  sensitive   = true
}

variable "plain_default_tier_external_id" {
  description = "Default Plain tier external ID used as a fallback for the polar-self support benefit"
  type        = string
}

variable "firecrawl_api_key" {
  description = "Firecrawl Cloud API key"
  type        = string
  sensitive   = true
}

# Vercel frontend secrets
variable "stripe_publishable_key" {
  description = "Stripe publishable key for the Vercel frontend"
  type        = string
  sensitive   = true
}


variable "pydantic_ai_gateway_api_key" {
  description = "Pydantic AI Gateway API key for the Vercel frontend"
  type        = string
  sensitive   = true
}



variable "gram_api_key" {
  description = "Gram API key for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "mintlify_assistant_api_key" {
  description = "Mintlify assistant API key for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "attio_api_key" {
  description = "Attio API key for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "attio_startup_list_id" {
  description = "Attio startup list ID for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "attio_design_partner_list_id" {
  description = "Attio design partner list ID for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "protected_oauth2_client_ids" {
  description = "OAuth2 client IDs excluded from stale cleanup"
  type        = list(string)
  nullable    = false
}

variable "mcp_oauth2_client_secret" {
  description = "MCP OAuth2 client secret for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "sentry_auth_token" {
  description = "Sentry auth token for the Vercel frontend build"
  type        = string
  sensitive   = true
}

variable "next_public_sentry_dsn" {
  description = "Sentry DSN for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "next_public_posthog_token" {
  description = "PostHog token for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "next_public_apple_domain_association" {
  description = "Apple Pay domain association for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "next_public_stripe_payment_method_configuration" {
  description = "Stripe payment method configuration ID for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "worker_sqs_actors" {
  description = "JSON array of Dramatiq actor names routed to the SQS execution engine"
  type        = string
  default     = "[\"dummy\"]"
}

variable "turnstile_secret" {
  description = "Cloudflare Turnstile secret"
  type        = string
  sensitive   = true
}

variable "redis_private_link_host" {
  description = "DNS name of the Render private link to the production worker Redis"
  type        = string
}

variable "grafana_cloud_aws_external_id" {
  description = "External ID for the Grafana Cloud CloudWatch scrape IAM role trust policy"
  type        = string
}

variable "merchant_migration_destination_stripe_account_id" {
  description = "Stripe account ID merchants copy or import saved cards into"
  type        = string
  default     = ""
}

variable "stripe_business_profile_id" {
  description = "Stripe business profile ID agents mint shared payment tokens for"
  type        = string
  default     = ""
}

variable "private_backoffice_enabled" {
  description = "Provision the private backoffice replica."
  type        = bool
  default     = false
}

variable "private_backoffice_tailscale_oauth_client_secret" {
  description = "Tailscale OAuth client secret for the private backoffice replica."
  type        = string
  sensitive   = true
  default     = ""
}

variable "private_backoffice_cloudflare_api_token" {
  description = "Cloudflare DNS token for private backoffice certificates."
  type        = string
  sensitive   = true
  default     = ""
}

variable "private_backoffice_tailscale_ip" {
  description = "Stable TailVIP IPv4 address of the pre-created Tailscale Service."
  type        = string
  default     = ""

  validation {
    condition = var.private_backoffice_tailscale_ip == "" ? true : (
      can(cidrnetmask("${var.private_backoffice_tailscale_ip}/32")) &&
      try(cidrhost("${var.private_backoffice_tailscale_ip}/10", 0) == "100.64.0.0", false)
    )
    error_message = "private_backoffice_tailscale_ip must be an IPv4 address in Tailscale's 100.64.0.0/10 range."
  }
}

variable "linear_api_key" {
  description = "Linear API key"
  type        = string
  sensitive   = true
  default     = ""
}

variable "linear_team_id" {
  description = "Linear team ID"
  type        = string
  default     = ""
}

variable "linear_payout_amount_mismatch_template_id" {
  description = "Linear payout amount mismatch issue template ID"
  type        = string
  default     = ""
}

variable "backoffice_google_client_id" {
  description = "Backoffice Google OAuth client ID"
  type        = string
}

variable "backoffice_google_client_secret" {
  description = "Backoffice Google OAuth client secret"
  type        = string
  sensitive   = true
}

variable "backoffice_google_hosted_domain" {
  description = "Backoffice Google Workspace hosted domain"
  type        = string
}

variable "payment_retry_alert_api_key" {
  description = "PaymentRetryAlert API key"
  type        = string
  sensitive   = true
  default     = ""
}

variable "payment_retry_alert_webhook_secret" {
  description = "PaymentRetryAlert webhook signing secret"
  type        = string
  sensitive   = true
  default     = ""
}

variable "chargeback_stop_real_time_secret" {
  description = "ChargebackStop real-time endpoint signing secret"
  type        = string
  sensitive   = true
  default     = ""
}
