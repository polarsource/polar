output "values" {
  description = "Values of the variables by name. The secret ones are sensitive."
  value       = module.this.values
}

output "provider_credentials" {
  description = "Provider credentials by name, for provider blocks."
  ephemeral   = true
  sensitive   = true
  value       = module.this.provider_credentials
}
