locals {
  # The variables of each root of an environment, by how they are stored.
  # secret and plain: every environment sets them. optional_secret and
  # optional_plain: an environment sets them when it lists them in
  # var.optional_vars.
  vars = {
    base = {
      secret = [
        "ec2_tailscale_oauth_client_secret",
        "ghcr_auth_token",
        "ghcr_username",
      ]
      plain = [
        "tailscale_version",
      ]
      optional_secret = [
        "tailscale_authkey",
      ]
      optional_plain = [
        "tailscale_advertise_routes",
      ]
      provider_credentials = [
        "render_api_key",
      ]
    }
    db = {
      secret = [
        "grafana_cloud_prometheus_password",
        "grafana_cloud_prometheus_username",
        "planetscale_metrics_token",
        "planetscale_organization",
      ]
      plain = [
        "grafana_cloud_prometheus_url",
      ]
      optional_secret = []
      optional_plain  = []
      provider_credentials = [
        "cloudflare_api_token",
        "planetscale_service_token",
        "planetscale_service_token_id",
      ]
    }
    services = {
      secret = [
        "apple_client_id",
        "apple_key_id",
        "apple_key_value",
        "apple_team_id",
        "backend_discord_bot_token",
        "backend_discord_client_id",
        "backend_discord_client_secret",
        "backend_logo_dev_publishable_key",
        "backend_resend_api_key",
        "backend_sentry_dsn",
        "backoffice_google_client_secret",
        "github_client_id",
        "github_client_secret",
        "github_repository_benefits_app_identifier",
        "github_repository_benefits_app_namespace",
        "github_repository_benefits_app_private_key",
        "github_repository_benefits_client_id",
        "github_repository_benefits_client_secret",
        "google_client_id",
        "google_client_secret",
        "google_service_account_json",
        "logfire_token",
        "numeral_api_key",
        "planetscale_app_password",
        "planetscale_migrator_password",
        "pydantic_ai_gateway_api_key",
        "s3_files_download_salt",
        "s3_files_download_secret",
        "stripe_connect_webhook_secret",
        "stripe_publishable_key",
        "stripe_secret_key",
        "stripe_webhook_secret",
        "tinybird_api_token",
        "tinybird_clickhouse_token",
        "tinybird_clickhouse_username",
        "tinybird_read_token",
        "turnstile_secret",
        "vercel_pydantic_ai_gateway_api_key",
      ]
      plain = [
        "backoffice_google_client_id",
        "backoffice_google_hosted_domain",
        "grafana_cloud_aws_external_id",
        "protected_oauth2_client_ids",
        "redis_private_link_host",
        "tinybird_workspace",
      ]
      optional_secret = [
        "attio_api_key",
        "attio_design_partner_list_id",
        "attio_startup_list_id",
        "aws_access_key_id",
        "aws_secret_access_key",
        "backend_app_review_email",
        "backend_app_review_otp_code",
        "backend_chargebackstop_webhook_secret",
        "backend_discord_proxy_url",
        "backend_plain_chat_secret",
        "backend_plain_request_signing_secret",
        "backend_plain_token",
        "backend_posthog_project_api_key",
        "backend_resend_webhook_secret",
        "firecrawl_api_key",
        "grafana_cloud_prometheus_query_key",
        "gram_api_key",
        "lambda_worker_tailscale_token",
        "linear_api_key",
        "mcp_oauth2_client_secret",
        "mintlify_assistant_api_key",
        "next_public_apple_domain_association",
        "next_public_posthog_token",
        "next_public_stripe_payment_method_configuration",
        "payment_retry_alert_api_key",
        "payment_retry_alert_webhook_secret",
        "planetscale_audit_log_token",
        "polar_access_token",
        "polar_webhook_secret",
        "private_backoffice_cloudflare_api_token",
        "private_backoffice_tailscale_oauth_client_secret",
        "render_audit_log_api_key",
        "slo_report_slack_bot_token",
        "stripe_account_risk_webhook_secret",
        "stripe_publishable_key_preview",
        "vercel_stripe_publishable_key",
      ]
      optional_plain = [
        "customer_portal_url_overrides",
        "linear_payout_amount_mismatch_template_id",
        "linear_team_id",
        "merchant_migration_destination_stripe_account_id",
        "plain_default_tier_external_id",
        "polar_organization_id",
        "polar_scale_product_id",
        "private_backoffice_enabled",
        "private_backoffice_tailscale_ip",
        "render_environment_id",
        "resend_active_users_segment_id",
        "slo_report_slack_channel",
        "stripe_business_profile_id",
        "worker_sqs_actors",
      ]
      provider_credentials = [
        "cloudflare_api_token",
        "render_api_key",
        "vercel_api_token",
      ]
    }
  }

  root = local.vars[var.root]
}

module "this" {
  source = "../vars"

  path   = "/terraform/${var.environment}/${var.root}"
  secret = setunion(local.root.secret, setintersection(local.root.optional_secret, var.optional_vars))
  plain  = setunion(local.root.plain, setintersection(local.root.optional_plain, var.optional_vars))

  provider_credentials = local.root.provider_credentials
}
