output "lambda_worker_ecr_repository_url" {
  description = "ECR repository URL for the test Lambda worker image."
  value       = try(module.stack[0].lambda_worker_ecr_repository_url, null)
}

output "grafana_cloudwatch_role_arn" {
  description = "IAM role ARN to provide in the Grafana Cloud CloudWatch scrape setup."
  value       = try(module.stack[0].grafana_cloudwatch_role_arn, null)
}

output "additional_api_service_ids" {
  description = "IDs of the additional Render API services."
  value       = one(module.stack[*].additional_api_service_ids)
}

output "private_backoffice_service_id" {
  description = "ID of the private backoffice Render service."
  value       = one(module.stack[*].private_backoffice_service_id)
}
