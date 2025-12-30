#!/bin/bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

# Load Northwind data via jump host using SSM Session Manager
# This script uploads data files to S3, then uses SSM to execute commands on the jump host

set -e

# Get AWS profile and stack name from command line
AWS_PROFILE="${1:-${AWS_PROFILE}}"
STACK_NAME="${2:-SemanticLayer}"

if [ -z "$AWS_PROFILE" ]; then
  echo "Using default AWS profile"
fi

# Get AWS region
if [ -n "$AWS_PROFILE" ]; then
  export AWS_PROFILE
  AWS_REGION=$(aws configure get region)
else
  AWS_REGION=$(aws configure get region)
fi

if [ -z "$AWS_REGION" ]; then
  echo "❌ Error: Could not determine AWS region"
  exit 1
fi

echo "🚀 Loading Northwind data via jump host"
if [ -n "$AWS_PROFILE" ]; then
  echo "   AWS Profile: $AWS_PROFILE"
else
  echo "   AWS Profile: default"
fi
echo "   AWS Region: $AWS_REGION"
echo "   Stack Name: $STACK_NAME"
echo ""

# Get CloudFormation outputs
echo "📋 Getting stack outputs..."
OUTPUTS=$(aws cloudformation describe-stacks \
  --stack-name $STACK_NAME \
  --region $AWS_REGION \
  --query 'Stacks[0].Outputs' \
  --output json)

BUCKET=$(echo $OUTPUTS | jq -r '.[] | select(.OutputKey=="DataBucketName") | .OutputValue')
INSTANCE_ID=$(echo $OUTPUTS | jq -r '.[] | select(.OutputKey=="JumpHostInstanceId") | .OutputValue')
RDS_ENDPOINT=$(echo $OUTPUTS | jq -r '.[] | select(.OutputKey=="RdsEndpoint") | .OutputValue')
SECRET_ARN=$(echo $OUTPUTS | jq -r '.[] | select(.OutputKey=="RdsSecretArn") | .OutputValue')

echo "   S3 Bucket: $BUCKET"
echo "   Jump Host: $INSTANCE_ID"
echo "   RDS Endpoint: $RDS_ENDPOINT"
echo "   Secret ARN: $SECRET_ARN"
echo ""

# Check instance status
echo "🔍 Checking jump host status..."
INSTANCE_STATE=$(aws ec2 describe-instances \
  --instance-ids $INSTANCE_ID \
  --region $AWS_REGION \
  --query 'Reservations[0].Instances[0].State.Name' \
  --output text)

if [ "$INSTANCE_STATE" != "running" ]; then
  echo "❌ Error: Jump host is not running (state: $INSTANCE_STATE)"
  exit 1
fi
echo "   Status: running ✅"
echo ""

# Upload data files to S3
echo "📤 Uploading Northwind data files to S3..."
aws s3 cp data/northwind_ddl.sql s3://$BUCKET/scripts/northwind_ddl.sql --region $AWS_REGION
aws s3 cp data/northwind_data.sql s3://$BUCKET/scripts/northwind_data.sql --region $AWS_REGION
echo "   ✅ Files uploaded"
echo ""

# Get database credentials from Secrets Manager
echo "🔐 Retrieving database credentials..."
SECRET_VALUE=$(aws secretsmanager get-secret-value \
  --secret-id "$SECRET_ARN" \
  --region $AWS_REGION \
  --query 'SecretString' \
  --output text)

DB_USER=$(echo "$SECRET_VALUE" | jq -r '.username')
DB_PASSWORD=$(echo "$SECRET_VALUE" | jq -r '.password')
DB_NAME=$(echo "$SECRET_VALUE" | jq -r '.dbname')
echo "   ✅ Credentials retrieved"
echo ""

# Create the load script
echo "📝 Creating database load script..."
cat > /tmp/load_northwind_jumphost.sh << 'LOAD_SCRIPT'
#!/bin/bash
set -e

BUCKET="$1"
RDS_ENDPOINT="$2"
DB_USER="$3"
DB_PASSWORD="$4"
DB_NAME="$5"

echo "Installing dependencies..."
# Detect OS version and install appropriate packages
if grep -q "Amazon Linux 2023" /etc/os-release 2>/dev/null; then
  echo "Detected Amazon Linux 2023"
  sudo dnf clean all
  sudo dnf install -y postgresql15 awscli
elif grep -q "Amazon Linux 2" /etc/os-release 2>/dev/null; then
  echo "Detected Amazon Linux 2"
  sudo yum install -y postgresql awscli
else
  echo "Unknown OS, attempting default installation"
  sudo yum install -y postgresql awscli || sudo dnf install -y postgresql15 awscli
fi

echo ""
echo "Downloading SQL files from S3..."
aws s3 cp s3://$BUCKET/scripts/northwind_ddl.sql /tmp/northwind_ddl.sql
aws s3 cp s3://$BUCKET/scripts/northwind_data.sql /tmp/northwind_data.sql

echo ""
echo "Loading schema..."
PGPASSWORD="$DB_PASSWORD" psql -h "$RDS_ENDPOINT" -U "$DB_USER" -d "$DB_NAME" -f /tmp/northwind_ddl.sql

echo ""
echo "Loading data..."
PGPASSWORD="$DB_PASSWORD" psql -h "$RDS_ENDPOINT" -U "$DB_USER" -d "$DB_NAME" -f /tmp/northwind_data.sql

echo ""
echo "Verifying data load..."
PGPASSWORD="$DB_PASSWORD" psql -h "$RDS_ENDPOINT" -U "$DB_USER" -d "$DB_NAME" -c "\dt"
PGPASSWORD="$DB_PASSWORD" psql -h "$RDS_ENDPOINT" -U "$DB_USER" -d "$DB_NAME" -c "SELECT COUNT(*) FROM products;"

echo ""
echo "✅ Data loaded successfully!"
LOAD_SCRIPT

# Upload the load script to S3
aws s3 cp /tmp/load_northwind_jumphost.sh s3://$BUCKET/scripts/load_northwind_jumphost.sh --region $AWS_REGION
echo "   ✅ Load script uploaded to S3"
echo ""

# Execute the script on the jump host via SSM
echo "🚀 Executing data load on jump host via SSM..."
echo "   This will take 2-3 minutes..."
echo ""

COMMAND_ID=$(aws ssm send-command \
  --instance-ids "$INSTANCE_ID" \
  --region $AWS_REGION \
  --document-name "AWS-RunShellScript" \
  --parameters commands="[
    \"aws s3 cp s3://$BUCKET/scripts/load_northwind_jumphost.sh /tmp/load_northwind_jumphost.sh\",
    \"chmod +x /tmp/load_northwind_jumphost.sh\",
    \"/tmp/load_northwind_jumphost.sh '$BUCKET' '$RDS_ENDPOINT' '$DB_USER' '$DB_PASSWORD' '$DB_NAME'\"
  ]" \
  --query 'Command.CommandId' \
  --output text)

echo "   Command ID: $COMMAND_ID"
echo ""

# Wait for command to complete
echo "⏳ Waiting for command to complete..."
for i in {1..60}; do
  STATUS=$(aws ssm get-command-invocation \
    --command-id "$COMMAND_ID" \
    --instance-id "$INSTANCE_ID" \
    --region $AWS_REGION \
    --query 'Status' \
    --output text 2>/dev/null || echo "Pending")

  if [ "$STATUS" = "Success" ]; then
    echo "   ✅ Command completed successfully!"
    break
  elif [ "$STATUS" = "Failed" ]; then
    echo "   ❌ Command failed!"
    echo ""
    echo "Error output:"
    aws ssm get-command-invocation \
      --command-id "$COMMAND_ID" \
      --instance-id "$INSTANCE_ID" \
      --region $AWS_REGION \
      --query 'StandardErrorContent' \
      --output text
    exit 1
  fi

  echo "   Status: $STATUS (attempt $i/60)"
  sleep 5
done

# Get command output
echo ""
echo "📄 Command output:"
echo "=================="
aws ssm get-command-invocation \
  --command-id "$COMMAND_ID" \
  --instance-id "$INSTANCE_ID" \
  --region $AWS_REGION \
  --query 'StandardOutputContent' \
  --output text

echo ""
echo "✅ Northwind data loaded successfully!"
echo ""
echo "📝 Next steps:"
echo "   1. Start the Glue crawler: aws glue start-crawler --crawler-name northwind-schema-crawler --region $AWS_REGION"
echo "   2. Deploy Phase 3 (if not already deployed)"
echo "   3. Populate Neptune graph: python3 scripts/populate_neptune.py"
echo ""
