output "planetscale" {
  description = "PlanetScale branch and application role."
  value       = one(module.stack[*].planetscale)
}

output "planetscale_endpoint_security_group_id" {
  description = "Security group of the PlanetScale private link endpoint."
  value       = one(module.stack[*].planetscale_endpoint_security_group_id)
}

output "redis_host" {
  description = "Hostname of the worker Redis."
  value       = one(module.stack[*].redis_host)
}

output "redis_port" {
  description = "Port of the worker Redis."
  value       = one(module.stack[*].redis_port)
}

output "redis_security_group_id" {
  description = "Security group of the worker Redis."
  value       = one(module.stack[*].redis_security_group_id)
}

output "redis_endpoint_service_name" {
  description = "VPC endpoint service name for the worker Redis."
  value       = one(module.stack[*].redis_endpoint_service_name)
}

output "redis_endpoint_service_name_b" {
  description = "VPC endpoint service name for the worker Redis on the secondary subnets, when it exists."
  value       = one(module.stack[*].redis_endpoint_service_name_b)
}

output "grafana_cloud_prometheus_url" {
  description = "Grafana Cloud Prometheus endpoint."
  value       = module.stack_vars.values.grafana_cloud_prometheus_url
}

output "grafana_cloud_prometheus_username" {
  description = "Grafana Cloud Prometheus username."
  sensitive   = true
  value       = module.stack_vars.values.grafana_cloud_prometheus_username
}

output "grafana_cloud_prometheus_password" {
  description = "Grafana Cloud Prometheus password."
  sensitive   = true
  value       = module.stack_vars.values.grafana_cloud_prometheus_password
}
