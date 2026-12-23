terraform {
  backend "s3" {
    bucket       = "polar-tfstate-test"
    key          = "db/terraform.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.69.1, < 7.0.0"
    }

    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.13"
    }

    planetscale = {
      source  = "planetscale/planetscale"
      version = "~> 1.16"
    }
  }

  required_version = ">= 1.11"
}
