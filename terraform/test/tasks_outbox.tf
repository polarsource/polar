resource "aws_secretsmanager_secret" "tasks_outbox_password" {
  count                   = local.test_enabled ? 1 : 0
  name                    = "polar-test-tasks-outbox-postgres-password"
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "tasks_outbox_password" {
  count         = local.test_enabled ? 1 : 0
  secret_id     = aws_secretsmanager_secret.tasks_outbox_password[0].id
  secret_string = local.planetscale_postgres_config.password
}

resource "aws_secretsmanager_secret" "tasks_outbox_logfire_token" {
  count                   = local.test_enabled ? 1 : 0
  name                    = "polar-test-tasks-outbox-logfire-token"
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "tasks_outbox_logfire_token" {
  count         = local.test_enabled ? 1 : 0
  secret_id     = aws_secretsmanager_secret.tasks_outbox_logfire_token[0].id
  secret_string = var.logfire_token
}

resource "aws_security_group" "tasks_outbox" {
  count  = local.test_enabled ? 1 : 0
  name   = "polar-test-tasks-outbox"
  vpc_id = module.vpc[0].vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

module "tasks_outbox" {
  count  = local.test_enabled ? 1 : 0
  source = "../modules/ecs_service"

  environment              = "test"
  name                     = "tasks-outbox"
  cluster_arn              = module.ecs_cluster[0].cluster_arn
  image                    = "ghcr.io/polarsource/polar-tasks-outbox:latest"
  profile                  = "tiny"
  subnet_ids               = module.vpc[0].secondary_private_subnet_ids
  security_group_ids       = [aws_security_group.tasks_outbox[0].id]
  permissions_boundary_arn = data.aws_iam_policy.permission_boundary.arn
  repository_credentials   = { arn = aws_secretsmanager_secret.ghcr[0].arn }
  tags                     = { Environment = "test", Service = "tasks-outbox" }

  # Omit POLAR_REDIS_URL to drain outbox copies while the existing brokers dispatch jobs.
  environment_variables = {
    POLAR_POSTGRES_HOST     = local.planetscale_postgres_config.host
    POLAR_POSTGRES_PORT     = local.planetscale_postgres_config.port
    POLAR_POSTGRES_DATABASE = module.planetscale.database_name
    POLAR_POSTGRES_USER     = local.planetscale_postgres_config.user
    POLAR_POSTGRES_SSL_MODE = "Require"
    SECRET_VERSION_ID       = aws_secretsmanager_secret_version.tasks_outbox_password[0].version_id
  }

  secrets = {
    LOGFIRE_TOKEN      = "${aws_secretsmanager_secret.tasks_outbox_logfire_token[0].arn}:::${aws_secretsmanager_secret_version.tasks_outbox_logfire_token[0].version_id}"
    POLAR_POSTGRES_PWD = aws_secretsmanager_secret.tasks_outbox_password[0].arn
  }

  depends_on = [aws_secretsmanager_secret_version.ghcr]
}
