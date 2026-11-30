terraform {
  required_version = ">= 1.2"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.69.1, < 7.0.0"
    }
  }
}

# Asymmetric KMS keys that sign OAuth2 id_tokens and SSO client assertions.
#
# One key per generation: KMS rotates symmetric encryption keys only, so
# rotating this one means publishing another and moving the pointer. See
# ADR-0010 and https://linear.app/polarsh/document/rotate-the-jwks-signing-key-d6aa154dd9a3

variable "environment" {
  description = "Workload environment this runs in."
  type        = string

  validation {
    condition     = contains(["production", "sandbox", "test"], var.environment)
    error_message = "Must be \"production\", \"sandbox\" or \"test\"."
  }
}

variable "role_name" {
  description = "IAM role the app runs as, granted signing on this key."
  type        = string
}

variable "generations" {
  description = "KMS key spec and signing permission by generation. All generations are published."
  type = map(object({
    key_spec = string
    can_sign = bool
  }))
}

variable "current_generation" {
  description = "Generation that signs now. Must have signing permission."
  type        = string
}

variable "oidc_rsa_generation" {
  description = "Preferred RSA generation for OIDC ID tokens."
  type        = string
  default     = null
}

# No prevent_destroy: retiring a generation has to destroy its key.
# deletion_window_in_days is the guard — KMS schedules deletion 30 days out.
resource "aws_kms_key" "signing" {
  for_each = var.generations

  description              = "JWKS signing key ${each.key} for polar-${var.environment}"
  key_usage                = "SIGN_VERIFY"
  customer_master_key_spec = each.value.key_spec
  deletion_window_in_days  = 30
}

resource "aws_kms_alias" "signing" {
  name          = "alias/polar-${var.environment}-jwks"
  target_key_id = aws_kms_key.signing[var.current_generation].key_id
}

locals {
  signing_key_arns = [
    for generation, key in var.generations : aws_kms_key.signing[generation].arn if key.can_sign
  ]
}

data "aws_iam_policy_document" "signing" {
  statement {
    sid       = "Sign"
    actions   = ["kms:Sign"]
    resources = local.signing_key_arns
  }

  statement {
    sid       = "Publish"
    actions   = ["kms:GetPublicKey"]
    resources = [for key in aws_kms_key.signing : key.arn]
  }
}

resource "aws_iam_role_policy" "signing" {
  name   = "polar-${var.environment}-jwks-signing"
  role   = var.role_name
  policy = data.aws_iam_policy_document.signing.json

  lifecycle {
    precondition {
      condition     = var.generations[var.current_generation].can_sign
      error_message = "The current signing generation must have can_sign enabled."
    }
  }
}

output "current_key_arn" {
  description = "ARN of the generation that signs now. Passed to the app as POLAR_AWS_JWKS_KMS_KEY_ID."
  value       = aws_kms_key.signing[var.current_generation].arn
}

output "published_key_arns" {
  description = "ARNs of every generation, the current one included. Passed to the app as POLAR_AWS_JWKS_KMS_PUBLISHED_KEY_IDS."
  value       = [for key in aws_kms_key.signing : key.arn]
}

output "signing_key_arns" {
  description = "ARNs of published generations that are allowed to sign, in OIDC preference order."
  value = distinct(concat(
    var.oidc_rsa_generation == null ? [] : [aws_kms_key.signing[var.oidc_rsa_generation].arn],
    [aws_kms_key.signing[var.current_generation].arn],
    local.signing_key_arns,
  ))

  precondition {
    condition = var.oidc_rsa_generation == null ? true : (
      var.generations[var.oidc_rsa_generation].can_sign &&
      startswith(var.generations[var.oidc_rsa_generation].key_spec, "RSA_")
    )
    error_message = "The preferred OIDC RSA generation must be an RSA key with can_sign enabled."
  }
}
