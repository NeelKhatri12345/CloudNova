resource "aws_ebs_volume" "io1_vol" {
  availability_zone = "us-east-1a"
  size              = 20
  type              = "io1"
  iops              = 100
}
