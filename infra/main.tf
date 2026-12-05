locals {
  nodes = {
    bastion = { instance_type = "t4g.small", private_ip = "10.42.10.5", role = "bastion" }
    cp1     = { instance_type = "t4g.medium", private_ip = "10.42.10.10", role = "control-plane" }
    worker1 = { instance_type = "t4g.large", private_ip = "10.42.10.11", role = "storage-edge" }
    worker2 = { instance_type = "t4g.large", private_ip = "10.42.10.12", role = "application" }
  }
  ami_id = var.ami_id != null ? var.ami_id : data.aws_ami.ubuntu[0].id
}

data "aws_ami" "ubuntu" {
  count       = var.ami_id == null ? 1 : 0
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-arm64-server-*"]
  }
  filter {
    name   = "architecture"
    values = ["arm64"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

resource "aws_vpc" "lab" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.project }
}

resource "aws_subnet" "lab" {
  vpc_id                  = aws_vpc.lab.id
  cidr_block              = "10.42.10.0/24"
  availability_zone       = var.availability_zone
  map_public_ip_on_launch = true
  tags                    = { Name = "${var.project}-public" }
}

resource "aws_internet_gateway" "lab" {
  vpc_id = aws_vpc.lab.id
  tags   = { Name = var.project }
}

resource "aws_route_table" "lab" {
  vpc_id = aws_vpc.lab.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.lab.id
  }
  tags = { Name = var.project }
}

resource "aws_route_table_association" "lab" {
  subnet_id      = aws_subnet.lab.id
  route_table_id = aws_route_table.lab.id
}

resource "aws_security_group" "bastion" {
  name_prefix = "${var.project}-bastion-"
  description = "SSH from the management PC only"
  vpc_id      = aws_vpc.lab.id
}

resource "aws_security_group" "cluster" {
  name_prefix = "${var.project}-cluster-"
  description = "Kubernetes members communicate over their private addresses"
  vpc_id      = aws_vpc.lab.id
}

resource "aws_security_group" "edge" {
  name_prefix = "${var.project}-edge-"
  description = "Public HTTPS and ACME HTTP-01 on worker1"
  vpc_id      = aws_vpc.lab.id
}

resource "aws_vpc_security_group_ingress_rule" "bastion_ssh" {
  security_group_id = aws_security_group.bastion.id
  cidr_ipv4         = var.admin_cidr
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "cluster_internal" {
  security_group_id            = aws_security_group.cluster.id
  referenced_security_group_id = aws_security_group.cluster.id
  ip_protocol                  = "-1"
}

resource "aws_vpc_security_group_ingress_rule" "bastion_to_cluster" {
  for_each                     = toset(["22", "6443"])
  security_group_id            = aws_security_group.cluster.id
  referenced_security_group_id = aws_security_group.bastion.id
  from_port                    = tonumber(each.value)
  to_port                      = tonumber(each.value)
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "public_web" {
  for_each          = toset(["80", "443"])
  security_group_id = aws_security_group.edge.id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = tonumber(each.value)
  to_port           = tonumber(each.value)
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "internet" {
  for_each          = { bastion = aws_security_group.bastion.id, cluster = aws_security_group.cluster.id }
  security_group_id = each.value
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_key_pair" "lab" {
  key_name_prefix = "${var.project}-"
  public_key      = trimspace(var.ssh_public_key)
}

resource "aws_instance" "node" {
  for_each                    = local.nodes
  ami                         = local.ami_id
  instance_type               = each.value.instance_type
  subnet_id                   = aws_subnet.lab.id
  private_ip                  = each.value.private_ip
  associate_public_ip_address = true
  key_name                    = aws_key_pair.lab.key_name
  vpc_security_group_ids = each.key == "bastion" ? [aws_security_group.bastion.id] : concat(
    [aws_security_group.cluster.id], each.key == "worker1" ? [aws_security_group.edge.id] : []
  )
  user_data = "#cloud-config\nhostname: ${each.key}\npreserve_hostname: false\nmanage_etc_hosts: true\n"
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true
    delete_on_termination = true
  }
  credit_specification { cpu_credits = "standard" }
  tags       = { Name = "${var.project}-${each.key}", Role = each.value.role }
  depends_on = [aws_route_table_association.lab]
}

resource "aws_eip" "fixed" {
  for_each   = toset(["bastion", "worker1"])
  domain     = "vpc"
  instance   = aws_instance.node[each.key].id
  tags       = { Name = "${var.project}-${each.key}" }
  depends_on = [aws_internet_gateway.lab]
}

resource "aws_ebs_volume" "data" {
  for_each = {
    ceph = { size = 20, node = "worker1" }
  }
  availability_zone = var.availability_zone
  type              = "gp3"
  size              = each.value.size
  encrypted         = true
  tags              = { Name = "${var.project}-${each.key}", Node = each.value.node }
  lifecycle { prevent_destroy = true }
}

resource "aws_volume_attachment" "data" {
  for_each     = { ceph = "worker1" }
  device_name  = "/dev/sdf"
  volume_id    = aws_ebs_volume.data[each.key].id
  instance_id  = aws_instance.node[each.value].id
  force_detach = false
}
