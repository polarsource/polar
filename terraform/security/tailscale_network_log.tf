resource "aws_s3_bucket" "tailscale_network_log" {
  provider = aws.us_east_2

  bucket = "polar-sh-tailscale-network-log"
}

resource "aws_s3_bucket_versioning" "tailscale_network_log" {
  provider = aws.us_east_2

  bucket = aws_s3_bucket.tailscale_network_log.id

  versioning_configuration {
    status = "Enabled"
  }
}

data "aws_iam_policy_document" "tailscale_network_log_bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.tailscale_network_log.arn,
      "${aws_s3_bucket.tailscale_network_log.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "tailscale_network_log" {
  provider = aws.us_east_2

  bucket = aws_s3_bucket.tailscale_network_log.id
  policy = data.aws_iam_policy_document.tailscale_network_log_bucket.json
}

data "aws_iam_policy_document" "tailscale_network_log_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = [var.tailscale_log_streaming_account]
    }

    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [var.tailscale_log_streaming_external_id]
    }
  }
}

data "aws_iam_policy" "permission_boundary" {
  name = "PolarPermissionBoundary"
}

resource "aws_iam_role" "tailscale_network_log" {
  name                 = "tailscale-network-log"
  assume_role_policy   = data.aws_iam_policy_document.tailscale_network_log_assume.json
  permissions_boundary = data.aws_iam_policy.permission_boundary.arn
}

output "tailscale_network_log_role_arn" {
  value = aws_iam_role.tailscale_network_log.arn
}

data "aws_iam_policy_document" "tailscale_network_log" {
  statement {
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.tailscale_network_log.arn}/*"]
  }
}

resource "aws_iam_role_policy" "tailscale_network_log" {
  name   = "tailscale-network-log"
  role   = aws_iam_role.tailscale_network_log.id
  policy = data.aws_iam_policy_document.tailscale_network_log.json
}
