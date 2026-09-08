#!/usr/bin/env python3
"""
Configuration Manager CLI

Utility for managing CloudNova configuration across different environments.
"""
import argparse
import os
import sys
from pathlib import Path

# Add app to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import get_settings, generate_secret_key
from app.core.config_validator import (
    validate_environment_config,
    check_required_env_vars,
    generate_example_env,
    compare_configs,
    print_config_summary,
    validate_production_config,
    ConfigurationError,
    mask_sensitive_values,
    load_config_from_file
)


def cmd_validate(args):
    """Validate current configuration"""
    print("🔍 Validating Configuration...")
    
    try:
        settings = validate_environment_config()
        print_config_summary(settings)
        
        # Check required environment variables
        env_vars = check_required_env_vars()
        missing_vars = [var for var, present in env_vars.items() if not present]
        
        if missing_vars:
            print(f"⚠️  Missing required environment variables: {', '.join(missing_vars)}")
            return False
        
        # Production-specific validation
        if settings.ENVIRONMENT == "production":
            issues = validate_production_config(settings)
            if issues:
                print("🚨 Production Configuration Issues:")
                for issue in issues:
                    print(f"   - {issue}")
                return False
        
        print("✅ Configuration is valid!")
        return True
        
    except ConfigurationError as e:
        print(f"❌ Configuration validation failed: {e}")
        return False


def cmd_generate_key(args):
    """Generate a new secret key"""
    key = generate_secret_key()
    print("🔑 Generated Secret Key:")
    print(key)
    
    if args.output:
        with open(args.output, 'w') as f:
            f.write(f"SECRET_KEY={key}\n")
        print(f"📝 Secret key saved to: {args.output}")


def cmd_generate_env(args):
    """Generate example .env file"""
    content = generate_example_env()
    
    if args.output:
        with open(args.output, 'w') as f:
            f.write(content)
        print(f"📝 Example .env file generated: {args.output}")
    else:
        print("📝 Example .env file content:")
        print(content)


def cmd_compare(args):
    """Compare configurations between environments"""
    print(f"🔍 Comparing {args.env1} vs {args.env2} configurations...")
    
    differences = compare_configs(args.env1, args.env2)
    
    if not differences:
        print("✅ No configuration differences found")
        return
    
    print(f"\n📊 Configuration Differences ({len(differences)} found):")
    print(f"{'Key':<30} {'':>15} {args.env1:<20} {args.env2:<20}")
    print("-" * 85)
    
    for key, values in differences.items():
        val1 = values.get(args.env1, "Not set")
        val2 = values.get(args.env2, "Not set")
        
        # Mask sensitive values
        if any(sensitive in key.lower() for sensitive in ["key", "password", "secret", "url"]):
            val1 = "***" if val1 and val1 != "Not set" else val1
            val2 = "***" if val2 and val2 != "Not set" else val2
        
        print(f"{key:<30} {'':>15} {val1:<20} {val2:<20}")


def cmd_show(args):
    """Show current configuration"""
    try:
        settings = get_settings()
        print_config_summary(settings)
        
        if args.verbose:
            print("📋 Detailed Configuration:")
            
            # Get all settings as dict
            config_dict = settings.dict()
            
            # Mask sensitive values
            masked_config = mask_sensitive_values(config_dict)
            
            for key, value in sorted(masked_config.items()):
                if isinstance(value, list):
                    value = ", ".join(str(v) for v in value)
                print(f"   {key}: {value}")
        
    except Exception as e:
        print(f"❌ Error loading configuration: {e}")
        return False


def cmd_check_env(args):
    """Check environment variables"""
    print("🔍 Checking Environment Variables...")
    
    env_vars = check_required_env_vars()
    
    print(f"\n📊 Required Variables Status:")
    for var, present in env_vars.items():
        status = "✅ Set" if present else "❌ Missing"
        print(f"   {var}: {status}")
    
    missing_count = sum(1 for present in env_vars.values() if not present)
    
    if missing_count == 0:
        print("\n✅ All required environment variables are set!")
        return True
    else:
        print(f"\n⚠️  {missing_count} required environment variable(s) missing")
        print("\nTo fix this:")
        print("1. Copy .env.example to .env")
        print("2. Update the missing variables in .env")
        return False


def cmd_load_env(args):
    """Load and display environment file"""
    if not os.path.exists(args.file):
        print(f"❌ Environment file not found: {args.file}")
        return False
    
    print(f"📄 Loading environment file: {args.file}")
    
    config = load_config_from_file(args.file)
    
    if not config:
        print("❌ No configuration loaded")
        return False
    
    print(f"\n📊 Configuration loaded ({len(config)} variables):")
    
    # Mask sensitive values
    masked_config = mask_sensitive_values(config)
    
    for key, value in sorted(masked_config.items()):
        print(f"   {key}: {value}")
    
    return True


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        description="CloudNova Configuration Manager",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python config_manager.py validate                    # Validate current config
  python config_manager.py generate-key               # Generate secret key
  python config_manager.py generate-env -o .env       # Create .env file
  python config_manager.py compare development production
  python config_manager.py show --verbose             # Show detailed config
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Validate command
    validate_parser = subparsers.add_parser('validate', help='Validate configuration')
    validate_parser.set_defaults(func=cmd_validate)
    
    # Generate key command
    key_parser = subparsers.add_parser('generate-key', help='Generate secret key')
    key_parser.add_argument('-o', '--output', help='Output file for secret key')
    key_parser.set_defaults(func=cmd_generate_key)
    
    # Generate env command
    env_parser = subparsers.add_parser('generate-env', help='Generate example .env file')
    env_parser.add_argument('-o', '--output', default='.env.example', help='Output file')
    env_parser.set_defaults(func=cmd_generate_env)
    
    # Compare command
    compare_parser = subparsers.add_parser('compare', help='Compare configurations')
    compare_parser.add_argument('env1', help='First environment')
    compare_parser.add_argument('env2', help='Second environment')
    compare_parser.set_defaults(func=cmd_compare)
    
    # Show command
    show_parser = subparsers.add_parser('show', help='Show current configuration')
    show_parser.add_argument('-v', '--verbose', action='store_true', help='Show detailed config')
    show_parser.set_defaults(func=cmd_show)
    
    # Check env command
    check_parser = subparsers.add_parser('check-env', help='Check environment variables')
    check_parser.set_defaults(func=cmd_check_env)
    
    # Load env command
    load_parser = subparsers.add_parser('load-env', help='Load environment file')
    load_parser.add_argument('file', help='Environment file to load')
    load_parser.set_defaults(func=cmd_load_env)
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    try:
        success = args.func(args)
        if success is False:
            sys.exit(1)
    except KeyboardInterrupt:
        print("\n🛑 Interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()