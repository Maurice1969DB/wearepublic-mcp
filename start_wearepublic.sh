#!/bin/bash
# Wrapper script voor WeArePublic MCP Server
# Dit script helpt met debugging door alle output naar een log file te schrijven

# Pas dit aan naar je eigen pad
SCRIPT_DIR="/Users/maurice/PycharmProjects/WeArePublic"
LOG_FILE="$SCRIPT_DIR/mcp_server.log"

# Wissel naar de juiste directory
cd "$SCRIPT_DIR"

# Log de start tijd
echo "=== Starting WeArePublic MCP Server at $(date) ===" >> "$LOG_FILE" 2>&1

# Start de server en log alles
/usr/local/bin/python3 -u wearepublic_mcp.py 2>&1 | tee -a "$LOG_FILE"

# Log als het stopt
echo "=== Server stopped at $(date) ===" >> "$LOG_FILE" 2>&1
