terraform {
  backend "s3" {
    bucket       = "polar-tfstate-test"
    key          = "services/terraform.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.69.1, < 7.0.0"
    }

    render = {
      source  = "render-oss/render"
      version = "1.9.1"
    }

    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.13"
    }

    vercel = {
      source  = "vercel/vercel"
      version = "~> 5.3"
    }
  }

  required_version = ">= 1.11"
}
