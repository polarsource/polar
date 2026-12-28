output "planetscale" {
  description = "PlanetScale branch and application role."
  value       = module.planetscale
}

output "planetscale_endpoint_security_group_id" {
  description = "Security group of the PlanetScale private link endpoint."
  value       = module.planetscale_private_link.security_group_id
}

output "redis_host" {
  description = "Hostname of the worker Redis."
  value       = module.redis.host
}

output "redis_port" {
  description = "Port of the worker Redis."
  value       = module.redis.port
}

output "redis_security_group_id" {
  description = "Security group of the worker Redis."
  value       = module.redis.security_group_id
}

output "redis_endpoint_service_name" {
  description = "VPC endpoint service name for the worker Redis."
  value       = module.redis_private_link.service_name
}

output "redis_endpoint_service_name_b" {
  description = "VPC endpoint service name for the worker Redis on the secondary subnets, when it exists."
  value       = one(module.redis_private_link_b[*].service_name)
}
