variable "ec2_tailscale_oauth_client_secret" {
  description = "Tailscale OAuth client secret with Auth Keys write permission for tag:router and tag:production, and DNS write permission"
  type        = string
  sensitive   = true
}

variable "ghcr_auth_token" {
  description = "GitHub Container Registry auth token (Personal Access Token with read:packages scope)"
  type        = string
  sensitive   = true
}

variable "ghcr_username" {
  description = "GitHub username for GHCR authentication"
  type        = string
  sensitive   = true
}

variable "name" {
  description = "Environment name."
  type        = string

  validation {
    condition     = contains(["production", "sandbox", "test"], var.name)
    error_message = "Must be \"production\", \"sandbox\" or \"test\"."
  }
}

variable "secret_recovery_window_in_days" {
  description = "Recovery window of the Secrets Manager secrets."
  type        = number
  default     = null
}

variable "tailscale_advertise_connector" {
  description = "Advertise the subnet router as a Tailscale App Connector."
  type        = bool
  default     = false
  nullable    = false
}

variable "tailscale_advertise_tags" {
  description = "Extra tags the subnet router advertises."
  type        = list(string)
  default     = []
}

variable "tailscale_version" {
  description = "Shared Tailscale release from the Global Settings variable set."
  type        = string
}

variable "vpc_primary_private_subnets_enabled" {
  description = "Whether the primary-CIDR private subnets exist."
  type        = bool
  default     = true
  nullable    = false
}

variable "vpc_secondary_cidr_block" {
  description = "Secondary VPC CIDR block. When set, workloads run in its subnets."
  type        = string
  default     = null
}
