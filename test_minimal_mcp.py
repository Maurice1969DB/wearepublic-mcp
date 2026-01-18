#!/usr/bin/env python3
"""
Minimale test versie van de WeArePublic MCP Server
"""

import asyncio
import sys

print("=== Starting minimal MCP test ===", file=sys.stderr)

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
    print("✓ All imports successful", file=sys.stderr)
except ImportError as e:
    print(f"✗ Import failed: {e}", file=sys.stderr)
    sys.exit(1)

# Create server
print("Creating server...", file=sys.stderr)
app = Server("wearepublic-test")
print("✓ Server created", file=sys.stderr)


@app.list_tools()
async def list_tools() -> list[Tool]:
    """Lijst van beschikbare tools"""
    print("list_tools() called", file=sys.stderr)
    return [
        Tool(
            name="test_tool",
            description="Een test tool",
            inputSchema={
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "Een test bericht"
                    }
                }
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Tool call handler"""
    print(f"call_tool() called: {name}", file=sys.stderr)
    return [TextContent(
        type="text",
        text=f"Tool {name} called with: {arguments}"
    )]


async def main():
    """Start de server"""
    print("Starting main()...", file=sys.stderr)
    try:
        async with stdio_server() as (read_stream, write_stream):
            print("✓ stdio_server context entered", file=sys.stderr)
            print("Starting app.run()...", file=sys.stderr)
            await app.run(
                read_stream,
                write_stream,
                app.create_initialization_options()
            )
            print("app.run() completed", file=sys.stderr)
    except Exception as e:
        print(f"✗ Error in main(): {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        raise


if __name__ == "__main__":
    print("Starting asyncio.run()...", file=sys.stderr)
    try:
        asyncio.run(main())
        print("asyncio.run() completed", file=sys.stderr)
    except KeyboardInterrupt:
        print("Stopped by user", file=sys.stderr)
    except Exception as e:
        print(f"✗ Fatal error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
