variable "environment" {
  description = "Environment name."
  type        = string
}

variable "root" {
  description = "Root of the environment the variables belong to: base, db or services."
  type        = string

  validation {
    condition     = contains(keys(local.vars), var.root)
    error_message = "Unknown root. Use base, db or services."
  }
}

variable "optional_vars" {
  description = "Names of the optional variables this root sets."
  type        = set(string)
  default     = []

  validation {
    condition     = length(setsubtract(var.optional_vars, setunion(local.root.optional_secret, local.root.optional_plain))) == 0
    error_message = "Unknown variable. Add it to optional_secret or optional_plain of this root in modules/stack_vars/main.tf."
  }
}
