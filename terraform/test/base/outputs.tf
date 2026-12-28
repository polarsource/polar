output "vpc_id" {
  description = "ID of the environment VPC."
  value       = one(module.stack[*].vpc_id)
}

output "public_subnet_ids" {
  description = "Public subnets of the VPC."
  value       = one(module.stack[*].public_subnet_ids)
}

output "private_subnet_ids" {
  description = "Private subnets the workloads run in."
  value       = one(module.stack[*].private_subnet_ids)
}

output "primary_private_subnet_ids" {
  description = "Private subnets of the primary CIDR block."
  value       = one(module.stack[*].primary_private_subnet_ids)
}

output "secondary_private_subnet_ids" {
  description = "Private subnets of the secondary CIDR block."
  value       = one(module.stack[*].secondary_private_subnet_ids)
}

output "egress_ip" {
  description = "Static NAT egress IP of the VPC."
  value       = one(module.stack[*].egress_ip)
}

output "ecs_cluster_arn" {
  description = "ARN of the ECS cluster."
  value       = one(module.stack[*].ecs_cluster_arn)
}

output "ecs_cluster_name" {
  description = "Name of the ECS cluster."
  value       = one(module.stack[*].ecs_cluster_name)
}

output "lambda_security_group_id" {
  description = "Shared egress security group of the Lambdas."
  value       = one(module.stack[*].lambda_security_group_id)
}

output "tailscale_security_group_id" {
  description = "Security group of the Tailscale router."
  value       = one(module.stack[*].tailscale_security_group_id)
}

output "registry_credential_id" {
  description = "Render registry credential for GHCR."
  value       = one(module.stack[*].registry_credential_id)
}

output "ghcr_username" {
  description = "GHCR username."
  sensitive   = true
  value       = module.stack_vars.values.ghcr_username
}

output "ghcr_auth_token" {
  description = "GHCR token."
  sensitive   = true
  value       = module.stack_vars.values.ghcr_auth_token
}
