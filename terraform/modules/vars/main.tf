locals {
  types = merge(
    { for name in var.secret : name => "SecureString" },
    { for name in var.plain : name => "String" },
  )
}

# The value is set outside Terraform.
resource "aws_ssm_parameter" "this" {
  for_each = local.types

  name  = "${var.path}/${each.key}"
  type  = each.value
  value = "unset"

  lifecycle {
    ignore_changes = [value]
  }
}

# The value is set outside Terraform and never recorded in the state.
resource "aws_ssm_parameter" "provider_credentials" {
  for_each = var.provider_credentials

  name             = "${var.path}/providers/${each.key}"
  type             = "SecureString"
  value_wo         = "unset"
  value_wo_version = 1
}

ephemeral "aws_ssm_parameter" "provider_credentials" {
  for_each = aws_ssm_parameter.provider_credentials

  arn = each.value.arn
}
