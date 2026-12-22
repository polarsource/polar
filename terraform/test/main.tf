locals {
  test_enabled = true
}

data "aws_caller_identity" "current" {}

data "aws_iam_policy" "permission_boundary" {
  name = "PolarPermissionBoundary"
}

module "tfstate" {
  source = "../modules/tfstate"

  bucket = "polar-tfstate-test"
}

module "stack_vars" {
  source = "../modules/stack_vars"

  environment = "test"

  optional_vars = [
    "aws_access_key_id",
    "aws_secret_access_key",
    "customer_portal_url_overrides",
    "mintlify_assistant_api_key",
    "private_backoffice_cloudflare_api_token",
    "private_backoffice_enabled",
    "private_backoffice_tailscale_ip",
    "private_backoffice_tailscale_oauth_client_secret",
    "render_environment_id",
    "stripe_publishable_key_preview",
    "worker_sqs_actors",
  ]
}

module "stack" {
  count  = local.test_enabled ? 1 : 0
  source = "../modules/stack"

  name                                  = "test"
  render_environment_id                 = module.stack_vars.values.render_environment_id
  frontend_host                         = "test.polar.sh"
  api_host                              = "test-api.polar.sh"
  private_backoffice_hostname           = "backoffice.test.polar.sh"
  database_internal_host                = "db.internal.test.polar.sh"
  resend_dkim_public_key                = "p=MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCsvUiyJlml2c1COR9sPotdXJ9PS+IFyBaJurKwkPQzJwECB3reBiTr7L1TeDuz0FuFfs3fRrdXZwZumF1lmwbAp6Kx+5uua4Px3nRheoHJPtX2KXoY80TIRQhDTXHB/C1K/03m1HgvtlxWq37uUcJHSACSuUw+m+MBQEONqO12qQIDAQAB"
  github_actions_name_suffix            = "-test"
  lambda_worker_deploy_policy_documents = [data.aws_iam_policy_document.ecs_deploy.json]
  secret_recovery_window_in_days        = 0
  vpc_secondary_cidr_block              = "10.22.0.0/16"
  vpc_primary_private_subnets_enabled   = false
  planetscale_client_security_group_ids = [aws_security_group.events_api[0].id]

  redis_private_link = {
    secondary_subnets = true
    nlb_name          = "polar-test-worker-redis-b"
    target_group_name = "polar-test-worker-redis-b"
  }

  backend_config = {
    database_statement_cache_size               = 0
    database_prepared_statement_cache_size      = 0
    organization_access_token_cache_ttl_seconds = 60
    environment                                 = "test"
    user_session_cookie_domain                  = "polar.sh"
    user_session_cookie_key                     = "polar_test_session"
    authentication_session_cookie_domain        = "polar.sh"
    oauth2_session_state_cookie_domain          = "polar.sh"
    email_sender                                = "resend"
    email_from_name                             = "[TEST] Polar"
    email_from_domain                           = "notifications.test.polar.sh"
    checkout_base_url                           = "https://test-api.polar.sh/v1/checkout-links/{client_secret}/redirect"
    log_level                                   = "INFO"
    testing                                     = "0"
    tax_processors                              = "[\"numeral\",\"stripe\"]"
    tax_record_processor                        = "numeral"
    tasks_outbox_enabled                        = true
  }

  aws_s3_config = {
    region                        = "us-east-2"
    signature_version             = "v4"
    files_presign_ttl             = "600"
    files_public_bucket_name      = "polar-test-public-files"
    customer_invoices_bucket_name = "polar-test-customer-invoices"
    customer_receipts_bucket_name = "polar-test-customer-receipts"
    payout_invoices_bucket_name   = "polar-test-payout-invoices"
    logs_bucket_name              = "polar-test-logs"
  }

  api_service_config = {
    custom_domains     = [{ name = "test-api.polar.sh" }]
    web_concurrency    = "6"
    database_pool_size = "20"
    plan               = "pro_plus"
  }

  workers = {
    worker-test = {
      start_command      = "uv run dramatiq -p 2 -t 4 -f polar.worker.scheduler:start polar.worker.run -f polar.worker._health:run_health_server"
      custom_domains     = [{ name = "worker-test.polar.sh" }]
      dramatiq_prom_port = "10000"
    }
    worker-test-event-mover = {
      start_command      = "uv run --package event-mover python -m event_mover"
      dramatiq_prom_port = "10001"
    }
  }

  lambda_worker_queues = {
    "high-priority"         = { memory_mb = 1024 }
    "medium-priority"       = { max_parallel_tasks = 8, memory_mb = 1024 }
    "low-priority"          = { max_parallel_tasks = 16, task_time_limit_seconds = 660, memory_mb = 1024 }
    "webhooks"              = { max_parallel_tasks = 16, max_retries = 250, memory_mb = 1024 } # Must stay above webhook_event.send's max_retries.
    "tinybird"              = { max_parallel_tasks = 128, memory_mb = 1024 }
    "invoices-and-receipts" = { max_parallel_tasks = 3, task_time_limit_seconds = 240 }
  }

  planetscale = {
    cluster_size       = "PS_10_AWS_ARM"
    deletion_protected = false

    storage = {
      storage_iops            = 3000
      storage_throughput_mibs = 125
      storage_autoscaling     = true
    }

    parameters = {
      pgconf = {
        max_connections = "50"
      }
      pgbouncer = {
        track_extra_parameters = "IntervalStyle,statement_timeout"
      }
    }

    bouncers = {
      app = {
        parameters = {
          pgbouncer = {
            default_pool_size      = "12"
            track_extra_parameters = "IntervalStyle,statement_timeout"
          }
        }
      }
      read = {
        target = "replica"
        parameters = {
          pgbouncer = {
            default_pool_size      = "12"
            track_extra_parameters = "IntervalStyle,statement_timeout"
          }
        }
      }
    }
  }

  vercel = {
    name                                  = "polar-test"
    preview_deployments_disabled          = false
    s3_upload_origins                     = "https://polar-test-files.s3.amazonaws.com https://polar-test-files.s3.us-east-2.amazonaws.com https://polar-test-public-files.s3.amazonaws.com https://polar-test-public-files.s3.us-east-2.amazonaws.com"
    checkout_embed_script_allowed_origins = "https://polar.sh,https://sandbox.polar.sh,https://test.polar.sh"

    domains = [
      {
        name = "test.polar.sh"
        dns = {
          zone_id = "22bcd1b07ec25452aab472486bc8df94"
          content = "9b3437429d7388f1.vercel-dns-016.com"
          ttl     = 600
        }
      },
    ]
  }

  vercel_environment_variables = [
    { key = "NEXT_PUBLIC_FRONTEND_BASE_URL", value = "https://test.polar.sh" },
    { key = "NEXT_PUBLIC_ENVIRONMENT", value = "test" },
    { key = "POLAR_AUTH_COOKIE_KEY", value = "polar_test_session" },
    { key = "NEXT_PUBLIC_PRODUCT_LINK_BASE_URL", value = "https://test.polar.sh/api/checkout?price=" },
    { key = "NEXT_PUBLIC_STRIPE_KEY", value = module.stack_vars.values.stripe_publishable_key, target = ["production", "development"] },
    { key = "NEXT_PUBLIC_STRIPE_KEY", value = module.stack_vars.values.stripe_publishable_key_preview, target = ["preview"], sensitive = true },
    { key = "MCP_OAUTH2_CLIENT_SECRET", value = "", target = ["production", "preview"], sensitive = true },
  ]

  # Variables read from Parameter Store
  apple_client_id                                  = module.stack_vars.values.apple_client_id
  apple_key_id                                     = module.stack_vars.values.apple_key_id
  apple_key_value                                  = module.stack_vars.values.apple_key_value
  apple_team_id                                    = module.stack_vars.values.apple_team_id
  aws_access_key_id                                = module.stack_vars.values.aws_access_key_id
  aws_secret_access_key                            = module.stack_vars.values.aws_secret_access_key
  backend_discord_bot_token                        = module.stack_vars.values.backend_discord_bot_token
  backend_discord_client_id                        = module.stack_vars.values.backend_discord_client_id
  backend_discord_client_secret                    = module.stack_vars.values.backend_discord_client_secret
  backend_logo_dev_publishable_key                 = module.stack_vars.values.backend_logo_dev_publishable_key
  backend_resend_api_key                           = module.stack_vars.values.backend_resend_api_key
  backend_sentry_dsn                               = module.stack_vars.values.backend_sentry_dsn
  backoffice_google_client_id                      = module.stack_vars.values.backoffice_google_client_id
  backoffice_google_client_secret                  = module.stack_vars.values.backoffice_google_client_secret
  backoffice_google_hosted_domain                  = module.stack_vars.values.backoffice_google_hosted_domain
  customer_portal_url_overrides                    = module.stack_vars.values.customer_portal_url_overrides
  ec2_tailscale_oauth_client_secret                = module.stack_vars.values.ec2_tailscale_oauth_client_secret
  ghcr_auth_token                                  = module.stack_vars.values.ghcr_auth_token
  ghcr_username                                    = module.stack_vars.values.ghcr_username
  github_client_id                                 = module.stack_vars.values.github_client_id
  github_client_secret                             = module.stack_vars.values.github_client_secret
  github_repository_benefits_app_identifier        = module.stack_vars.values.github_repository_benefits_app_identifier
  github_repository_benefits_app_namespace         = module.stack_vars.values.github_repository_benefits_app_namespace
  github_repository_benefits_app_private_key       = module.stack_vars.values.github_repository_benefits_app_private_key
  github_repository_benefits_client_id             = module.stack_vars.values.github_repository_benefits_client_id
  github_repository_benefits_client_secret         = module.stack_vars.values.github_repository_benefits_client_secret
  google_client_id                                 = module.stack_vars.values.google_client_id
  google_client_secret                             = module.stack_vars.values.google_client_secret
  google_service_account_json                      = module.stack_vars.values.google_service_account_json
  grafana_cloud_aws_external_id                    = module.stack_vars.values.grafana_cloud_aws_external_id
  grafana_cloud_prometheus_password                = module.stack_vars.values.grafana_cloud_prometheus_password
  grafana_cloud_prometheus_url                     = module.stack_vars.values.grafana_cloud_prometheus_url
  grafana_cloud_prometheus_username                = module.stack_vars.values.grafana_cloud_prometheus_username
  logfire_token                                    = module.stack_vars.values.logfire_token
  mintlify_assistant_api_key                       = module.stack_vars.values.mintlify_assistant_api_key
  numeral_api_key                                  = module.stack_vars.values.numeral_api_key
  planetscale_app_password                         = module.stack_vars.values.planetscale_app_password
  planetscale_metrics_token                        = module.stack_vars.values.planetscale_metrics_token
  planetscale_migrator_password                    = module.stack_vars.values.planetscale_migrator_password
  planetscale_organization                         = module.stack_vars.values.planetscale_organization
  protected_oauth2_client_ids                      = jsondecode(module.stack_vars.values.protected_oauth2_client_ids)
  private_backoffice_cloudflare_api_token          = module.stack_vars.values.private_backoffice_cloudflare_api_token
  private_backoffice_enabled                       = module.stack_vars.values.private_backoffice_enabled
  private_backoffice_tailscale_ip                  = module.stack_vars.values.private_backoffice_tailscale_ip
  private_backoffice_tailscale_oauth_client_secret = module.stack_vars.values.private_backoffice_tailscale_oauth_client_secret
  pydantic_ai_gateway_api_key                      = module.stack_vars.values.pydantic_ai_gateway_api_key
  redis_private_link_host                          = module.stack_vars.values.redis_private_link_host
  s3_files_download_salt                           = module.stack_vars.values.s3_files_download_salt
  s3_files_download_secret                         = module.stack_vars.values.s3_files_download_secret
  stripe_connect_webhook_secret                    = module.stack_vars.values.stripe_connect_webhook_secret
  stripe_publishable_key                           = module.stack_vars.values.stripe_publishable_key
  stripe_secret_key                                = module.stack_vars.values.stripe_secret_key
  stripe_webhook_secret                            = module.stack_vars.values.stripe_webhook_secret
  tailscale_version                                = module.stack_vars.values.tailscale_version
  tinybird_api_token                               = module.stack_vars.values.tinybird_api_token
  tinybird_clickhouse_token                        = module.stack_vars.values.tinybird_clickhouse_token
  tinybird_clickhouse_username                     = module.stack_vars.values.tinybird_clickhouse_username
  tinybird_read_token                              = module.stack_vars.values.tinybird_read_token
  tinybird_workspace                               = module.stack_vars.values.tinybird_workspace
  turnstile_secret                                 = module.stack_vars.values.turnstile_secret
  worker_sqs_actors                                = module.stack_vars.values.worker_sqs_actors
  vercel_pydantic_ai_gateway_api_key               = module.stack_vars.values.vercel_pydantic_ai_gateway_api_key
}
