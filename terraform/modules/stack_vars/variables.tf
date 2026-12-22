variable "environment" {
  description = "Environment name."
  type        = string
}

variable "optional_vars" {
  description = "Names of the optional variables this environment sets."
  type        = set(string)
  default     = []

  validation {
    condition     = length(setsubtract(var.optional_vars, setunion(local.optional_secret, local.optional_plain))) == 0
    error_message = "Unknown variable. Add it to optional_secret or optional_plain in modules/stack_vars/main.tf."
  }
}
