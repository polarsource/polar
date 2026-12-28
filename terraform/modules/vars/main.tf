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

data "aws_caller_identity" "current" {}

locals {
  account_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}"

  provider_credentials_readers = [
    "${local.account_arn}:role/aws-reserved/sso.amazonaws.com/*AWSReservedSSO_PolarAdmin*",
    "${local.account_arn}:role/OrganizationAccountAccessRole",
  ]
}

# The key policy is the only grant: IAM permissions alone give no access.
data "aws_iam_policy_document" "provider_credentials_key" {
  statement {
    sid       = "Admins"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["${local.account_arn}:root"]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:PrincipalArn"
      values   = local.provider_credentials_readers
    }
  }
}

resource "aws_kms_key" "provider_credentials" {
  count = length(var.provider_credentials) > 0 ? 1 : 0

  description         = "Encrypts the provider credentials under ${var.path}/providers."
  enable_key_rotation = true
  policy              = data.aws_iam_policy_document.provider_credentials_key.json
}

resource "aws_kms_alias" "provider_credentials" {
  count = length(var.provider_credentials) > 0 ? 1 : 0

  name          = "alias/${replace(trimprefix(var.path, "/"), "/", "-")}-providers"
  target_key_id = aws_kms_key.provider_credentials[0].key_id
}

# The value is set outside Terraform and never recorded in the state.
resource "aws_ssm_parameter" "provider_credentials" {
  for_each = var.provider_credentials

  name             = "${var.path}/providers/${each.key}"
  type             = "SecureString"
  key_id           = aws_kms_alias.provider_credentials[0].name
  value_wo         = "unset"
  value_wo_version = 1
}

ephemeral "aws_ssm_parameter" "provider_credentials" {
  for_each = aws_ssm_parameter.provider_credentials

  arn = each.value.arn
}
