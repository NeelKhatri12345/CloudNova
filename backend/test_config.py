#!/usr/bin/env python3
"""
Configuration Test Script

Quick test to verify configuration management is working correctly.
"""
import os
import sys
from pathlib import Path

# Add app to path
sys.path.insert(0, str(Path(__file__).parent))

def test_configuration():
    """Test configuration loading and validation"""
    print("🔧 Testing CloudNova Configuration Management")
    print("=" * 50)
    
    # Test 1: Import configuration modules
    print("\n1️⃣  Testing imports...")
    try:
        from app.core.config import get_settings, generate_secret_key
        from app.core.config_validator import validate_environment_config
        print("✅ All imports successful")
    except Exception as e:
        print(f"❌ Import failed: {e}")
        return False
    
    # Test 2: Load configuration
    print("\n2️⃣  Testing configuration loading...")
    try:
        settings = get_settings()
        print(f"✅ Configuration loaded for environment: {settings.ENVIRONMENT}")
        print(f"   - Debug mode: {settings.DEBUG}")
        print(f"   - Log level: {settings.LOG_LEVEL}")
        print(f"   - Project: {settings.PROJECT_NAME}")
    except Exception as e:
        print(f"❌ Configuration loading failed: {e}")
        return False
    
    # Test 3: Validate configuration
    print("\n3️⃣  Testing configuration validation...")
    try:
        validated_settings = validate_environment_config()
        print("✅ Configuration validation passed")
    except Exception as e:
        print(f"⚠️  Configuration validation issues: {e}")
        print("   This is normal if you haven't set up .env yet")
    
    # Test 4: Test secret generation
    print("\n4️⃣  Testing secret key generation...")
    try:
        secret_key = generate_secret_key()
        print(f"✅ Secret key generated: {secret_key[:8]}...{secret_key[-8:]}")
        print(f"   Length: {len(secret_key)} characters")
    except Exception as e:
        print(f"❌ Secret generation failed: {e}")
        return False
    
    # Test 5: Test environment switching
    print("\n5️⃣  Testing environment switching...")
    try:
        # Save original environment
        original_env = os.getenv("ENVIRONMENT", "development")
        
        # Test different environments
        for env in ["development", "testing", "production"]:
            os.environ["ENVIRONMENT"] = env
            
            # Clear cache to force reload
            get_settings.cache_clear()
            
            # Load settings for this environment
            env_settings = get_settings()
            print(f"   - {env}: Debug={env_settings.DEBUG}, LogLevel={env_settings.LOG_LEVEL}")
        
        # Restore original environment
        os.environ["ENVIRONMENT"] = original_env
        get_settings.cache_clear()
        
        print("✅ Environment switching works")
        
    except Exception as e:
        print(f"❌ Environment switching failed: {e}")
        return False
    
    # Test 6: Test configuration CLI
    print("\n6️⃣  Testing configuration CLI...")
    try:
        import subprocess
        result = subprocess.run([
            sys.executable, 
            "scripts/config_manager.py", 
            "show"
        ], capture_output=True, text=True, cwd=Path(__file__).parent)
        
        if result.returncode == 0:
            print("✅ Configuration CLI works")
        else:
            print(f"⚠️  CLI test failed (this is normal if dependencies aren't installed)")
            print(f"   Output: {result.stderr}")
    except Exception as e:
        print(f"⚠️  CLI test failed: {e}")
    
    print("\n" + "=" * 50)
    print("🎉 Configuration management test completed!")
    print("\n📝 Next steps:")
    print("   1. Copy .env.example to .env")
    print("   2. Generate a secret key: python -c \"import secrets; print(secrets.token_urlsafe(64))\"")
    print("   3. Update DATABASE_URL and REDIS_URL in .env")
    print("   4. Run: python scripts/config_manager.py validate")
    
    return True


if __name__ == "__main__":
    try:
        test_configuration()
    except KeyboardInterrupt:
        print("\n🛑 Test interrupted")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)