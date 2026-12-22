provider "aws" {
  region = "us-east-2"
}

provider "render" {
  api_key  = module.stack_vars.provider_credentials.render_api_key
  owner_id = "tea-ch0f74hjvhtkjjvvhnr0"
}

provider "cloudflare" {
  api_token = module.stack_vars.provider_credentials.cloudflare_api_token
}

provider "vercel" {
  api_token = module.stack_vars.provider_credentials.vercel_api_token
  team      = "polar-sh"
}

provider "planetscale" {
  service_token    = module.stack_vars.provider_credentials.planetscale_service_token
  service_token_id = module.stack_vars.provider_credentials.planetscale_service_token_id
}
