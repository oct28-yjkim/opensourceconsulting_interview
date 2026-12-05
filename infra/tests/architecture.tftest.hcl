mock_provider "aws" {}

variables {
  aws_account_id = "123456789012"
  admin_cidr     = "203.0.113.10/32"
  ssh_public_key = "ssh-ed25519 AAAATESTONLY interview-lab-test"
  expires_on     = "2026-12-18"
  ami_id         = "ami-0123456789abcdef0"
}

run "four_node_lab" {
  command = plan
  assert {
    condition     = length(aws_instance.node) == 4 && length(aws_eip.fixed) == 2
    error_message = "Keep four EC2 instances and two static IPs within the cost model."
  }
  assert {
    condition     = alltrue([for node in aws_instance.node : node.credit_specification[0].cpu_credits == "standard"])
    error_message = "Unexpected Unlimited CPU credit billing."
  }
  assert {
    condition     = alltrue([for node in aws_instance.node : node.metadata_options[0].http_tokens == "required"])
    error_message = "EC2 metadata must require IMDSv2."
  }
  assert {
    condition     = sum([for node in aws_instance.node : node.root_block_device[0].volume_size]) + sum([for volume in aws_ebs_volume.data : volume.size]) == 100
    error_message = "The AWS cost estimate assumes exactly 100 GiB of gp3; PG uses Ceph."
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.bastion_ssh.cidr_ipv4 == var.admin_cidr && alltrue([for rule in aws_vpc_security_group_ingress_rule.public_web : contains([80, 443], rule.from_port)])
    error_message = "Management ports must not be exposed to the public internet."
  }
}

run "reject_open_ssh" {
  command = plan
  variables { admin_cidr = "0.0.0.0/0" }
  expect_failures = [var.admin_cidr]
}
