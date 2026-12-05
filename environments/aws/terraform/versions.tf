terraform {
  backend "local" {
    path = "../../../.local/aws/terraform.tfstate"
  }
  required_version = ">= 1.14.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.25.0"
    }
  }
}

provider "aws" {
  region              = var.region
  profile             = var.aws_profile
  allowed_account_ids = [var.aws_account_id]
  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "Terraform"
      Purpose   = "interview-lab"
      ExpiresOn = var.expires_on
    }
  }
}
