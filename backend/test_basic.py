#!/usr/bin/env python3
"""
Basic test for AWS account connection schema validation.
"""
import sys
from pathlib import Path

# Add the backend directory to Python path
backend_dir = Path(__file__).parent
sys.path.insert(0, str(backend_dir))

from app.schemas.aws_account import AWSAccountConnect


def test_schema_validation():
    """Test schema validation."""
    print("Testing schema validation...")
    
    # Test valid role ARN
    try:
        valid_data = AWSAccountConnect(
            role_arn="arn:aws:iam::123456789012:role/TestRole",
            region="us-east-1"
        )
        print("PASS - Valid schema test passed")
        print(f"  Role ARN: {valid_data.role_arn}")
        print(f"  Region: {valid_data.region}")
    except Exception as exc:
        print(f"FAIL - Valid schema test failed: {exc}")
        return False
    
    # Test invalid role ARN
    try:
        invalid_data = AWSAccountConnect(
            role_arn="invalid-arn",
            region="us-east-1"
        )
        print("FAIL - Invalid schema test should have failed but didn't")
        return False
    except Exception as exc:
        print(f"PASS - Invalid schema correctly rejected: {type(exc).__name__}")
    
    # Test default region
    try:
        default_region = AWSAccountConnect(
            role_arn="arn:aws:iam::123456789012:role/TestRole"
        )
        print(f"PASS - Default region test passed: {default_region.region}")
    except Exception as exc:
        print(f"FAIL - Default region test failed: {exc}")
        return False
    
    return True


def main():
    """Run schema tests."""
    print("Starting AWS account connection schema tests...\n")
    
    schema_ok = test_schema_validation()
    
    print(f"\nTest Results:")
    print(f"  Schema validation: {'PASS' if schema_ok else 'FAIL'}")
    
    if schema_ok:
        print("\nAll tests passed!")
        return 0
    else:
        print("\nSome tests failed!")
        return 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nTest interrupted by user")
        sys.exit(1)
    except Exception as exc:
        print(f"\nTest crashed: {exc}")
        sys.exit(1)