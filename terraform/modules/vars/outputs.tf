output "values" {
  description = "Values of the variables by name. The secret ones are sensitive."
  value = merge(
    { for name in var.secret : name => aws_ssm_parameter.this[name].value },
    { for name in var.plain : name => nonsensitive(aws_ssm_parameter.this[name].value) },
  )
}

output "provider_credentials" {
  description = "Provider credentials by name, for provider blocks."
  ephemeral   = true
  sensitive   = true
  value       = { for name, parameter in ephemeral.aws_ssm_parameter.provider_credentials : name => parameter.value }
}
