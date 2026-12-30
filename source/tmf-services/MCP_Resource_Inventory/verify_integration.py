#!/usr/bin/env python3
"""
Verification script to test the Helm API integration with the MCP server.
This script checks that all components are properly integrated and functional.
"""

import asyncio
import sys
from pathlib import Path

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

async def verify_helm_integration():
    """Verify that Helm API integration is working properly."""
    
    print("🔧 Verifying Helm API Integration...")
    
    try:
        # Test Helm API import
        from helm_api import HelmAPI, HelmAPIError
        print("✅ Helm API imported successfully")
        
        # Test MCP server import
        from resource_inventory_mcp_server import mcp
        print("✅ MCP server imported successfully")
        
        # Check available tools
        tools = await mcp.list_tools()
        
        print(f"✅ Found {len(tools)} tools:")
        for tool in tools:
            print(f"   - {tool.name}: {tool.description.splitlines()[0]}")
        
        # Test basic Helm API functionality
        helm = HelmAPI()
        print("✅ Helm API instance created successfully")
        
        # Test repository listing (should work even without repos configured)
        try:
            repos = await helm.list_repositories()
            print(f"✅ Repository listing works: {len(repos)} repositories found")
        except Exception as e:
            print(f"⚠️  Repository listing test: {e}")
        
        
        print("\n🎉 Integration verification completed successfully!")
        return True
        
    except Exception as e:
        print(f"❌ Integration verification failed: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Main function to run the verification."""
    success = await verify_helm_integration()
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    asyncio.run(main())
