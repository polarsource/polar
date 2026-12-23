locals {
  test_enabled = true
}

module "tfstate" {
  source = "../../modules/tfstate"

  bucket = "polar-tfstate-test"
}

module "stack_vars" {
  source = "../../modules/stack_vars"

  environment = "test"
  root        = "base"
}

module "stack" {
  count  = local.test_enabled ? 1 : 0
  source = "../../modules/stack/base"

  name                                = "test"
  secret_recovery_window_in_days      = 0
  vpc_secondary_cidr_block            = "10.22.0.0/16"
  vpc_primary_private_subnets_enabled = false

  # Variables read from Parameter Store
  ec2_tailscale_oauth_client_secret = module.stack_vars.values.ec2_tailscale_oauth_client_secret
  ghcr_auth_token                   = module.stack_vars.values.ghcr_auth_token
  ghcr_username                     = module.stack_vars.values.ghcr_username
  tailscale_version                 = module.stack_vars.values.tailscale_version
}
