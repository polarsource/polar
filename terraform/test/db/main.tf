locals {
  test_enabled = true
  base         = data.terraform_remote_state.base.outputs
}

data "terraform_remote_state" "base" {
  backend = "s3"

  config = {
    bucket = "polar-tfstate-test"
    key    = "base/terraform.tfstate"
    region = "us-east-2"
  }
}

module "stack_vars" {
  source = "../../modules/stack_vars"

  environment = "test"
  root        = "db"
}

module "stack" {
  count  = local.test_enabled ? 1 : 0
  source = "../../modules/stack/db"

  name                   = "test"
  database_internal_host = "db.internal.test.polar.sh"
  redis_private_link = {
    secondary_subnets = true
    nlb_name          = "polar-test-worker-redis-b"
    target_group_name = "polar-test-worker-redis-b"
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

  vpc_id                       = local.base.vpc_id
  private_subnet_ids           = local.base.private_subnet_ids
  primary_private_subnet_ids   = local.base.primary_private_subnet_ids
  secondary_private_subnet_ids = local.base.secondary_private_subnet_ids
  lambda_security_group_id     = local.base.lambda_security_group_id
  tailscale_security_group_id  = local.base.tailscale_security_group_id
  ecs_cluster_arn              = local.base.ecs_cluster_arn

  # Variables read from Parameter Store
  grafana_cloud_prometheus_password = module.stack_vars.values.grafana_cloud_prometheus_password
  grafana_cloud_prometheus_url      = module.stack_vars.values.grafana_cloud_prometheus_url
  grafana_cloud_prometheus_username = module.stack_vars.values.grafana_cloud_prometheus_username
  planetscale_metrics_token         = module.stack_vars.values.planetscale_metrics_token
  planetscale_organization          = module.stack_vars.values.planetscale_organization
}
