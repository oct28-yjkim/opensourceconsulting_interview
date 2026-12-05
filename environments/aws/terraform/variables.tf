variable "project" {
  type    = string
  default = "interview-lab"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.project))
    error_message = "Use a lowercase project name of 3-25 characters."
  }
}

variable "region" {
  type    = string
  default = "ap-northeast-2"
}

variable "availability_zone" {
  type    = string
  default = "ap-northeast-2a"
}

variable "aws_profile" {
  type    = string
  default = null
}

variable "aws_account_id" {
  description = "Expected AWS account; refuse deployments to any other account."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Provide the verified 12-digit AWS account ID."
  }
}

variable "admin_cidr" {
  description = "Management PC public IPv4 /32, permitted to reach bastion SSH."
  type        = string
  validation {
    condition     = can(cidrnetmask(var.admin_cidr)) && endswith(var.admin_cidr, "/32")
    error_message = "admin_cidr must be a single IPv4 address with /32."
  }
}

variable "ssh_public_key" {
  type        = string
  description = "Public key only. Never put an SSH private key in Terraform."
  validation {
    condition     = can(regex("^ssh-(ed25519|rsa) ", var.ssh_public_key))
    error_message = "Provide an OpenSSH public key."
  }
}

variable "ami_id" {
  description = "Optional pinned Ubuntu 24.04 ARM64 AMI. Resolve and record before apply."
  type        = string
  default     = null
}

variable "expires_on" {
  description = "Expected teardown date. This tag does not delete resources automatically."
  type        = string
  validation {
    condition     = can(regex("^20[0-9]{2}-[0-9]{2}-[0-9]{2}$", var.expires_on))
    error_message = "Set the planned teardown date in YYYY-MM-DD format."
  }
}
