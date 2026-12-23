provider "aws" {
  region = "us-east-2"
}

provider "cloudflare" {
  api_token = module.stack_vars.provider_credentials.cloudflare_api_token
}

provider "planetscale" {
  service_token    = module.stack_vars.provider_credentials.planetscale_service_token
  service_token_id = module.stack_vars.provider_credentials.planetscale_service_token_id
}
