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
    error_message = "Set planetscale_app_password before switching sandbox to PlanetScale."
  }
}

variable "planetscale_migrator_password" {
  description = "Password for the PlanetScale migrator role returned by module.planetscale.migrator_role_username."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.planetscale_migrator_password) > 0
    error_message = "Set planetscale_migrator_password before running sandbox migrations as the migrator role."
  }
}

variable "planetscale_metrics_token" {
  description = "PlanetScale service token with read_metrics_endpoints, as <token id>:<token>."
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

variable "google_client_id_sandbox" {
  description = "Google Client ID for sandbox"
  type        = string
  sensitive   = true
}

variable "google_client_secret_sandbox" {
  description = "Google Client Secret for sandbox"
  type        = string
  sensitive   = true
}

variable "google_service_account_json" {
  description = "Google service account JSON key for fetching the organization review AUP"
  type        = string
  sensitive   = true
}

variable "pydantic_ai_gateway_api_key_sandbox" {
  description = "Pydantic AI Gateway API Key for sandbox"
  type        = string
  sensitive   = true
}

# Backend - Sandbox
variable "backend_discord_bot_token_sandbox" {
  description = "Discord Bot Token for sandbox"
  type        = string
  sensitive   = true
}

variable "backend_discord_client_id_sandbox" {
  description = "Discord Client ID for sandbox"
  type        = string
  sensitive   = true
}

variable "backend_discord_client_secret_sandbox" {
  description = "Discord Client Secret for sandbox"
  type        = string
  sensitive   = true
}

variable "backend_discord_proxy_url" {
  description = "Discord Proxy URL"
  type        = string
  sensitive   = true
}

variable "backend_resend_api_key_sandbox" {
  description = "Resend API Key for sandbox"
  type        = string
  sensitive   = true
}

variable "resend_active_users_segment_id" {
  description = "Resend ACTIVE_USERS segment ID; empty disables contact synchronization"
  type        = string
  default     = ""
}

variable "backend_resend_webhook_secret" {
  description = "Resend Webhook Secret for sandbox"
  type        = string
  sensitive   = true
  default     = ""
}

variable "backend_logo_dev_publishable_key_sandbox" {
  description = "Logo.dev Publishable Key for sandbox"
  type        = string
  sensitive   = true
}

variable "backend_sentry_dsn_sandbox" {
  description = "Sentry DSN for sandbox"
  type        = string
  sensitive   = true
}

variable "lambda_worker_tailscale_token" {
  description = "Tailscale auth token for sandbox Lambda workers"
  type        = string
  sensitive   = true
}

variable "ec2_tailscale_oauth_client_secret" {
  description = "Tailscale OAuth client secret with Auth Keys write permission for tag:router and tag:sandbox"
  type        = string
  sensitive   = true
}

# AWS S3 - Sandbox
variable "s3_files_download_salt_sandbox" {
  description = "S3 Files Download Salt for sandbox"
  type        = string
  sensitive   = true
}

variable "s3_files_download_secret_sandbox" {
  description = "S3 Files Download Secret for sandbox"
  type        = string
  sensitive   = true
}

# GitHub - Sandbox
variable "github_client_id_sandbox" {
  description = "GitHub Client ID for sandbox"
  type        = string
  sensitive   = true
}

variable "github_client_secret_sandbox" {
  description = "GitHub Client Secret for sandbox"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_identifier_sandbox" {
  description = "GitHub Repository Benefits App Identifier for sandbox"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_namespace_sandbox" {
  description = "GitHub Repository Benefits App Namespace for sandbox"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_private_key_sandbox" {
  description = "GitHub Repository Benefits App Private Key for sandbox"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_client_id_sandbox" {
  description = "GitHub Repository Benefits Client ID for sandbox"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_client_secret_sandbox" {
  description = "GitHub Repository Benefits Client Secret for sandbox"
  type        = string
  sensitive   = true
}

# Stripe - Sandbox
variable "stripe_connect_webhook_secret_sandbox" {
  description = "Stripe Connect Webhook Secret for sandbox"
  type        = string
  sensitive   = true
}

variable "stripe_secret_key_sandbox" {
  description = "Stripe Secret Key for sandbox"
  type        = string
  sensitive   = true
}

variable "stripe_publishable_key_sandbox" {
  description = "Stripe Publishable Key for sandbox"
  type        = string
  sensitive   = true
}

variable "stripe_webhook_secret_sandbox" {
  description = "Stripe Webhook Secret for sandbox"
  type        = string
  sensitive   = true
}

variable "stripe_account_risk_webhook_secret_sandbox" {
  description = "Stripe Account Risk Webhook Secret for sandbox"
  type        = string
  sensitive   = true
  default     = ""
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



# Logfire
variable "logfire_token" {
  description = "Logfire Token"
  type        = string
  sensitive   = true
}

variable "numeral_api_key_sandbox" {
  description = "Numeral API Key for sandbox"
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

variable "customer_portal_url_overrides" {
  description = "JSON object mapping organization IDs to custom customer portal URLs"
  type        = string
  default     = "{}"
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

variable "stripe_publishable_key_preview" {
  description = "Stripe publishable key for Vercel preview deployments"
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
  description = "DNS name of the Render private link to the sandbox worker Redis"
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

variable "slo_report_slack_bot_token" {
  description = "Slack Bot Token, shared with production"
  type        = string
  sensitive   = true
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
