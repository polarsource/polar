output "hash_secret_read_policy_json" {
  description = "IAM policy document that grants read access to the hash secret."
  value       = module.hash_secret.read_policy_json
}

output "cloudflare_ipv4_ranges" {
  description = "Cloudflare IPv4 ranges."
  value       = module.cloudflare_ips.ipv4_ranges
}

output "backend_environment_variables" {
  description = "Non-secret backend environment variables."
  value       = module.backend_environment.environment_variables
}

output "backend_secret_environment_variables" {
  description = "Secret backend environment variables."
  value       = module.backend_environment.secret_environment_variables
  sensitive   = true
}

output "planetscale_postgres_config" {
  description = "Connection settings of the application database."
  value       = local.planetscale_postgres_config
  sensitive   = true
}

output "api_service_url" {
  description = "Render URL of the API service."
  value       = module.render.api_service_url
}

output "additional_api_service_ids" {
  description = "IDs of the additional Render API services."
  value       = module.render.additional_api_service_ids
}

output "private_backoffice_service_id" {
  description = "ID of the private backoffice Render service."
  value       = module.render.private_backoffice_service_id
}

output "lambda_worker_function_name" {
  description = "Function name of the default Lambda worker."
  value       = module.lambda_worker.function_name
}

output "lambda_worker_queue_url" {
  description = "SQS queue URL of the default Lambda worker."
  value       = module.lambda_worker.queue_url
}

output "lambda_worker_ecr_repository_url" {
  description = "ECR repository URL of the Lambda worker image."
  value       = module.lambda_worker_ecr.repository_url
}

output "grafana_cloudwatch_role_arn" {
  description = "IAM role ARN for the Grafana Cloud CloudWatch scrape."
  value       = module.grafana_cloudwatch_role.role_arn
}

output "forwarded_allow_ips" {
  description = "Proxy ranges the API trusts for forwarded headers."
  value       = local.forwarded_allow_ips
}

output "api_allowed_hosts" {
  description = "JSON list of hostnames the API accepts."
  value       = local.api_allowed_hosts
}

output "api_cors_origins" {
  description = "JSON list of origins the API allows."
  value       = local.api_cors_origins
}

output "tasks_producer_policy_json" {
  description = "IAM policy document that allows sending to the task queues."
  value       = data.aws_iam_policy_document.tasks_producer.json
}
