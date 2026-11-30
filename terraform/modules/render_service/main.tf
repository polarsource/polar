# Polar Render service setup
#
# Sets up a service, and the specified workers.
# Includes the environment groups

resource "render_env_group" "google" {
  environment_id = var.render_environment_id
  name           = "google-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.google : name => { value = value } if value != null }
}

resource "render_env_group" "pydantic_ai_gateway" {
  environment_id = var.render_environment_id
  name           = "pydantic-ai-gateway-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.pydantic_ai_gateway : name => { value = value } if value != null }
}

resource "render_env_group" "backend" {
  environment_id = var.render_environment_id
  name           = "backend-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.backend : name => { value = value } if value != null }
}

resource "render_env_group" "backend_production" {
  count          = var.environment == "production" ? 1 : 0
  environment_id = var.render_environment_id
  name           = "backend-production-only"
  env_vars       = { for name, value in var.environment_groups.backend_production : name => { value = value } if value != null }
}

resource "render_env_group" "aws_s3" {
  environment_id = var.render_environment_id
  name           = "aws-s3-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.aws_s3 : name => { value = value } if value != null }
}

# Setting AWS_ROLE_ARN makes Render inject a web-identity token, so boto3
# assumes the role via OIDC and needs no static keys.
resource "render_env_group" "secrets_kms" {
  environment_id = var.render_environment_id
  name           = "secrets-kms-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.secrets_kms : name => { value = value } if value != null }
}

resource "render_env_group" "worker_sqs" {
  count          = nonsensitive(var.environment_groups.worker_sqs != null) ? 1 : 0
  environment_id = var.render_environment_id
  name           = "worker-sqs-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.worker_sqs : name => { value = value } if value != null }
}

resource "render_env_group" "github" {
  environment_id = var.render_environment_id
  name           = "github-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.github : name => { value = value } if value != null }
}

resource "render_env_group" "stripe" {
  environment_id = var.render_environment_id
  name           = "stripe-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.stripe : name => { value = value } if value != null }
}

resource "render_env_group" "logfire" {
  count          = nonsensitive(var.environment_groups.logfire != null) ? 1 : 0
  environment_id = var.render_environment_id
  name           = "logfire-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.logfire : name => { value = value } if value != null }
}


resource "render_env_group" "apple" {
  environment_id = var.render_environment_id
  name           = "apple-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.apple : name => { value = value } if value != null }
}

resource "render_env_group" "prometheus" {
  count          = nonsensitive(var.environment_groups.prometheus != null) ? 1 : 0
  environment_id = var.render_environment_id
  name           = "prometheus-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.prometheus : name => { value = value } if value != null }
}

resource "render_env_group" "slo_report" {
  count          = nonsensitive(var.environment_groups.slo_report != null) ? 1 : 0
  environment_id = var.render_environment_id
  name           = "slo-report-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.slo_report : name => { value = value } if value != null }
}

resource "render_env_group" "tinybird" {
  count          = nonsensitive(var.environment_groups.tinybird != null) ? 1 : 0
  environment_id = var.render_environment_id
  name           = "tinybird-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.tinybird : name => { value = value } if value != null }
}

resource "render_env_group" "polar_self" {
  count          = nonsensitive(var.environment_groups.polar_self != null) ? 1 : 0
  environment_id = var.render_environment_id
  name           = "polar-self-${var.environment}"
  env_vars       = { for name, value in var.environment_groups.polar_self : name => { value = value } if value != null }
}

resource "render_env_group" "memory_profile" {
  count          = var.memory_profile_config != null ? 1 : 0
  environment_id = var.render_environment_id
  name           = "memory-profile-${var.environment}"
  env_vars = {
    POLAR_MEMORY_PROFILE_ENABLED        = { value = "true" }
    POLAR_MEMORY_PROFILE_S3_BUCKET_NAME = { value = var.memory_profile_config.s3_bucket_name }
    POLAR_MEMORY_PROFILE_INTERVAL       = { value = var.memory_profile_config.interval }
  }
}

resource "render_env_group" "database" {
  environment_id = var.render_environment_id
  name           = "database-${var.environment}"
  env_vars = merge(
    {
      POLAR_POSTGRES_DATABASE      = { value = var.api_service_config.postgres_database }
      POLAR_POSTGRES_HOST          = { value = var.postgres_config.host }
      POLAR_POSTGRES_PORT          = { value = var.postgres_config.port }
      POLAR_POSTGRES_USER          = { value = var.postgres_config.user }
      POLAR_POSTGRES_PWD           = { value = var.postgres_config.password }
      POLAR_POSTGRES_READ_DATABASE = { value = var.api_service_config.postgres_read_database }
      POLAR_POSTGRES_READ_HOST     = { value = var.postgres_config.read_host }
      POLAR_POSTGRES_READ_PORT     = { value = var.postgres_config.read_port }
      POLAR_POSTGRES_READ_USER     = { value = var.postgres_config.read_user }
      POLAR_POSTGRES_READ_PWD      = { value = var.postgres_config.read_password }
    },
    var.postgres_config.host_fallback == null ? {} : {
      POLAR_POSTGRES_HOST_FALLBACK = { value = var.postgres_config.host_fallback }
      POLAR_POSTGRES_PORT_FALLBACK = { value = coalesce(var.postgres_config.port_fallback, var.postgres_config.port) }
    },
    var.postgres_config.read_host_fallback == null ? {} : {
      POLAR_POSTGRES_READ_HOST_FALLBACK = { value = var.postgres_config.read_host_fallback }
      POLAR_POSTGRES_READ_PORT_FALLBACK = { value = coalesce(var.postgres_config.read_port_fallback, var.postgres_config.read_port) }
    },
    # Let asyncpg and libpq use PGSSLMODE; POLAR_POSTGRES_SSL=true overrides it with require.
    var.postgres_config.sslmode == null ? {} : {
      POLAR_POSTGRES_SSL = { value = "false" }
      PGSSLMODE          = { value = var.postgres_config.sslmode }
    },
    var.postgres_config.sslrootcert == null ? {} : {
      PGSSLROOTCERT = { value = var.postgres_config.sslrootcert }
    },
  )
}

resource "render_env_group" "redis" {
  environment_id = var.render_environment_id
  name           = "redis-${var.environment}"
  env_vars = {
    POLAR_REDIS_URL = { value = "rediss://${var.redis_config.host}:${var.redis_config.port}/${var.api_service_config.redis_db}?ssl_check_hostname=false" }
  }
}

# Services


locals {
  api_max_instances = var.environment == "sandbox" ? 2 : 6
  # Old and new instances can coexist during a rollout.
  api_peak_processes = 2 * sum(concat([local.api_max_instances * tonumber(var.api_service_config.web_concurrency)], [
    for service in values(var.additional_api_services) :
    service.autoscaling.max * tonumber(coalesce(service.web_concurrency, var.api_service_config.web_concurrency))
  ]))

  # Reserve 25% for other clients and one primary connection per API process for OAuth.
  api_client_caps = var.api_service_config.bouncer_client_limits == null ? null : {
    for name, limit in var.api_service_config.bouncer_client_limits :
    name => floor(limit * 0.75 / local.api_peak_processes) - (name == "app" ? 1 : 0)
  }
  api_pool_env = local.api_client_caps == null ? {
    POLAR_DATABASE_POOL_SIZE = { value = var.api_service_config.database_pool_size }
    } : {
    POLAR_DATABASE_POOL_SIZE         = { value = tostring(ceil(local.api_client_caps.app / 2)) }
    POLAR_DATABASE_MAX_OVERFLOW      = { value = tostring(floor(local.api_client_caps.app / 2)) }
    POLAR_DATABASE_READ_POOL_SIZE    = { value = tostring(ceil(local.api_client_caps.read / 2)) }
    POLAR_DATABASE_READ_MAX_OVERFLOW = { value = tostring(floor(local.api_client_caps.read / 2)) }
    POLAR_DATABASE_SYNC_POOL_SIZE    = { value = "1" }
    POLAR_DATABASE_SYNC_MAX_OVERFLOW = { value = "0" }
  }
}

resource "render_web_service" "api" {
  environment_id     = var.render_environment_id
  name               = "api${local.env_suffix}"
  plan               = var.api_service_config.plan
  region             = "ohio"
  health_check_path  = "/healthz"
  pre_deploy_command = var.api_service_config.pre_deploy_command

  # Deploy from the "latest" tag so newly created services come up on the most
  # recent main build. CI deploys specific digests out-of-band (deploy_server.sh),
  # so ignore_changes below keeps Terraform from reverting them.
  runtime_source = {
    image = {
      image_url              = split("@", var.api_service_config.image_url)[0]
      registry_credential_id = var.registry_credential_id
      tag                    = "latest"
    }
  }

  lifecycle {
    ignore_changes = [runtime_source.image]
    precondition {
      condition     = local.api_client_caps == null ? true : min(local.api_client_caps.app, local.api_client_caps.read) >= 1
      error_message = "PgBouncer client limits must allow at least one connection per async API pool at peak process count."
    }
  }

  autoscaling = contains(["production", "test"], var.environment) ? {
    enabled = true
    min     = 3
    max     = local.api_max_instances
    criteria = {
      cpu = {
        enabled    = true
        percentage = 55
      }
      memory = {
        enabled    = true
        percentage = 85
      }
    }
    } : var.environment == "sandbox" ? {
    enabled = true
    min     = 2
    max     = local.api_max_instances
    criteria = {
      cpu = {
        enabled    = true
        percentage = 90
      }
      memory = {
        enabled    = true
        percentage = 90
      }
    }
  } : null

  custom_domains = var.api_service_config.custom_domains

  env_vars = merge(
    {
      SERVICE_NAME             = { value = "api${local.env_suffix}" }
      WEB_CONCURRENCY          = { value = var.api_service_config.web_concurrency }
      FORWARDED_ALLOW_IPS      = { value = var.api_service_config.forwarded_allow_ips }
      POLAR_BACKOFFICE_ENABLED = { value = "false" }
      POLAR_ALLOWED_HOSTS      = { value = var.api_service_config.allowed_hosts }
      POLAR_CORS_ORIGINS       = { value = var.api_service_config.cors_origins }
    },
    local.api_pool_env,
    # The pre-deploy command runs migrations on the API service.
    var.postgres_config.migration_user == null ? {} : {
      POLAR_POSTGRES_MIGRATION_USER = { value = var.postgres_config.migration_user }
      POLAR_POSTGRES_MIGRATION_PWD  = { value = var.postgres_config.migration_password }
    },
  )
}

# Runs the API image without migrations; plan, autoscaling and custom domains are set per service.
resource "render_web_service" "api_copy" {
  for_each = var.additional_api_services

  environment_id    = var.render_environment_id
  name              = each.key
  plan              = coalesce(each.value.plan, var.api_service_config.plan)
  region            = "ohio"
  health_check_path = "/healthz"
  start_command     = each.value.start_command

  runtime_source = {
    image = {
      image_url              = split("@", coalesce(each.value.image_url, var.api_service_config.image_url))[0]
      registry_credential_id = var.registry_credential_id
      tag                    = "latest"
    }
  }

  lifecycle {
    ignore_changes = [runtime_source.image]
  }

  autoscaling = {
    enabled = true
    min     = each.value.autoscaling.min
    max     = each.value.autoscaling.max
    criteria = {
      cpu = {
        enabled    = true
        percentage = each.value.autoscaling.cpu_percentage
      }
      memory = {
        enabled    = true
        percentage = each.value.autoscaling.memory_percentage
      }
    }
  }

  custom_domains = length(each.value.custom_domains) > 0 ? each.value.custom_domains : null

  env_vars = merge(local.api_pool_env, {
    SERVICE_NAME             = { value = each.key }
    WEB_CONCURRENCY          = { value = coalesce(each.value.web_concurrency, var.api_service_config.web_concurrency) }
    FORWARDED_ALLOW_IPS      = { value = var.api_service_config.forwarded_allow_ips }
    POLAR_BACKOFFICE_ENABLED = { value = "false" }
    POLAR_ALLOWED_HOSTS      = { value = var.api_service_config.allowed_hosts }
    POLAR_CORS_ORIGINS       = { value = var.api_service_config.cors_origins }
  })
}

resource "render_web_service" "worker" {
  for_each = var.workers

  environment_id    = var.render_environment_id
  name              = each.key
  plan              = each.value.plan
  region            = "ohio"
  health_check_path = "/"
  start_command     = each.value.start_command
  num_instances     = each.value.num_instances

  # Deploy from the "latest" tag so newly created services come up on the most
  # recent main build. CI deploys specific digests out-of-band (deploy_server.sh),
  # so ignore_changes below keeps Terraform from reverting them.
  runtime_source = {
    image = {
      image_url              = split("@", each.value.image_url)[0]
      registry_credential_id = var.registry_credential_id
      tag                    = "latest"
    }
  }

  lifecycle {
    ignore_changes = [runtime_source.image]
  }

  custom_domains = length(each.value.custom_domains) > 0 ? each.value.custom_domains : null

  env_vars = merge(
    {
      SERVICE_NAME             = { value = each.key }
      dramatiq_prom_port       = { value = each.value.dramatiq_prom_port }
      POLAR_DATABASE_POOL_SIZE = { value = each.value.database_pool_size }
    },
    (each.value.redis_host != null && each.value.redis_port != null && each.value.redis_db != null) ? {
      POLAR_REDIS_URL = { value = "redis://${each.value.redis_host}:${each.value.redis_port}/${each.value.redis_db}" }
    } : {}
  )
}

resource "render_cron_job" "cron" {
  for_each = var.cron_jobs

  environment_id = var.render_environment_id
  name           = each.key
  plan           = each.value.plan
  region         = "ohio"
  schedule       = each.value.schedule
  start_command  = each.value.start_command

  # Cron jobs use tag "latest" instead of a pinned digest so Render
  # automatically pulls the newest image before each run.
  runtime_source = {
    image = {
      image_url              = split("@", coalesce(each.value.image_url, var.api_service_config.image_url))[0]
      registry_credential_id = var.registry_credential_id
      tag                    = "latest"
    }
  }

  env_vars = {
    SERVICE_NAME             = { value = each.key }
    POLAR_DATABASE_POOL_SIZE = { value = each.value.database_pool_size }
  }
}

locals {
  env_suffix      = var.environment == "production" ? "" : "-${var.environment}"
  api_ids         = concat([render_web_service.api.id], [for a in render_web_service.api_copy : a.id])
  worker_ids      = [for w in render_web_service.worker : w.id]
  cron_job_ids    = [for c in render_cron_job.cron : c.id]
  all_service_ids = concat(local.api_ids, local.worker_ids, local.cron_job_ids, render_private_service.backoffice[*].id)

  web_service_ids_by_name = { for s in concat([render_web_service.api], values(render_web_service.api_copy), values(render_web_service.worker)) : s.name => s.id }
}

# Env group links
resource "render_env_group_link" "database" {
  env_group_id = render_env_group.database.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "redis" {
  env_group_id = render_env_group.redis.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "aws_s3" {
  env_group_id = render_env_group.aws_s3.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "secrets_kms" {
  env_group_id = render_env_group.secrets_kms.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "worker_sqs" {
  count        = nonsensitive(var.environment_groups.worker_sqs != null) ? 1 : 0
  env_group_id = render_env_group.worker_sqs[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "google" {
  env_group_id = render_env_group.google.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "github" {
  env_group_id = render_env_group.github.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "backend" {
  env_group_id = render_env_group.backend.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "backend_production" {
  count        = var.environment == "production" ? 1 : 0
  env_group_id = render_env_group.backend_production[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "stripe" {
  env_group_id = render_env_group.stripe.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "logfire" {
  count        = nonsensitive(var.environment_groups.logfire != null) ? 1 : 0
  env_group_id = render_env_group.logfire[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "pydantic_ai_gateway" {
  env_group_id = render_env_group.pydantic_ai_gateway.id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "apple" {
  env_group_id = render_env_group.apple.id
  service_ids  = concat(local.api_ids, render_private_service.backoffice[*].id)
}

resource "render_env_group_link" "prometheus" {
  count        = nonsensitive(var.environment_groups.prometheus != null) ? 1 : 0
  env_group_id = render_env_group.prometheus[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "slo_report" {
  count        = nonsensitive(var.environment_groups.slo_report != null) ? 1 : 0
  env_group_id = render_env_group.slo_report[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "tinybird" {
  count        = nonsensitive(var.environment_groups.tinybird != null) ? 1 : 0
  env_group_id = render_env_group.tinybird[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "polar_self" {
  count        = nonsensitive(var.environment_groups.polar_self != null) ? 1 : 0
  env_group_id = render_env_group.polar_self[0].id
  service_ids  = local.all_service_ids
}

resource "render_env_group_link" "memory_profile" {
  count        = var.memory_profile_config != null ? 1 : 0
  env_group_id = render_env_group.memory_profile[0].id
  service_ids = (
    var.memory_profile_config.services != null
    ? [for name in var.memory_profile_config.services : local.web_service_ids_by_name[name]]
    : concat(local.api_ids, local.worker_ids, render_private_service.backoffice[*].id)
  )
}

resource "cloudflare_dns_record" "resend_dkim" {
  zone_id = var.resend_domain.zone_id
  name    = "resend._domainkey.${var.email_from_domain}"
  type    = "TXT"
  content = var.resend_domain.dkim_public_key
  ttl     = 1
}

resource "cloudflare_dns_record" "resend_spf_mx" {
  zone_id  = var.resend_domain.zone_id
  name     = "send.${var.email_from_domain}"
  type     = "MX"
  content  = "feedback-smtp.us-east-1.amazonses.com"
  priority = 10
  ttl      = 1
}

resource "cloudflare_dns_record" "resend_spf_txt" {
  zone_id = var.resend_domain.zone_id
  name    = "send.${var.email_from_domain}"
  type    = "TXT"
  content = var.resend_domain.spf_policy
  ttl     = 1
}

resource "cloudflare_dns_record" "resend_mail" {
  zone_id = var.resend_domain.zone_id
  name    = "mail.${var.email_from_domain}"
  type    = "CNAME"
  content = "send.forge.rmta.net"
  proxied = false
  ttl     = 1
}
