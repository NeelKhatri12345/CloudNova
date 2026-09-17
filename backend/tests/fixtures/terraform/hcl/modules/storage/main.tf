resource "aws_ebs_volume" "database" {
  availability_zone = "us-east-1a"
  size              = 100
  type              = "gp2"
  encrypted         = true
}
