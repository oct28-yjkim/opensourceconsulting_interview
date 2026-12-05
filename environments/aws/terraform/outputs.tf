output "lab" {
  description = "Non-secret inputs for Kubespray inventory and application configuration."
  value = {
    project = var.project
    region  = var.region
    ami_id  = local.ami_id
    nodes = { for name, node in aws_instance.node : name => {
      instance_id = node.id
      private_ip  = node.private_ip
      public_ip   = contains(["worker1", "bastion"], name) ? aws_eip.fixed[name].public_ip : node.public_ip
    } }
    volume_sizes = { for name, volume in aws_ebs_volume.data : name => volume.size }
    volumes      = { for name, volume in aws_ebs_volume.data : name => volume.id }
  }
}
