variable "name" {
  description = "Name of the Lambda function and its IAM role."
  type        = string
}

variable "workspace_id" {
  description = "Render workspace (owner) id, e.g. tea-xxxx."
  type        = string
}

variable "api_key" {
  description = "Render API key, scoped to the workspace, with read access to audit logs."
  type        = string
  sensitive   = true
}

variable "bucket_name" {
  description = "S3 bucket, owned by the security account, the audit log entries are written to."
  type        = string
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary attached to the Lambda IAM role."
  type        = string
}
