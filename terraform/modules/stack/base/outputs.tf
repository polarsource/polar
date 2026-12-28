output "vpc_id" {
  description = "ID of the environment VPC."
  value       = module.vpc.vpc_id
}

output "public_subnet_ids" {
  description = "Public subnets of the VPC."
  value       = module.vpc.public_subnet_ids
}

output "private_subnet_ids" {
  description = "Private subnets the workloads run in."
  value       = local.private_subnet_ids
}

output "primary_private_subnet_ids" {
  description = "Private subnets of the primary CIDR block."
  value       = module.vpc.private_subnet_ids
}

output "secondary_private_subnet_ids" {
  description = "Private subnets of the secondary CIDR block."
  value       = module.vpc.secondary_private_subnet_ids
}

output "egress_ip" {
  description = "Static NAT egress IP of the VPC."
  value       = module.egress_ip.public_ip
}

output "ecs_cluster_arn" {
  description = "ARN of the ECS cluster."
  value       = module.ecs_cluster.cluster_arn
}

output "ecs_cluster_name" {
  description = "Name of the ECS cluster."
  value       = module.ecs_cluster.cluster_name
}

output "lambda_security_group_id" {
  description = "Shared egress security group of the Lambdas."
  value       = aws_security_group.lambda.id
}

output "tailscale_security_group_id" {
  description = "Security group of the Tailscale router."
  value       = module.ec2_tailscale.security_group_id
}

output "registry_credential_id" {
  description = "Render registry credential for GHCR."
  value       = render_registry_credential.ghcr.id
}
