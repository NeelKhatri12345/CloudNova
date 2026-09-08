"""Optimization rule analyzers."""
from app.services.optimization.rules.ec2_idle import Ec2IdleRule
from app.services.optimization.rules.ebs_gp2_to_gp3 import EbsGp2ToGp3Rule
from app.services.optimization.rules.ebs_unattached import EbsUnattachedRule
from app.services.optimization.rules.s3_lifecycle import S3LifecycleRule

__all__ = [
    "Ec2IdleRule",
    "EbsUnattachedRule",
    "EbsGp2ToGp3Rule",
    "S3LifecycleRule",
]
