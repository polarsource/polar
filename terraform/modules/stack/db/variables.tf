variable "database_internal_host" {
  description = "Hostname that resolves to the PlanetScale private link."
  type        = string
}

variable "ecs_cluster_arn" {
  description = "ARN of the ECS cluster."
  type        = string
}

variable "grafana_cloud_prometheus_password" {
  description = "Grafana Cloud Prometheus write API key"
  type        = string
  sensitive   = true
}

variable "grafana_cloud_prometheus_url" {
  description = "Grafana Cloud Prometheus base URL"
  type        = string
}

variable "grafana_cloud_prometheus_username" {
  description = "Grafana Cloud Prometheus username (numeric stack ID)"
  type        = string
  sensitive   = true
}

variable "lambda_security_group_id" {
  description = "Shared egress security group of the Lambdas."
  type        = string
}

variable "name" {
  description = "Environment name."
  type        = string

  validation {
    condition     = contains(["production", "sandbox", "test"], var.name)
    error_message = "Must be \"production\", \"sandbox\" or \"test\"."
  }
}

variable "planetscale" {
  description = "PlanetScale branch settings, as in modules/planetscale_postgres."
  type = object({
    cluster_size       = string
    deletion_protected = optional(bool, true)
    storage = optional(object({
      storage_iops            = optional(number)
      storage_throughput_mibs = optional(number)
      minimum_storage_bytes   = optional(number)
      maximum_storage_bytes   = optional(number)
      storage_autoscaling     = optional(bool)
    }))
    parameters = optional(map(map(string)), {})
    dedicated_read_replicas = optional(map(object({
      cluster_size = string
      region       = optional(string)
      replicas     = optional(number, 1)
    })), {})
    bouncers = map(object({
      target            = optional(string, "primary")
      size              = optional(string, "PGB_5")
      replicas_per_cell = optional(number, 1)
      parameters        = optional(map(map(string)), {})
    }))
  })
}

variable "planetscale_metrics_token" {
  description = "PlanetScale service token with read_metrics_endpoints, as <token id>:<token>."
  type        = string
  sensitive   = true
}

variable "planetscale_organization" {
  description = "PlanetScale organization slug."
  type        = string
  sensitive   = true
}

variable "primary_private_subnet_ids" {
  description = "Private subnets of the primary CIDR block."
  type        = list(string)
}

variable "private_subnet_ids" {
  description = "Private subnets the workloads run in."
  type        = list(string)
}

variable "redis_node_count" {
  description = "Number of Redis nodes."
  type        = number
  default     = 1
  nullable    = false
}

variable "redis_node_type" {
  description = "ElastiCache node type."
  type        = string
  default     = "cache.t4g.micro"
  nullable    = false
}

variable "redis_private_link" {
  description = "Placement and name overrides of the Redis private link."
  type = object({
    secondary_subnets = optional(bool, false)
    nlb_name          = optional(string)
    target_group_name = optional(string)
  })
  default  = {}
  nullable = false
}

variable "redis_private_link_b_enabled" {
  description = "Whether a second Redis private link exists on the secondary subnets."
  type        = bool
  default     = false
  nullable    = false
}

variable "secondary_private_subnet_ids" {
  description = "Private subnets of the secondary CIDR block."
  type        = list(string)
}

variable "tailscale_security_group_id" {
  description = "Security group of the Tailscale router."
  type        = string
}

variable "vpc_id" {
  description = "ID of the environment VPC."
  type        = string
}
