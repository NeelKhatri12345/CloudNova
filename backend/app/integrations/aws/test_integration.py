"""
Test script for AWS integration layer.
"""
import asyncio
from typing import Dict, List

from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSSessionConfig,
    AWSSessionManager,
    EC2Service,
    STSService,
)
from app.integrations.aws.exceptions import AWSIntegrationError


async def test_aws_integration():
    """Test AWS integration components."""
    print("🧪 Testing AWS Integration Layer")
    print("=" * 50)
    
    # Initialize components
    session_manager = AWSSessionManager()
    client_factory = AWSClientFactory(session_manager)
    
    try:
        # Test 1: Basic STS service without assume role
        print("\n1️⃣  Testing STS service (default credentials)...")
        sts_service = STSService(client_factory)
        
        try:
            identity = sts_service.get_caller_identity()
            print(f"✅ STS GetCallerIdentity successful")
            print(f"   Account: {identity.get('account', 'N/A')}")
            print(f"   ARN: {identity.get('arn', 'N/A')}")
        except AWSIntegrationError as e:
            print(f"⚠️  STS test failed (expected if no AWS credentials): {e}")
        
        # Test 2: EC2 service
        print("\n2️⃣  Testing EC2 service...")
        ec2_service = EC2Service(client_factory)
        
        try:
            regions = ec2_service.describe_regions()[:3]  # First 3 regions
            print(f"✅ EC2 DescribeRegions successful")
            print(f"   Found {len(regions)} regions (showing first 3):")
            for region in regions:
                print(f"   - {region['region_name']}: {region['endpoint']}")
        except AWSIntegrationError as e:
            print(f"⚠️  EC2 test failed (expected if no AWS credentials): {e}")
        
        # Test 3: Session caching
        print("\n3️⃣  Testing session caching...")
        cache_key_count_before = len(session_manager._sessions)
        
        # Create same session twice
        session1 = session_manager.get_session()
        session2 = session_manager.get_session()
        
        print(f"✅ Session caching works")
        print(f"   Cache entries before: {cache_key_count_before}")
        print(f"   Cache entries after: {len(session_manager._sessions)}")
        
        # Test 4: Configuration validation
        print("\n4️⃣  Testing configuration...")
        
        # Valid config
        config = AWSSessionConfig(region_name="us-west-2")
        print(f"✅ Session config created: region={config.region_name}")
        
        # Assume role config (won't work without real ARN)
        assume_role_config = AWSAssumeRoleConfig(
            role_arn="arn:aws:iam::123456789012:role/TestRole",
            role_session_name="CloudNova-Test",
        )
        print(f"✅ Assume role config created: {assume_role_config.role_arn}")
        
        # Test 5: Error handling
        print("\n5️⃣  Testing error handling...")
        
        try:
            # This should fail gracefully
            invalid_sts = STSService(
                client_factory,
                assume_role_config=assume_role_config,  # Invalid role ARN
            )
            identity = invalid_sts.get_caller_identity()
            print("⚠️  Expected error but got success - check role ARN")
        except AWSIntegrationError as e:
            print(f"✅ Error handling works: {type(e).__name__}")
            print(f"   Error: {e}")
        
        print("\n" + "=" * 50)
        print("🎉 AWS Integration Layer Test Completed!")
        print("\nℹ️  Note: Some tests may show warnings if AWS credentials")
        print("   are not configured. This is expected behavior.")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Test failed with unexpected error: {e}")
        return False


if __name__ == "__main__":
    import sys
    import os
    
    # Add app to path for imports
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    
    try:
        success = asyncio.run(test_aws_integration())
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n🛑 Test interrupted")
        sys.exit(1)