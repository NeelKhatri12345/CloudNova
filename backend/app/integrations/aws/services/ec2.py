"""
AWS EC2 service integration.
"""
from typing import Dict, List, Optional

from app.integrations.aws.services.base import BaseAWSService


class EC2Service(BaseAWSService):
    """AWS EC2 service integration."""

    def describe_regions(self, region_names: Optional[List[str]] = None) -> List[Dict[str, str]]:
        """
        Describe available AWS regions.
        
        Args:
            region_names: Optional list of specific regions to describe
            
        Returns:
            List of region information dicts
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("ec2")
            
            params = {}
            if region_names:
                params["RegionNames"] = region_names
            
            response = client.describe_regions(**params)
            
            return [
                {
                    "region_name": region["RegionName"],
                    "endpoint": region["Endpoint"],
                    "opt_in_status": region.get("OptInStatus", ""),
                }
                for region in response.get("Regions", [])
            ]

        return self._execute_with_error_handling(
            _operation,
            service="ec2",
            operation="describe_regions",
            default_message="Failed to describe regions",
        )

    def describe_instances(
        self,
        instance_ids: Optional[List[str]] = None,
        filters: Optional[List[Dict[str, List[str]]]] = None,
        region_name: Optional[str] = None,
    ) -> List[Dict[str, any]]:
        """
        Describe EC2 instances.
        
        Args:
            instance_ids: Optional list of specific instance IDs
            filters: Optional filters for the query
            region_name: Optional region override
            
        Returns:
            List of instance information dicts
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("ec2", region_name=region_name)
            
            params = {}
            if instance_ids:
                params["InstanceIds"] = instance_ids
            if filters:
                params["Filters"] = filters
            
            response = client.describe_instances(**params)
            
            instances = []
            for reservation in response.get("Reservations", []):
                for instance in reservation.get("Instances", []):
                    instances.append({
                        "instance_id": instance.get("InstanceId", ""),
                        "instance_type": instance.get("InstanceType", ""),
                        "state": instance.get("State", {}).get("Name", ""),
                        "launch_time": instance.get("LaunchTime", "").isoformat() if instance.get("LaunchTime") else "",
                        "availability_zone": instance.get("Placement", {}).get("AvailabilityZone", ""),
                        "private_ip": instance.get("PrivateIpAddress", ""),
                        "public_ip": instance.get("PublicIpAddress", ""),
                        "tags": {
                            tag.get("Key", ""): tag.get("Value", "")
                            for tag in instance.get("Tags", [])
                        },
                    })
            
            return instances

        return self._execute_with_error_handling(
            _operation,
            service="ec2",
            operation="describe_instances",
            default_message="Failed to describe instances",
        )

    def describe_vpcs(
        self,
        vpc_ids: Optional[List[str]] = None,
        filters: Optional[List[Dict[str, List[str]]]] = None,
        region_name: Optional[str] = None,
    ) -> List[Dict[str, any]]:
        """
        Describe VPCs.
        
        Args:
            vpc_ids: Optional list of specific VPC IDs
            filters: Optional filters for the query
            region_name: Optional region override
            
        Returns:
            List of VPC information dicts
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("ec2", region_name=region_name)
            
            params = {}
            if vpc_ids:
                params["VpcIds"] = vpc_ids
            if filters:
                params["Filters"] = filters
            
            response = client.describe_vpcs(**params)
            
            return [
                {
                    "vpc_id": vpc.get("VpcId", ""),
                    "state": vpc.get("State", ""),
                    "cidr_block": vpc.get("CidrBlock", ""),
                    "is_default": vpc.get("IsDefault", False),
                    "tags": {
                        tag.get("Key", ""): tag.get("Value", "")
                        for tag in vpc.get("Tags", [])
                    },
                }
                for vpc in response.get("Vpcs", [])
            ]

        return self._execute_with_error_handling(
            _operation,
            service="ec2",
            operation="describe_vpcs",
            default_message="Failed to describe VPCs",
        )

    def get_account_attributes(self, region_name: Optional[str] = None) -> Dict[str, str]:
        """
        Get account-level attributes.
        
        Args:
            region_name: Optional region override
            
        Returns:
            Dict with account attributes
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("ec2", region_name=region_name)
            
            response = client.describe_account_attributes()
            
            attributes = {}
            for attribute in response.get("AccountAttributes", []):
                attr_name = attribute.get("AttributeName", "")
                attr_values = [
                    value.get("AttributeValue", "")
                    for value in attribute.get("AttributeValues", [])
                ]
                attributes[attr_name] = ",".join(attr_values) if attr_values else ""
            
            return attributes

        return self._execute_with_error_handling(
            _operation,
            service="ec2",
            operation="describe_account_attributes",
            default_message="Failed to get account attributes",
        )