resource "aws_ebs_volume" "already_gp3" {
  availability_zone = "us-east-1a"
  size              = 20
  type              = "gp3"
}
