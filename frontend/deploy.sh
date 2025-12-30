#!/bin/bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

# Frontend UI Deployment Script
# Deploys the React UI to the SemanticLayerUIStack EC2 instance
#
# Usage: ./deploy.sh [aws-profile]
# Example: ./deploy.sh east

set -e

# Parse command line arguments
PROFILE="${1:-${AWS_PROFILE}}"

# Configuration
if [ -n "$PROFILE" ]; then
  export AWS_PROFILE="$PROFILE"
fi
STACK_NAME="SemanticLayer"
BUILD_DIR="dist"

# Get region from AWS profile
AWS_REGION=$(aws configure get region)
if [ -z "$AWS_REGION" ]; then
  echo "❌ Error: Could not determine region from AWS configuration"
  exit 1
fi

echo "=== Semantic Layer UI Deployment ==="
if [ -n "$AWS_PROFILE" ]; then
  echo "AWS Profile: $AWS_PROFILE"
fi
echo "AWS Region: $AWS_REGION"
echo "Stack: $STACK_NAME"
echo ""

# Get S3 bucket name from SemanticLayer stack
echo "📋 Getting S3 bucket from CloudFormation..."
S3_BUCKET=$(aws cloudformation describe-stacks \
  --region $AWS_REGION \
  --stack-name $STACK_NAME \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)

if [ -z "$S3_BUCKET" ]; then
  echo "❌ Error: Could not find S3 bucket name from stack outputs"
  echo "Make sure $STACK_NAME is deployed"
  exit 1
fi

echo "✓ S3 Bucket: $S3_BUCKET"

# Get instance ID from CloudFormation
echo "📋 Getting instance ID from CloudFormation..."
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --region $AWS_REGION \
  --stack-name $STACK_NAME \
  --query 'Stacks[0].Outputs[?OutputKey==`UIInstanceId`].OutputValue' \
  --output text)

if [ -z "$INSTANCE_ID" ]; then
  echo "❌ Error: Could not find UI instance ID"
  exit 1
fi

echo "✓ Instance ID: $INSTANCE_ID"

# Get API Gateway URL from SemanticLayer stack
echo ""
echo "📋 Getting API Gateway URL from CloudFormation..."
API_URL=$(aws cloudformation describe-stacks \
  --region $AWS_REGION \
  --stack-name $STACK_NAME \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiGatewayUrl`].OutputValue' \
  --output text)

if [ -z "$API_URL" ]; then
  echo "❌ Error: Could not find API Gateway URL from stack outputs"
  echo "Make sure $STACK_NAME is deployed"
  exit 1
fi

echo "✓ API Gateway URL: $API_URL"

# Create .env file with API Gateway URL (remove trailing slash if present)
echo ""
echo "📝 Creating .env file..."
API_URL_NO_SLASH="${API_URL%/}"
echo "VITE_API_BASE_URL=$API_URL_NO_SLASH" > .env
echo "✓ .env file created"

# Install dependencies
echo ""
echo "📦 Installing dependencies..."
npm install
echo "✓ Dependencies installed"

# Build the frontend
echo ""
echo "🔨 Building frontend..."
npm run build

if [ ! -d "$BUILD_DIR" ]; then
  echo "❌ Error: Build directory not found"
  exit 1
fi

echo "✓ Build completed"

# Create tarball
echo ""
echo "📦 Creating deployment package..."
tar -czf dist.tar.gz -C $BUILD_DIR .
echo "✓ Package created"

# Upload to S3
echo ""
echo "☁️  Uploading to S3..."
aws s3 cp dist.tar.gz s3://$S3_BUCKET/ui/dist.tar.gz --region $AWS_REGION
echo "✓ Upload completed"

# Deploy to instance via SSM
echo ""
echo "🚀 Deploying to UI instance..."
COMMAND_ID=$(aws ssm send-command \
  --region $AWS_REGION \
  --instance-ids $INSTANCE_ID \
  --document-name "AWS-RunShellScript" \
  --comment "Deploy frontend UI from deploy.sh" \
  --parameters 'commands=[
    "aws s3 cp s3://'"$S3_BUCKET"'/ui/dist.tar.gz /tmp/dist.tar.gz",
    "rm -rf /opt/semantic-layer-ui/dist/*",
    "tar -xzf /tmp/dist.tar.gz -C /opt/semantic-layer-ui/dist/",
    "chown -R nginx:nginx /opt/semantic-layer-ui/dist",
    "chmod -R 755 /opt/semantic-layer-ui/dist",
    "systemctl reload nginx",
    "rm /tmp/dist.tar.gz",
    "echo \"Deployment completed successfully\""
  ]' \
  --output text \
  --query 'Command.CommandId')

echo "✓ Deployment command sent (ID: $COMMAND_ID)"

# Wait for command to complete
echo ""
echo "⏳ Waiting for deployment to complete..."
sleep 5

# Check command status
STATUS=$(aws ssm get-command-invocation \
  --region $AWS_REGION \
  --command-id $COMMAND_ID \
  --instance-id $INSTANCE_ID \
  --query 'Status' \
  --output text)

if [ "$STATUS" == "Success" ]; then
  echo "✓ Deployment successful!"

  # Get UI URL
  UI_URL=$(aws cloudformation describe-stacks \
    --region $AWS_REGION \
    --stack-name $STACK_NAME \
    --query 'Stacks[0].Outputs[?OutputKey==`UIUrl`].OutputValue' \
    --output text)

  echo ""
  echo "🎉 Deployment completed successfully!"
  echo ""
  echo "UI URL: $UI_URL"
  echo "Note: This URL is only accessible from within the VPC"
  echo ""
else
  echo "❌ Deployment failed with status: $STATUS"

  # Show error details
  ERROR=$(aws ssm get-command-invocation \
    --region $AWS_REGION \
    --command-id $COMMAND_ID \
    --instance-id $INSTANCE_ID \
    --query 'StandardErrorContent' \
    --output text)

  echo "Error details:"
  echo "$ERROR"
  exit 1
fi

# Cleanup
echo "🧹 Cleaning up..."
rm dist.tar.gz
echo "✓ Cleanup completed"

echo ""
echo "=== Deployment Complete ==="
