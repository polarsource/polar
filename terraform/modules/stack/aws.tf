data "aws_iam_policy" "permission_boundary" {
  name = "PolarPermissionBoundary"
}

module "secrets_kms" {
  source = "../render_secrets_kms"

  environment              = var.name
  render_owner_id          = "tea-ch0f74hjvhtkjjvvhnr0"
  render_environment_id    = var.render_environment_id
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn
}

module "jwks_signing_key" {
  source = "../jwks_signing_key"

  environment = var.name
  role_name   = module.secrets_kms.role_name
  generations = {
    "2026-09"     = { key_spec = "RSA_2048", can_sign = true }
    "2026-12"     = { key_spec = "ECC_NIST_P256", can_sign = true }
    "2026-12-rsa" = { key_spec = "RSA_3072", can_sign = true }
  }
  current_generation = "2026-12"
}

module "hash_secret" {
  source = "../hash_secret"

  environment = var.name
  role_name   = module.secrets_kms.role_name
}

module "lambda_worker_ecr" {
  source = "../ecr_repository"

  name = "polar-${var.name}-lambda-worker"
}

module "redis" {
  source = "../aws_redis"

  name       = "polar-${var.name}-worker"
  vpc_id     = module.vpc.vpc_id
  subnet_ids = local.private_subnet_ids
  node_type  = var.redis_node_type
  node_count = var.redis_node_count
  tags       = local.lambda_worker_tags
}

resource "aws_vpc_security_group_ingress_rule" "redis_lambda" {
  security_group_id            = module.redis.security_group_id
  referenced_security_group_id = aws_security_group.lambda.id
  from_port                    = module.redis.port
  to_port                      = module.redis.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "redis_tailscale" {
  security_group_id            = module.redis.security_group_id
  referenced_security_group_id = module.ec2_tailscale.security_group_id
  from_port                    = module.redis.port
  to_port                      = module.redis.port
  ip_protocol                  = "tcp"
}

module "redis_private_link" {
  source = "../redis_private_link"

  name                     = "polar-${var.name}-worker-redis"
  vpc_id                   = module.vpc.vpc_id
  subnet_ids               = var.redis_private_link.secondary_subnets ? module.vpc.secondary_private_subnet_ids : module.vpc.private_subnet_ids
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
  source = "../redis_private_link"

  name                     = "polar-${var.name}-worker-redis-b"
  vpc_id                   = module.vpc.vpc_id
  subnet_ids               = module.vpc.secondary_private_subnet_ids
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

locals {
  files_bucket_name        = "polar-${var.name}-files"
  files_public_bucket_name = var.aws_s3_config.files_public_bucket_name
  diagnostics_bucket_name  = "polar-${var.name}-diagnostics"

  worker_sqs_queue_prefix = "polar-${var.name}-tasks"

  lambda_worker_secrets = merge(
    module.backend_environment.environment_variables,
    module.backend_environment.secret_environment_variables,
    {
      POLAR_POSTGRES_DATABASE = module.planetscale.database_name
      POLAR_POSTGRES_HOST     = local.planetscale_postgres_config.host
      POLAR_POSTGRES_PORT     = local.planetscale_postgres_config.port
      POLAR_POSTGRES_USER     = local.planetscale_postgres_config.user
      POLAR_POSTGRES_SSL      = "false"
      PGSSLMODE               = local.planetscale_postgres_config.sslmode
      PGSSLROOTCERT           = "/etc/pki/tls/certs/ca-bundle.crt"
      POLAR_REDIS_URL         = "rediss://${module.redis.host}:${tostring(module.redis.port)}/1"
      POLAR_POSTGRES_PWD      = local.planetscale_postgres_config.password
      TAILSCALE_AUTHKEY       = var.lambda_worker_tailscale_token
    },
  )

  lambda_worker_name                 = "default"
  lambda_worker_reserved_concurrency = null

  lambda_worker_tags = {
    Environment = var.name
    Service     = "task-worker"
  }
}

resource "aws_secretsmanager_secret" "lambda_worker" {
  name                    = "polar-${var.name}-worker-lambda"
  recovery_window_in_days = var.secret_recovery_window_in_days
  tags                    = local.lambda_worker_tags
}

resource "aws_secretsmanager_secret_version" "lambda_worker" {
  secret_id     = aws_secretsmanager_secret.lambda_worker.id
  secret_string = jsonencode(local.lambda_worker_secrets)
}

module "lambda_worker" {
  source = "../aws_task_worker"

  environment              = var.name
  name                     = local.lambda_worker_name
  queue_name               = "${local.worker_sqs_queue_prefix}-${local.lambda_worker_name}"
  queue_prefix             = local.worker_sqs_queue_prefix
  image_uri                = "${module.lambda_worker_ecr.repository_url}:latest"
  enabled                  = true
  reserved_concurrency     = local.lambda_worker_reserved_concurrency
  tags                     = local.lambda_worker_tags
  subnet_ids               = local.lambda_subnet_ids
  security_group_ids       = local.lambda_security_group_ids
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn

  secrets_arn        = aws_secretsmanager_secret.lambda_worker.arn
  secrets_version_id = aws_secretsmanager_secret_version.lambda_worker.version_id
  kms_key_arn        = module.secrets_kms.key_arn

  additional_policy_documents = [
    data.aws_iam_policy_document.s3_access.json,
    module.hash_secret.read_policy_json,
  ]
}

module "lambda_worker_queue" {
  for_each = var.lambda_worker_queues
  source   = "../aws_task_worker"

  environment              = var.name
  name                     = each.key
  queue_name               = "${local.worker_sqs_queue_prefix}-${each.key}"
  queue_prefix             = local.worker_sqs_queue_prefix
  image_uri                = "${module.lambda_worker_ecr.repository_url}:latest"
  enabled                  = each.value.processing_enabled
  timeout_seconds          = each.value.task_time_limit_seconds
  max_concurrency          = each.value.max_parallel_tasks
  reserved_concurrency     = each.value.guaranteed_parallel_tasks
  max_retries              = each.value.max_retries
  memory_size              = each.value.memory_mb
  tags                     = local.lambda_worker_tags
  subnet_ids               = local.lambda_subnet_ids
  security_group_ids       = local.lambda_security_group_ids
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn

  secrets_arn        = aws_secretsmanager_secret.lambda_worker.arn
  secrets_version_id = aws_secretsmanager_secret_version.lambda_worker.version_id
  kms_key_arn        = module.secrets_kms.key_arn

  additional_policy_documents = [
    data.aws_iam_policy_document.s3_access.json,
    module.hash_secret.read_policy_json,
  ]
}

# =============================================================================
# S3 access policy (attached to the secrets_kms role and the worker Lambdas)
# The buckets live in the management account, which grants these roles in its
# bucket policies.
# =============================================================================

data "aws_iam_policy_document" "s3_access" {
  statement {
    sid = "FilesReadWriteDelete"
    actions = [
      "s3:PutObject",
      "s3:GetObject",
      "s3:GetObjectAttributes",
      "s3:GetObjectVersion",
      "s3:GetObjectVersionAttributes",
      "s3:DeleteObject",
      "s3:DeleteObjectVersion",
      "s3:AbortMultipartUpload",
    ]
    resources = [
      "arn:aws:s3:::${local.files_bucket_name}/*",
      "arn:aws:s3:::${local.files_public_bucket_name}/*",
    ]
  }

  statement {
    sid = "DocumentsReadWrite"
    actions = [
      "s3:PutObject",
      "s3:GetObject",
      "s3:GetObjectAttributes",
      "s3:GetObjectVersion",
      "s3:GetObjectVersionAttributes",
    ]
    resources = [
      "arn:aws:s3:::${var.aws_s3_config.customer_invoices_bucket_name}/*",
      "arn:aws:s3:::${var.aws_s3_config.customer_receipts_bucket_name}/*",
      "arn:aws:s3:::${var.aws_s3_config.payout_invoices_bucket_name}/*",
    ]
  }

  statement {
    sid       = "LogsWrite"
    actions   = ["s3:PutObject"]
    resources = ["arn:aws:s3:::${var.aws_s3_config.logs_bucket_name}/*"]
  }

  statement {
    sid       = "DiagnosticsWrite"
    actions   = ["s3:PutObject"]
    resources = ["arn:aws:s3:::${local.diagnostics_bucket_name}/*"]
  }
}

resource "aws_iam_role_policy" "s3_access" {
  name   = "polar-${var.name}-s3-access"
  role   = module.secrets_kms.role_name
  policy = data.aws_iam_policy_document.s3_access.json
}

# =============================================================================
# Task producer policy (SQS send-only, attached to the Render backend OIDC role)
# =============================================================================

data "aws_iam_policy_document" "tasks_producer" {
  statement {
    sid = "SendTasks"
    actions = [
      "sqs:SendMessage",
      "sqs:GetQueueUrl",
    ]
    resources = concat(
      [module.lambda_worker.queue_arn],
      [for worker in module.lambda_worker_queue : worker.queue_arn],
    )
  }
}

resource "aws_iam_role_policy" "tasks_producer" {
  name   = "polar-${var.name}-tasks-producer"
  role   = module.secrets_kms.role_name
  policy = data.aws_iam_policy_document.tasks_producer.json
}

# =============================================================================
# GitHub Actions OIDC role (builds the task-worker image and deploys it)
# =============================================================================

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "lambda_worker_deploy" {
  override_policy_documents = var.lambda_worker_deploy_policy_documents

  statement {
    sid       = "EcrAuthorization"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "EcrPush"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:GetDownloadUrlForLayer",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    resources = [module.lambda_worker_ecr.repository_arn]
  }

  statement {
    sid     = "UpdateFunctionCode"
    actions = ["lambda:UpdateFunctionCode"]
    resources = [
      for function_name in concat(
        [module.lambda_worker.function_name],
        [for worker in module.lambda_worker_queue : worker.function_name],
      ) :
      "arn:aws:lambda:us-east-2:${data.aws_caller_identity.current.account_id}:function:${function_name}"
    ]
  }
}

resource "aws_iam_policy" "lambda_worker_deploy" {
  name   = "github-actions-lambda-worker-deploy${var.github_actions_name_suffix}"
  policy = data.aws_iam_policy_document.lambda_worker_deploy.json
}

module "github_oidc_lambda_worker" {
  source = "../github_oidc"

  role_name       = "github-actions-lambda-worker${var.github_actions_name_suffix}"
  github_org      = "polarsource"
  github_repo     = "polar"
  github_subjects = ["ref:refs/heads/main"]
  policy_arns = {
    deploy = aws_iam_policy.lambda_worker_deploy.arn
  }
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn
}

# =============================================================================
# GuardDuty malware scan results → tasks queue
# =============================================================================

module "guardduty_scan_events" {
  source = "../guardduty_scan_events"

  environment       = var.name
  bucket_names      = [local.files_bucket_name, local.files_public_bucket_name]
  source_account_id = "975049931254"
  queue_arn         = module.lambda_worker.queue_arn
  queue_url         = module.lambda_worker.queue_url
  dlq_arn           = module.lambda_worker.dlq_arn
  dlq_url           = module.lambda_worker.dlq_url
}

module "grafana_cloudwatch_role" {
  source = "../grafana_cloudwatch_role"

  name                     = "polar-${var.name}-grafana-cloudwatch"
  external_id              = var.grafana_cloud_aws_external_id
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn
  tags                     = local.lambda_worker_tags
}
