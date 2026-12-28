provider "aws" {
  region = "us-east-2"
}

provider "render" {
  api_key  = module.stack_vars.provider_credentials.render_api_key
  owner_id = "tea-ch0f74hjvhtkjjvvhnr0"
}
