# Bootstrap Production variables

data "tfe_project" "production" {
  name         = "Production"
  organization = "polar-sh"
}

resource "tfe_variable_set" "production" {
  name              = "Production Settings"
  description       = "Variables specific to the production environment"
  organization      = "polar-sh"
  parent_project_id = data.tfe_project.production.id
}

resource "tfe_project_variable_set" "global_production" {
  variable_set_id = tfe_variable_set.global.id
  project_id      = data.tfe_project.production.id
}

resource "tfe_variable" "google_client_id_production" {
  key             = "google_client_id_production"
  category        = "terraform"
  description     = "Google Client ID for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "google_client_secret_production" {
  key             = "google_client_secret_production"
  category        = "terraform"
  description     = "Google Client Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "google_service_account_json_production" {
  key             = "google_service_account_json"
  category        = "terraform"
  description     = "Google service account JSON key for fetching the organization review AUP for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "pydantic_ai_gateway_api_key_production" {
  key             = "pydantic_ai_gateway_api_key_production"
  category        = "terraform"
  description     = "Pydantic AI Gateway API Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

# Created by hand on the workspace in December 2025, so it lives there rather
# than in the Production Settings set like its siblings.
resource "tfe_variable" "backend_chargebackstop_webhook_secret_production" {
  key          = "backend_chargebackstop_webhook_secret_production"
  category     = "terraform"
  description  = "ChargebackStop Webhook Secret for production"
  sensitive    = true
  workspace_id = data.tfe_workspace_ids.aws.ids["polar"]

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_discord_bot_token_production" {
  key             = "backend_discord_bot_token_production"
  category        = "terraform"
  description     = "Discord Bot Token for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_discord_client_id_production" {
  key             = "backend_discord_client_id_production"
  category        = "terraform"
  description     = "Discord Client ID for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_discord_client_secret_production" {
  key             = "backend_discord_client_secret_production"
  category        = "terraform"
  description     = "Discord Client Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_discord_proxy_url_production" {
  key             = "backend_discord_proxy_url"
  category        = "terraform"
  description     = "Discord Proxy URL for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_posthog_project_api_key_production" {
  key             = "backend_posthog_project_api_key_production"
  category        = "terraform"
  description     = "PostHog Project API Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_resend_api_key_production" {
  key             = "backend_resend_api_key_production"
  category        = "terraform"
  description     = "Resend API Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "resend_active_users_segment_id_production" {
  key             = "resend_active_users_segment_id"
  category        = "terraform"
  description     = "Resend ACTIVE_USERS segment ID for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_resend_webhook_secret_production" {
  key             = "backend_resend_webhook_secret"
  category        = "terraform"
  description     = "Resend Webhook Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_logo_dev_publishable_key_production" {
  key             = "backend_logo_dev_publishable_key_production"
  category        = "terraform"
  description     = "Logo.dev Publishable Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_sentry_dsn_production" {
  key             = "backend_sentry_dsn_production"
  category        = "terraform"
  description     = "Sentry DSN for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_plain_request_signing_secret_production" {
  key             = "backend_plain_request_signing_secret_production"
  category        = "terraform"
  description     = "Plain Request Signing Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_plain_token_production" {
  key             = "backend_plain_token_production"
  category        = "terraform"
  description     = "Plain Token for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_plain_chat_secret_production" {
  key             = "backend_plain_chat_secret_production"
  category        = "terraform"
  description     = "Plain Chat Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "s3_files_download_salt_production" {
  key             = "s3_files_download_salt_production"
  category        = "terraform"
  description     = "S3 Files Download Salt for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "s3_files_download_secret_production" {
  key             = "s3_files_download_secret_production"
  category        = "terraform"
  description     = "S3 Files Download Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_client_id_production" {
  key             = "github_client_id_production"
  category        = "terraform"
  description     = "GitHub Client ID for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_client_secret_production" {
  key             = "github_client_secret_production"
  category        = "terraform"
  description     = "GitHub Client Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_repository_benefits_app_identifier_production" {
  key             = "github_repository_benefits_app_identifier_production"
  category        = "terraform"
  description     = "GitHub Repository Benefits App Identifier for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_repository_benefits_app_namespace_production" {
  key             = "github_repository_benefits_app_namespace_production"
  category        = "terraform"
  description     = "GitHub Repository Benefits App Namespace for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_repository_benefits_app_private_key_production" {
  key             = "github_repository_benefits_app_private_key_production"
  category        = "terraform"
  description     = "GitHub Repository Benefits App Private Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_repository_benefits_client_id_production" {
  key             = "github_repository_benefits_client_id_production"
  category        = "terraform"
  description     = "GitHub Repository Benefits Client ID for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "github_repository_benefits_client_secret_production" {
  key             = "github_repository_benefits_client_secret_production"
  category        = "terraform"
  description     = "GitHub Repository Benefits Client Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "stripe_connect_webhook_secret_production" {
  key             = "stripe_connect_webhook_secret_production"
  category        = "terraform"
  description     = "Stripe Connect Webhook Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "stripe_secret_key_production" {
  key             = "stripe_secret_key_production"
  category        = "terraform"
  description     = "Stripe Secret Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "stripe_publishable_key_production" {
  key             = "stripe_publishable_key_production"
  category        = "terraform"
  description     = "Stripe Publishable Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "stripe_webhook_secret_production" {
  key             = "stripe_webhook_secret_production"
  category        = "terraform"
  description     = "Stripe Webhook Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "stripe_account_risk_webhook_secret_production" {
  key             = "stripe_account_risk_webhook_secret_production"
  category        = "terraform"
  description     = "Stripe Account Risk Webhook Secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}



resource "tfe_variable" "backend_app_review_email" {
  key             = "backend_app_review_email"
  category        = "terraform"
  description     = "App review email for app store review login bypass"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backend_app_review_otp_code" {
  key             = "backend_app_review_otp_code"
  category        = "terraform"
  description     = "App review OTP code for app store review login bypass"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "numeral_api_key_production" {
  key             = "numeral_api_key_production"
  category        = "terraform"
  description     = "Numeral API Key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tinybird_api_token_production" {
  key             = "tinybird_api_token"
  category        = "terraform"
  description     = "Tinybird API Token for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tinybird_workspace_production" {
  key             = "tinybird_workspace"
  category        = "terraform"
  description     = "Tinybird Workspace for production"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tinybird_clickhouse_username_production" {
  key             = "tinybird_clickhouse_username"
  category        = "terraform"
  description     = "Tinybird ClickHouse Username for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tinybird_clickhouse_token_production" {
  key             = "tinybird_clickhouse_token"
  category        = "terraform"
  description     = "Tinybird ClickHouse Token for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tinybird_read_token_production" {
  key             = "tinybird_read_token"
  category        = "terraform"
  description     = "Tinybird Read Token for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "polar_access_token_production" {
  key             = "polar_access_token"
  category        = "terraform"
  description     = "Polar API access token"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "polar_webhook_secret_production" {
  key             = "polar_webhook_secret"
  category        = "terraform"
  description     = "Polar webhook secret"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "polar_organization_id_production" {
  key             = "polar_organization_id"
  category        = "terraform"
  description     = "Polar organization ID"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "polar_scale_product_id_production" {
  key             = "polar_scale_product_id"
  category        = "terraform"
  description     = "Polar Scale-tier product ID for production"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "customer_portal_url_overrides_production" {
  key             = "customer_portal_url_overrides"
  category        = "terraform"
  description     = "JSON object mapping organization IDs to custom customer portal URLs for production"
  sensitive       = false
  value           = "{}"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tailscale_authkey_production" {
  key             = "tailscale_authkey"
  category        = "terraform"
  description     = "Tailscale auth key for the subnet router"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "tailscale_advertise_routes_production" {
  key             = "tailscale_advertise_routes"
  category        = "terraform"
  description     = "IP routes that should go via Tailscale for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "lambda_worker_tailscale_token_production" {
  key             = "lambda_worker_tailscale_token"
  category        = "terraform"
  description     = "Tailscale auth token for production Lambda workers"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "plain_default_tier_external_id_production" {
  key             = "plain_default_tier_external_id"
  category        = "terraform"
  description     = "Default Plain tier external ID used as a fallback for the polar-self support benefit for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "firecrawl_api_key_production" {
  key             = "firecrawl_api_key"
  category        = "terraform"
  description     = "Firecrawl Cloud API key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

# Vercel frontend
resource "tfe_variable" "vercel_stripe_publishable_key_production" {
  key             = "stripe_publishable_key"
  category        = "terraform"
  description     = "Stripe publishable key for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_pydantic_ai_gateway_api_key_production" {
  key             = "pydantic_ai_gateway_api_key"
  category        = "terraform"
  description     = "Pydantic AI Gateway API key for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_gram_api_key_production" {
  key             = "gram_api_key"
  category        = "terraform"
  description     = "Gram API key for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_mintlify_assistant_api_key_production" {
  key             = "mintlify_assistant_api_key"
  category        = "terraform"
  description     = "Mintlify assistant API key for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_attio_api_key_production" {
  key             = "attio_api_key"
  category        = "terraform"
  description     = "Attio API key for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_attio_startup_list_id_production" {
  key             = "attio_startup_list_id"
  category        = "terraform"
  description     = "Attio startup list ID for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_attio_design_partner_list_id_production" {
  key             = "attio_design_partner_list_id"
  category        = "terraform"
  description     = "Attio design partner list ID for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "protected_oauth2_client_ids_production" {
  key             = "protected_oauth2_client_ids"
  category        = "terraform"
  description     = "OAuth2 client IDs excluded from stale cleanup in production"
  hcl             = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_mcp_oauth2_client_secret_production" {
  key             = "mcp_oauth2_client_secret"
  category        = "terraform"
  description     = "MCP OAuth2 client secret for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_sentry_auth_token_production" {
  key             = "sentry_auth_token"
  category        = "terraform"
  description     = "Sentry auth token for the Vercel production frontend build"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_next_public_sentry_dsn_production" {
  key             = "next_public_sentry_dsn"
  category        = "terraform"
  description     = "Sentry DSN for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_next_public_posthog_token_production" {
  key             = "next_public_posthog_token"
  category        = "terraform"
  description     = "PostHog token for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_next_public_apple_domain_association_production" {
  key             = "next_public_apple_domain_association"
  category        = "terraform"
  description     = "Apple Pay domain association for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "vercel_next_public_stripe_payment_method_configuration_production" {
  key             = "next_public_stripe_payment_method_configuration"
  category        = "terraform"
  description     = "Stripe payment method configuration ID for the Vercel production frontend"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "worker_sqs_actors_production" {
  key             = "worker_sqs_actors"
  category        = "terraform"
  description     = "JSON array of Dramatiq actor names routed to the SQS execution engine for production"
  sensitive       = false
  value           = "[\"dummy\"]"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "turnstile_secret_production" {
  key             = "turnstile_secret"
  category        = "terraform"
  description     = "Cloudflare Turnstile secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "grafana_cloud_aws_external_id_production" {
  key             = "grafana_cloud_aws_external_id"
  value           = "2341705"
  category        = "terraform"
  description     = "External ID for the Grafana Cloud CloudWatch scrape IAM role trust policy"
  variable_set_id = tfe_variable_set.production.id
}

resource "tfe_variable" "grafana_cloud_prometheus_query_key_production" {
  key             = "grafana_cloud_prometheus_query_key"
  category        = "terraform"
  description     = "Grafana Cloud Prometheus Query API Key (read-only)"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "slo_report_slack_bot_token_production" {
  key             = "slo_report_slack_bot_token"
  category        = "terraform"
  description     = "Slack Bot Token for SLO weekly reports"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "slo_report_slack_channel_production" {
  key             = "slo_report_slack_channel"
  category        = "terraform"
  description     = "Slack channel ID for SLO weekly reports"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "merchant_migration_destination_stripe_account_id_production" {
  key             = "merchant_migration_destination_stripe_account_id"
  category        = "terraform"
  description     = "Stripe account ID merchants copy or import saved cards into for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "stripe_business_profile_id_production" {
  key             = "stripe_business_profile_id"
  category        = "terraform"
  description     = "Stripe business profile ID agents mint shared payment tokens for in production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "private_backoffice_enabled_production" {
  key             = "private_backoffice_enabled"
  category        = "terraform"
  description     = "Enable the private backoffice replica for production"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "private_backoffice_tailscale_oauth_client_secret_production" {
  key             = "private_backoffice_tailscale_oauth_client_secret"
  category        = "terraform"
  description     = "Tailscale OAuth client secret for the private backoffice replica in production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "private_backoffice_cloudflare_api_token_production" {
  key             = "private_backoffice_cloudflare_api_token"
  category        = "terraform"
  description     = "Cloudflare DNS token for private backoffice certificates in production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "private_backoffice_tailscale_ip_production" {
  key             = "private_backoffice_tailscale_ip"
  category        = "terraform"
  description     = "Stable Tailscale Service IPv4 address for the private backoffice replica in production"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "ec2_tailscale_oauth_client_id_production" {
  key             = "ec2_tailscale_oauth_client_id"
  category        = "terraform"
  description     = "ID of the Tailscale OAuth client used by the EC2 router in production"
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "ec2_tailscale_oauth_client_secret_production" {
  key             = "ec2_tailscale_oauth_client_secret"
  category        = "terraform"
  description     = "Tailscale OAuth client secret with Auth Keys write permission for tag:router and tag:production, and DNS write permission"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "linear_api_key_production" {
  key             = "linear_api_key"
  category        = "terraform"
  description     = "Linear API key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "linear_team_id_production" {
  key             = "linear_team_id"
  category        = "terraform"
  description     = "Linear team ID for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "linear_payout_amount_mismatch_template_id_production" {
  key             = "linear_payout_amount_mismatch_template_id"
  category        = "terraform"
  description     = "Linear payout amount mismatch issue template ID for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

# Render assigns the host once the private link is wired, so the value is
# entered on the workspace and Terraform only registers the variable.
resource "tfe_variable" "redis_private_link_host_production" {
  key          = "redis_private_link_host"
  category     = "terraform"
  description  = "DNS name of the Render private link to the production worker Redis"
  sensitive    = false
  workspace_id = data.tfe_workspace_ids.aws.ids["polar"]

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "planetscale_app_password_production" {
  key             = "planetscale_app_password"
  category        = "terraform"
  description     = "PlanetScale application role password for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id
}

resource "tfe_variable" "planetscale_migrator_password_production" {
  key             = "planetscale_migrator_password"
  category        = "terraform"
  description     = "PlanetScale migrator role password for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id
}

resource "tfe_variable" "planetscale_audit_log_token_production" {
  key             = "planetscale_audit_log_token"
  category        = "terraform"
  description     = "PlanetScale service token with read_audit_logs"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "render_audit_log_api_key_production" {
  key             = "render_audit_log_api_key"
  category        = "terraform"
  description     = "Render API key with read access to the workspace audit log"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backoffice_google_client_id_production" {
  key             = "backoffice_google_client_id"
  category        = "terraform"
  description     = "Backoffice Google OAuth client ID for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backoffice_google_client_secret_production" {
  key             = "backoffice_google_client_secret"
  category        = "terraform"
  description     = "Backoffice Google OAuth client secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "backoffice_google_hosted_domain_production" {
  key             = "backoffice_google_hosted_domain"
  category        = "terraform"
  description     = "Backoffice Google Workspace hosted domain for production"
  sensitive       = false
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "payment_retry_alert_api_key_production" {
  key             = "payment_retry_alert_api_key"
  category        = "terraform"
  description     = "PaymentRetryAlert API key for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "payment_retry_alert_webhook_secret_production" {
  key             = "payment_retry_alert_webhook_secret"
  category        = "terraform"
  description     = "PaymentRetryAlert webhook signing secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id

  lifecycle {
    ignore_changes = [value]
  }
}

resource "tfe_variable" "chargeback_stop_real_time_secret_production" {
  key             = "chargeback_stop_real_time_secret"
  category        = "terraform"
  description     = "ChargebackStop real-time endpoint signing secret for production"
  sensitive       = true
  variable_set_id = tfe_variable_set.production.id
}
