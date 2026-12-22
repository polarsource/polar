# =============================================================================
# Configuration: set in the root that calls the module.
# =============================================================================

variable "name" {
  description = "Environment name."
  type        = string

  validation {
    condition     = contains(["production", "sandbox", "test"], var.name)
    error_message = "Must be \"production\", \"sandbox\" or \"test\"."
  }
}

variable "render_environment_id" {
  description = "Render environment the services run in."
  type        = string
}

variable "frontend_host" {
  description = "Hostname of the dashboard."
  type        = string
}

variable "api_host" {
  description = "Hostname of the API."
  type        = string
}

variable "private_backoffice_hostname" {
  description = "Hostname of the backoffice."
  type        = string
}

variable "database_internal_host" {
  description = "Hostname that resolves to the PlanetScale private link."
  type        = string
}

variable "backend_config" {
  description = "Static backend settings, as in modules/backend_environment. The module adds the hostnames and the settings it reads from variables."
  type = object({
    environment                                 = optional(string)
    database_statement_cache_size               = optional(number)
    database_prepared_statement_cache_size      = optional(number)
    organization_access_token_cache_ttl_seconds = optional(number)
    checkout_link_host                          = optional(string)
    user_session_cookie_domain                  = string
    user_session_cookie_key                     = optional(string)
    authentication_session_cookie_domain        = string
    oauth2_session_state_cookie_domain          = string
    email_sender                                = string
    email_from_name                             = string
    email_from_domain                           = string
    checkout_base_url                           = string
    log_level                                   = string
    testing                                     = string
    auth_cookie_key                             = optional(string)
    invoices_additional_info                    = optional(string)
    invoices_vat_numbers                        = optional(string)
    tax_processors                              = optional(string)
    tax_record_processor                        = optional(string)
    tasks_outbox_enabled                        = optional(bool)
  })
}

variable "aws_s3_config" {
  description = "S3 settings of modules/backend_environment."
  type = object({
    region                        = string
    signature_version             = string
    files_presign_ttl             = string
    files_public_bucket_name      = string
    customer_invoices_bucket_name = string
    customer_receipts_bucket_name = string
    payout_invoices_bucket_name   = string
    logs_bucket_name              = string
  })
}

variable "api_service_config" {
  description = "Sizing and domains of the API service, as in modules/render_service."
  type = object({
    custom_domains     = list(object({ name = string }))
    web_concurrency    = optional(string)
    database_pool_size = optional(string)
    plan               = optional(string)
    gc_monitor_enabled = optional(string)
  })
}

variable "workers" {
  description = "Render workers, as in modules/render_service."
  type = map(object({
    start_command      = string
    custom_domains     = optional(list(object({ name = string })))
    dramatiq_prom_port = optional(string)
    plan               = optional(string)
    num_instances      = optional(number)
    database_pool_size = optional(string)
  }))
}

variable "resend_dkim_public_key" {
  description = "DKIM public key of the Resend sending domain."
  type        = string
}

variable "lambda_worker_queues" {
  description = "Lambda task workers keyed by queue name."
  type = map(object({
    processing_enabled        = optional(bool)
    task_time_limit_seconds   = optional(number)
    max_parallel_tasks        = optional(number)
    guaranteed_parallel_tasks = optional(number)
    max_retries               = optional(number)
    memory_mb                 = optional(number)
  }))
}

variable "lambda_worker_deploy_policy_documents" {
  description = "Extra IAM policy documents for the GitHub Actions deploy role."
  type        = list(string)
  default     = []
}

variable "github_actions_name_suffix" {
  description = "Suffix of the GitHub Actions deploy role and policy names."
  type        = string
  default     = ""
}

variable "secret_recovery_window_in_days" {
  description = "Recovery window of the Secrets Manager secrets."
  type        = number
  default     = null
}

variable "vpc_secondary_cidr_block" {
  description = "Secondary VPC CIDR block. When set, workloads run in its subnets."
  type        = string
  default     = null
}

variable "vpc_primary_private_subnets_enabled" {
  description = "Whether the primary-CIDR private subnets exist."
  type        = bool
  default     = true
  nullable    = false
}

variable "redis_node_type" {
  description = "ElastiCache node type."
  type        = string
  default     = "cache.t4g.micro"
  nullable    = false
}

variable "redis_node_count" {
  description = "Number of Redis nodes."
  type        = number
  default     = 1
  nullable    = false
}

variable "redis_private_link" {
  description = "Placement and name overrides of the Redis private link."
  type = object({
    secondary_subnets = optional(bool, false)
    nlb_name          = optional(string)
    target_group_name = optional(string)
  })
  default  = {}
  nullable = false
}

variable "redis_private_link_b_enabled" {
  description = "Whether a second Redis private link exists on the secondary subnets."
  type        = bool
  default     = false
  nullable    = false
}

variable "planetscale" {
  description = "PlanetScale branch settings, as in modules/planetscale_postgres."
  type = object({
    cluster_size       = string
    deletion_protected = optional(bool, true)
    storage = optional(object({
      storage_iops            = optional(number)
      storage_throughput_mibs = optional(number)
      minimum_storage_bytes   = optional(number)
      maximum_storage_bytes   = optional(number)
      storage_autoscaling     = optional(bool)
    }))
    parameters = optional(map(map(string)), {})
    dedicated_read_replicas = optional(map(object({
      cluster_size = string
      region       = optional(string)
      replicas     = optional(number, 1)
    })), {})
    bouncers = map(object({
      target            = optional(string, "primary")
      size              = optional(string, "PGB_5")
      replicas_per_cell = optional(number, 1)
      parameters        = optional(map(map(string)), {})
    }))
  })
}

variable "planetscale_client_security_group_ids" {
  description = "Extra security groups allowed to reach the PlanetScale private link."
  type        = list(string)
  default     = []
}

variable "tailscale_advertise_connector" {
  description = "Advertise the subnet router as a Tailscale App Connector."
  type        = bool
  default     = false
  nullable    = false
}

variable "tailscale_advertise_tags" {
  description = "Extra tags the subnet router advertises."
  type        = list(string)
  default     = []
}

variable "vercel" {
  description = "Vercel project settings, as in modules/vercel."
  type = object({
    name                                  = string
    preview_deployments_disabled          = bool
    s3_upload_origins                     = string
    checkout_embed_script_allowed_origins = string
    resource_config = optional(object({
      fluid                     = optional(bool, true)
      function_default_cpu_type = optional(string)
      function_default_regions  = optional(set(string), ["iad1"])
      function_default_timeout  = optional(number)
    }), {})
    domains = list(object({
      name                 = string
      redirect             = optional(string)
      redirect_status_code = optional(number)
      git_branch           = optional(string)
      dns = optional(object({
        zone_id = string
        type    = optional(string, "CNAME")
        content = string
        proxied = optional(bool, false)
        ttl     = optional(number, 1)
      }))
    }))
  })
}

variable "vercel_environment_variables" {
  description = "Environment-specific Vercel environment variables, as in modules/vercel."
  type = list(object({
    key       = string
    value     = string
    target    = optional(set(string), ["production", "preview", "development"])
    sensitive = optional(bool, false)
  }))
}

# =============================================================================
# Variables each root feeds from Parameter Store.
# =============================================================================

variable "apple_client_id" {
  description = "Apple Client ID"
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

variable "apple_team_id" {
  description = "Apple Team ID"
  type        = string
  sensitive   = true
}

variable "aws_access_key_id" {
  description = "AWS Access Key ID"
  type        = string
  sensitive   = true
  default     = null
}

variable "aws_secret_access_key" {
  description = "AWS Secret Access Key"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_app_review_email" {
  description = "App Review Email for testing"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_app_review_otp_code" {
  description = "App Review OTP Code for testing"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_chargebackstop_webhook_secret" {
  description = "ChargebackStop Webhook Secret"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_discord_bot_token" {
  description = "Discord Bot Token"
  type        = string
  sensitive   = true
}

variable "backend_discord_client_id" {
  description = "Discord Client ID"
  type        = string
  sensitive   = true
}

variable "backend_discord_client_secret" {
  description = "Discord Client Secret"
  type        = string
  sensitive   = true
}

variable "backend_discord_proxy_url" {
  description = "Discord Proxy URL"
  type        = string
  default     = ""
  sensitive   = true
}

variable "backend_logo_dev_publishable_key" {
  description = "Logo.dev Publishable Key"
  type        = string
  sensitive   = true
}

variable "backend_plain_chat_secret" {
  description = "Plain Chat Secret"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_plain_request_signing_secret" {
  description = "Plain Request Signing Secret"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_plain_token" {
  description = "Plain Token"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_posthog_project_api_key" {
  description = "PostHog Project API Key"
  type        = string
  sensitive   = true
  default     = null
}

variable "backend_resend_api_key" {
  description = "Resend API Key"
  type        = string
  sensitive   = true
}

variable "backend_resend_webhook_secret" {
  description = "Resend Webhook Secret"
  type        = string
  sensitive   = true
  default     = ""
}

variable "backend_sentry_dsn" {
  description = "Sentry DSN"
  type        = string
  sensitive   = true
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

variable "customer_portal_url_overrides" {
  description = "JSON object mapping organization IDs to custom customer portal URLs"
  type        = string
  default     = "{}"
}

variable "ec2_tailscale_oauth_client_secret" {
  description = "Tailscale OAuth client secret with Auth Keys write permission for tag:router and tag:production, and DNS write permission"
  type        = string
  sensitive   = true
}

variable "firecrawl_api_key" {
  description = "Firecrawl Cloud API key"
  type        = string
  default     = ""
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

variable "github_client_id" {
  description = "GitHub Client ID"
  type        = string
  sensitive   = true
}

variable "github_client_secret" {
  description = "GitHub Client Secret"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_identifier" {
  description = "GitHub Repository Benefits App Identifier"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_namespace" {
  description = "GitHub Repository Benefits App Namespace"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_app_private_key" {
  description = "GitHub Repository Benefits App Private Key"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_client_id" {
  description = "GitHub Repository Benefits Client ID"
  type        = string
  sensitive   = true
}

variable "github_repository_benefits_client_secret" {
  description = "GitHub Repository Benefits Client Secret"
  type        = string
  sensitive   = true
}

variable "google_client_id" {
  description = "Google Client ID"
  type        = string
  sensitive   = true
}

variable "google_client_secret" {
  description = "Google Client Secret"
  type        = string
  sensitive   = true
}

variable "google_service_account_json" {
  description = "Google service account JSON key for fetching the organization review AUP"
  type        = string
  sensitive   = true
}

variable "grafana_cloud_aws_external_id" {
  description = "External ID for the Grafana Cloud CloudWatch scrape IAM role trust policy"
  type        = string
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
  default     = null
}

variable "grafana_cloud_prometheus_url" {
  description = "Grafana Cloud Prometheus base URL"
  type        = string
}

variable "grafana_cloud_prometheus_username" {
  description = "Grafana Cloud Prometheus username (numeric stack ID)"
  type        = string
  sensitive   = true
}

variable "gram_api_key" {
  description = "Gram API key for the Vercel frontend"
  type        = string
  default     = ""
  sensitive   = true
}

variable "lambda_worker_tailscale_token" {
  description = "Tailscale auth token for production Lambda workers"
  type        = string
  default     = ""
  sensitive   = true
}

variable "linear_api_key" {
  description = "Linear API key"
  type        = string
  sensitive   = true
  default     = ""
}

variable "linear_payout_amount_mismatch_template_id" {
  description = "Linear payout amount mismatch issue template ID"
  type        = string
  default     = ""
}

variable "linear_team_id" {
  description = "Linear team ID"
  type        = string
  default     = ""
}

variable "logfire_token" {
  description = "Logfire Token"
  type        = string
  sensitive   = true
}

variable "merchant_migration_destination_stripe_account_id" {
  description = "Stripe account ID merchants copy or import saved cards into"
  type        = string
  default     = ""
}

variable "mintlify_assistant_api_key" {
  description = "Mintlify assistant API key for the Vercel frontend"
  type        = string
  default     = ""
  sensitive   = true
}

variable "next_public_apple_domain_association" {
  description = "Apple Pay domain association for the Vercel frontend"
  type        = string
  default     = ""
  sensitive   = true
}

variable "next_public_posthog_token" {
  description = "PostHog token for the Vercel frontend"
  type        = string
  default     = ""
  sensitive   = true
}

variable "next_public_stripe_payment_method_configuration" {
  description = "Stripe payment method configuration ID for the Vercel frontend"
  type        = string
  default     = ""
  sensitive   = true
}

variable "numeral_api_key" {
  description = "Numeral API Key"
  type        = string
  sensitive   = true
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

variable "plain_default_tier_external_id" {
  description = "Default Plain tier external ID used as a fallback for the polar-self support benefit"
  type        = string
  default     = ""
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

variable "planetscale_metrics_token" {
  description = "PlanetScale service token with read_metrics_endpoints, as <token id>:<token>."
  type        = string
  sensitive   = true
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

variable "planetscale_organization" {
  description = "PlanetScale organization slug."
  type        = string
  sensitive   = true
}

variable "polar_access_token" {
  description = "Polar API access token"
  type        = string
  default     = ""
  sensitive   = true
}

variable "polar_organization_id" {
  description = "Polar organization ID"
  type        = string
  default     = ""
}

variable "polar_scale_product_id" {
  description = "Polar Scale-tier product ID"
  type        = string
  default     = ""
}

variable "polar_webhook_secret" {
  description = "Polar webhook secret"
  type        = string
  default     = ""
  sensitive   = true
}

variable "private_backoffice_cloudflare_api_token" {
  description = "Cloudflare DNS token for private backoffice certificates."
  type        = string
  sensitive   = true
  default     = ""
}

variable "private_backoffice_enabled" {
  description = "Provision the private backoffice replica."
  type        = bool
  default     = false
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

variable "private_backoffice_tailscale_oauth_client_secret" {
  description = "Tailscale OAuth client secret for the private backoffice replica."
  type        = string
  sensitive   = true
  default     = ""
}

variable "protected_oauth2_client_ids" {
  description = "OAuth2 client IDs excluded from stale cleanup"
  type        = list(string)
  nullable    = false
}

variable "pydantic_ai_gateway_api_key" {
  description = "Pydantic AI Gateway API key for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "redis_private_link_host" {
  description = "DNS name of the Render private link to the production worker Redis"
  type        = string
}

variable "resend_active_users_segment_id" {
  description = "Resend ACTIVE_USERS segment ID; empty disables contact synchronization"
  type        = string
  default     = ""
}

variable "s3_files_download_salt" {
  description = "S3 Files Download Salt"
  type        = string
  sensitive   = true
}

variable "s3_files_download_secret" {
  description = "S3 Files Download Secret"
  type        = string
  sensitive   = true
}

variable "slo_report_slack_bot_token" {
  description = "Slack Bot Token for SLO reports"
  type        = string
  sensitive   = true
  default     = ""
}

variable "slo_report_slack_channel" {
  description = "Slack channel ID for SLO reports"
  type        = string
  sensitive   = false
  default     = null
}

variable "stripe_account_risk_webhook_secret" {
  description = "Stripe Account Risk Webhook Secret"
  type        = string
  sensitive   = true
  default     = ""
}

variable "stripe_business_profile_id" {
  description = "Stripe business profile ID agents mint shared payment tokens for"
  type        = string
  default     = ""
}

variable "stripe_connect_webhook_secret" {
  description = "Stripe Connect Webhook Secret"
  type        = string
  sensitive   = true
}

variable "stripe_publishable_key" {
  description = "Stripe publishable key for the Vercel frontend"
  type        = string
  sensitive   = true
}

variable "stripe_secret_key" {
  description = "Stripe Secret Key"
  type        = string
  sensitive   = true
}

variable "stripe_webhook_secret" {
  description = "Stripe Webhook Secret"
  type        = string
  sensitive   = true
}

variable "tailscale_version" {
  description = "Shared Tailscale release from the Global Settings variable set."
  type        = string
}

variable "tinybird_api_token" {
  description = "Tinybird API Token"
  type        = string
  sensitive   = true
}

variable "tinybird_clickhouse_token" {
  description = "Tinybird ClickHouse Token"
  type        = string
  sensitive   = true
}

variable "tinybird_clickhouse_username" {
  description = "Tinybird ClickHouse Username"
  type        = string
  sensitive   = true
}

variable "tinybird_read_token" {
  description = "Tinybird Read Token"
  type        = string
  sensitive   = true
}

variable "tinybird_workspace" {
  description = "Tinybird Workspace name"
  type        = string
}

variable "turnstile_secret" {
  description = "Cloudflare Turnstile secret"
  type        = string
  sensitive   = true
}

variable "worker_sqs_actors" {
  description = "JSON array of Dramatiq actor names routed to the SQS execution engine"
  type        = string
  default     = "[\"dummy\"]"
}

variable "vercel_pydantic_ai_gateway_api_key" {
  description = "Pydantic AI Gateway API key of the dashboard."
  type        = string
  sensitive   = true
}
