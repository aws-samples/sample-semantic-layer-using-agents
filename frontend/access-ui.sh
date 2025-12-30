#!/bin/bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

# Access Semantic Layer UI via SSM Port Forwarding

set -e

AWS_PROFILE="${AWS_PROFILE:-oregon}"
INSTANCE_ID="i-08ed4d52b9e210776"
LOCAL_PORT="${LOCAL_PORT:-8080}"
REMOTE_PORT="80"

echo "╔════════════════════════════════════════╗"
echo "║  Semantic Layer UI - SSM Port Forward ║"
echo "╚════════════════════════════════════════╝"
echo ""
echo "AWS Profile: $AWS_PROFILE"
echo "Instance: $INSTANCE_ID"
echo "Local URL: http://localhost:$LOCAL_PORT"
echo ""

# Check if Session Manager plugin is installed
if ! command -v session-manager-plugin &> /dev/null; then
    echo "❌ Error: Session Manager plugin not found"
    echo ""
    echo "Please install it:"
    echo "  macOS:   brew install --cask session-manager-plugin"
    echo "  Other:   https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html"
    exit 1
fi

# Check if port is already in use
if lsof -Pi :$LOCAL_PORT -sTCP:LISTEN -t >/dev/null 2>&1 ; then
    echo "⚠️  Warning: Port $LOCAL_PORT is already in use"
    echo ""
    echo "Options:"
    echo "  1. Stop the process using port $LOCAL_PORT"
    echo "  2. Use a different port: LOCAL_PORT=8081 ./access-ui.sh"
    echo ""
    exit 1
fi

echo "🔌 Starting port forwarding..."
echo "📱 Opening browser in 3 seconds..."
echo ""
echo "Press Ctrl+C to stop"
echo "════════════════════════════════════════"
echo ""

# Open browser after a short delay
(sleep 3 && open "http://localhost:$LOCAL_PORT" 2>/dev/null || echo "Please open http://localhost:$LOCAL_PORT in your browser") &

# Start SSM port forwarding session
AWS_PROFILE=$AWS_PROFILE aws ssm start-session \
  --target $INSTANCE_ID \
  --document-name AWS-StartPortForwardingSession \
  --parameters "{\"portNumber\":[\"$REMOTE_PORT\"],\"localPortNumber\":[\"$LOCAL_PORT\"]}"
