variable "path" {
  description = "Parameter Store path the values live under, such as /terraform/sandbox."
  type        = string
}

variable "secret" {
  description = "Names of the secret variables, stored as SecureString."
  type        = set(string)
  default     = []
}

variable "plain" {
  description = "Names of the plain variables, stored as String. Their values show in plans."
  type        = set(string)
  default     = []

  validation {
    condition     = length(setintersection(var.plain, var.secret)) == 0
    error_message = "These names are in both secret and plain: ${join(", ", setintersection(var.plain, var.secret))}."
  }
}

variable "provider_credentials" {
  description = "Names of the provider credentials, stored as SecureString under providers/ and kept out of the state."
  type        = set(string)
  default     = []
}
