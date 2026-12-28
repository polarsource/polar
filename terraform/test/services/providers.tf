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
