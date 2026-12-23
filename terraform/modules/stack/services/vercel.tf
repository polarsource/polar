# =============================================================================
# Vercel frontend
# =============================================================================

module "vercel" {
  source = "../../vercel"

  name     = var.vercel.name
  git_repo = "polarsource/polar"

  preview_deployments_disabled = var.vercel.preview_deployments_disabled
  resource_config              = var.vercel.resource_config

  domains = var.vercel.domains

  config = {
    next_public_api_url                             = "https://${var.api_host}"
    next_public_backoffice_url                      = "https://${var.private_backoffice_hostname}"
    next_public_posthog_token                       = var.next_public_posthog_token
    next_public_apple_domain_association            = var.next_public_apple_domain_association
    next_public_checkout_embed_script_src           = "https://cdn.jsdelivr.net/npm/@polar-sh/checkout@0.1/dist/embed.global.js"
    next_public_stripe_payment_method_configuration = var.next_public_stripe_payment_method_configuration
    s3_public_images_bucket_protocol                = "https"
    s3_public_images_bucket_hostname                = "${var.aws_s3_config.files_public_bucket_name}.s3.amazonaws.com"
    s3_public_images_bucket_port                    = null
    s3_public_images_bucket_pathname                = "/product_media/**"
    s3_upload_origins                               = var.vercel.s3_upload_origins
    polar_checkout_embed_script_allowed_origins     = var.vercel.checkout_embed_script_allowed_origins
    enable_experimental_corepack                    = "1"
  }

  secrets = {
    pydantic_ai_gateway_api_key = var.vercel_pydantic_ai_gateway_api_key
    mintlify_assistant_api_key  = var.mintlify_assistant_api_key
    gram_api_key                = var.gram_api_key
  }

  environment_variables = var.vercel_environment_variables
}

