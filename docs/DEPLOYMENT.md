# Deployment Guide

This guide provides step-by-step instructions for deploying the AI-Ready Semantic Layer system to AWS.

## Table of Contents
- [Prerequisites](#prerequisites)
- [Initial Setup](#initial-setup)
- [Configuration](#configuration)
- [Deployment Steps](#deployment-steps)
- [Post-Deployment](#post-deployment)
- [Validation](#validation)
- [Troubleshooting](#troubleshooting)

## Prerequisites

**Before starting, ensure you have completed all prerequisites in `PREREQUISITES.md`.**

Required:
- ✅ AWS account with admin access
- ✅ AWS CLI configured
- ✅ Node.js 18+, Python 3.12, AWS CDK installed
- ✅ Bedrock access to Claude Sonnet 4.5 enabled
- ✅ Docker installed (optional, for local testing)

## Initial Setup

### 1. Clone the Repository

```bash
git clone <your-repository-url>
cd semantic-layer
```

### 2. Install Dependencies

```bash
# Install CDK dependencies
cd infrastructure
npm install

# Return to project root
cd ..
```

### 3. Set AWS Profile (Recommended)

```bash
# Set environment variable for AWS profile
export AWS_PROFILE=semantic-layer

# Or use default profile
export AWS_PROFILE=default

# Verify credentials
aws sts get-caller-identity
```

### 4. Bootstrap CDK (First Time Only)

If you haven't used CDK in this region/account before:

```bash
cd infrastructure
cdk bootstrap aws://ACCOUNT-ID/REGION

# Example:
cdk bootstrap aws://123456789012/us-west-2
```

**Note**: Replace `ACCOUNT-ID` and `REGION` with your AWS account ID and desired region.

## Configuration

### Database Name Configuration

The system defaults to using "northwind" as the database name. To use a different name:

1. Copy the example context file:
```bash
cp infrastructure/cdk.context.example.json infrastructure/cdk.context.json
```

2. Edit `infrastructure/cdk.context.json`:
```json
{
  "databaseName": "your-database-name",
  "@aws-cdk/core:enableStackNameDuplicates": "true",
  "@aws-cdk/core:stackRelativeExports": "true"
}
```

3. **Important**: If changing from "northwind", you must also provide your own database schema and data (see `BYOD_GUIDE.md`).

### CDK Configuration

The CDK app is configured in `infrastructure/bin/semantic-layer.ts`. Default settings:
- **Stack Name**: `SemanticLayerStack`
- **Environment**: Uses `CDK_DEFAULT_ACCOUNT` and `CDK_DEFAULT_REGION` from your AWS profile

To customize:
```typescript
// infrastructure/bin/semantic-layer.ts
new SemanticLayerStack(app, 'SemanticLayerStack', {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: 'us-west-2', // Change to your preferred region
  },
});
```

## Deployment Steps

### Step 1: Synthesize CDK Stack (Optional)

Preview the CloudFormation template:

```bash
cd infrastructure
cdk synth
```

This generates CloudFormation templates in `cdk.out/`. Review to understand what will be deployed.

### Step 2: View Deployment Changes

See what resources will be created:

```bash
cdk diff
```

**Expected output**: Approximately 150+ resources including:
- VPC with 3 AZs
- RDS Aurora PostgreSQL cluster
- Neptune graph database
- OpenSearch domain
- ~25 Lambda functions
- 3 AgentCore Runtimes
- API Gateway REST API
- DynamoDB tables
- S3 buckets
- IAM roles and policies

### Step 3: Deploy Infrastructure

Deploy the full stack:

```bash
cdk deploy --all

# Or with approval required for IAM changes:
cdk deploy --all --require-approval never

# Or specific stacks only:
cdk deploy SemanticLayerStack
```

**Deployment time**: ~30-45 minutes

**What happens during deployment**:
1. CloudFormation stack creation begins
2. VPC and networking resources created (~5 min)
3. RDS cluster, Neptune, OpenSearch created (~15-20 min)
4. Lambda functions deployed (~5 min)
5. AgentCore Runtimes deployed (~10 min)
6. API Gateway configured (~2 min)
7. Stack outputs displayed

### Step 4: Wait for Deployment Completion

The CDK will display progress. Watch for:
- ✅ Green checkmarks for completed resources
- 🔄 Resources in progress
- ❌ Red X for failed resources (see Troubleshooting)

### Step 5: Save Stack Outputs

After successful deployment, CDK outputs important values:

```bash
# Example outputs:
Outputs:
SemanticLayerStack.ApiUrl = https://abc123.execute-api.us-west-2.amazonaws.com/prod/
SemanticLayerStack.RdsEndpoint = cluster-xyz.cluster-abc.us-west-2.rds.amazonaws.com
SemanticLayerStack.NeptuneEndpoint = cluster-neptune.cluster-def.us-west-2.neptune.amazonaws.com
SemanticLayerStack.DataBucketName = semantic-layer-data-123456789012-us-west-2
SemanticLayerStack.SchemaDiscoveryEndpoint = https://abc123.execute-api.us-west-2.amazonaws.com/prod/v3/discover/schema
...
```

**Save these outputs** - you'll need them for testing and integration.

## Post-Deployment

### Step 1: Load Sample Data (Northwind)

If using the Northwind sample database:

```bash
# Upload unstructured documents to S3
aws s3 cp data/unstructured/ \
  s3://YOUR-DATA-BUCKET-NAME/unstructured/ \
  --recursive

# Load Northwind schema and data to RDS
./scripts/load_northwind.sh

# Or manually via jump host:
aws ssm start-session --target JUMP-HOST-INSTANCE-ID
# Then run SQL scripts from the jump host
```

### Step 2: Run Glue Crawler

Discover the database schema:

```bash
# Start the crawler
aws glue start-crawler --name YOUR-CRAWLER-NAME

# Check crawler status
aws glue get-crawler --name YOUR-CRAWLER-NAME

# Wait for completion (usually 2-5 minutes)
```

**Verify**: Check AWS Glue console > Databases > your-catalog > Tables

### Step 3: Populate Neptune Graph

Populate the knowledge graph with discovered entities:

```bash
# Invoke Neptune populator Lambda
aws lambda invoke \
  --function-name SemanticLayerStack-NeptunePopulator \
  --payload '{}' \
  /tmp/neptune-response.json

# Check response
cat /tmp/neptune-response.json
```

### Step 4: Index Documents in OpenSearch

Create vector embeddings for semantic search:

```bash
# Setup OpenSearch index
curl -X POST "YOUR-API-URL/v3/embeddings" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "setup_index",
    "index_name": "documents"
  }'

# Index documents from S3
curl -X POST "YOUR-API-URL/v3/embeddings" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "index_s3_documents",
    "prefix": "unstructured/",
    "index_name": "documents"
  }'
```

### Step 5: Test Discovery Agents

Test the automatic discovery system:

```bash
# 1. Test Schema Discovery
curl -X POST "YOUR-API-URL/v3/discover/schema" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "database_name": "northwind-catalog"
  }'

# 2. Test Entity Discovery
curl -X POST "YOUR-API-URL/v3/discover/entities" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "database_name": "northwind-catalog",
    "data_bucket": "YOUR-DATA-BUCKET-NAME",
    "prefix": "unstructured/"
  }'

# 3. Test Entity Resolution
curl -X POST "YOUR-API-URL/v3/discover/resolve" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "database_name": "northwind-catalog",
    "data_bucket": "YOUR-DATA-BUCKET-NAME",
    "entity_mentions": [
      {"type": "Product", "text": "Chai", "source": "doc_001"}
    ],
    "confidence_threshold": 0.7
  }'
```

## Validation

### Health Checks

Run health checks to verify all components:

```bash
# 1. Check API Gateway
curl YOUR-API-URL/v3/query \
  -X POST \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{"action": "health_check"}'

# 2. Check RDS connectivity
aws rds describe-db-clusters \
  --db-cluster-identifier YOUR-CLUSTER-ID

# 3. Check Neptune connectivity
aws neptune describe-db-clusters \
  --db-cluster-identifier YOUR-NEPTUNE-CLUSTER

# 4. Check AgentCore Runtimes
aws cloudformation describe-stack-resources \
  --stack-name SemanticLayerStack \
  --query 'StackResources[?contains(ResourceType, `AgentCore`)]'
```

### Validation Tests

```bash
# Test semantic search
curl -X POST "YOUR-API-URL/v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "dairy products from Europe",
    "index_name": "products",
    "limit": 5
  }'

# Test graph reasoning
curl -X POST "YOUR-API-URL/v3/reasoning" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "action": "query_graph",
    "entity": "Chai",
    "depth": 2
  }'

# Test orchestrated query
curl -X POST "YOUR-API-URL/v3/orchestrate/start" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "query": "What are the top 3 products?"
  }'
```

### Monitoring

Set up monitoring:

```bash
# View Lambda logs
aws logs tail /aws/lambda/SchemaDiscoveryProxy --follow

# View AgentCore logs
aws logs tail /aws/lambda/semantic-layer-agent --follow

# View API Gateway logs
aws logs tail API-Gateway-Execution-Logs_YOUR-API-ID/prod --follow
```

## Troubleshooting

### Common Deployment Issues

#### Issue: CDK deployment fails with "CREATE_FAILED"

**Solution**:
```bash
# Get detailed error
aws cloudformation describe-stack-events \
  --stack-name SemanticLayerStack \
  --query 'StackEvents[?ResourceStatus==`CREATE_FAILED`]'

# Common causes:
# 1. Service quota exceeded → Request increase in AWS Console
# 2. IAM permissions insufficient → Add required permissions
# 3. Resource naming conflict → Change stack name or database name
```

#### Issue: AgentCore Runtime deployment fails

**Solution**:
```bash
# Check Docker is running (required for asset building)
docker ps

# Verify Bedrock service is available
aws bedrock list-foundation-models --region us-west-2

# Check AgentCore quota
aws service-quotas get-service-quota \
  --service-code bedrock \
  --quota-code YOUR-QUOTA-CODE
```

#### Issue: RDS cluster creation timeout

**Solution**:
- RDS cluster can take 15-20 minutes to create
- Check CloudFormation events for progress
- If stuck >30 minutes, check VPC/subnet configuration

#### Issue: Lambda function errors

**Solution**:
```bash
# Check Lambda logs
aws logs tail /aws/lambda/FUNCTION-NAME --since 30m

# Common issues:
# 1. Missing environment variables → Check CDK stack definition
# 2. VPC connectivity → Check security groups and NAT Gateway
# 3. IAM permissions → Check Lambda execution role
```

### Rollback and Cleanup

If deployment fails or you need to start over:

```bash
# Delete the entire stack
cdk destroy

# Or via CloudFormation
aws cloudformation delete-stack --stack-name SemanticLayerStack

# Wait for deletion (can take 20-30 minutes)
aws cloudformation wait stack-delete-complete \
  --stack-name SemanticLayerStack
```

**Note**: Some resources may require manual deletion (S3 buckets with data, Neptune snapshots).

### Getting Help

1. **Check CloudWatch Logs**: Most issues show up in logs
2. **Review CDK Outputs**: Ensure all outputs are present
3. **Verify Prerequisites**: Double-check all prerequisites are met
4. **Check Service Status**: https://status.aws.amazon.com/
5. **GitHub Issues**: [Your GitHub Issues URL]

## Next Steps

After successful deployment:

1. ✅ **Load your own data**: See `BYOD_GUIDE.md` for instructions
2. ✅ **Understand the architecture**: Review `ARCHITECTURE.md`
3. ✅ **Monitor costs**: See `COST_ESTIMATION.md` for cost tracking
4. ✅ **Set up monitoring**: Configure CloudWatch alarms
5. ✅ **Test all endpoints**: Run through validation tests above
6. ✅ **Configure backups**: Set up RDS and Neptune snapshots
7. ✅ **Enable logging**: Ensure CloudWatch logging is active

## Deployment Checklist

Track your deployment progress:

- [ ] Cloned repository and installed dependencies
- [ ] Configured AWS profile and verified credentials
- [ ] Bootstrapped CDK (if first time)
- [ ] Configured database name in cdk.context.json (if needed)
- [ ] Ran `cdk synth` to preview template
- [ ] Ran `cdk diff` to review changes
- [ ] Ran `cdk deploy` and deployment succeeded
- [ ] Saved stack outputs (API URL, endpoints, ARNs)
- [ ] Loaded sample data or own data
- [ ] Ran Glue crawler to discover schema
- [ ] Populated Neptune graph database
- [ ] Indexed documents in OpenSearch
- [ ] Tested all discovery agent endpoints
- [ ] Validated health checks pass
- [ ] Configured monitoring and alarms
- [ ] Documented custom configuration
- [ ] Set up backup schedule

## Production Deployment Considerations

For production deployments:

### High Availability
- Use Multi-AZ for RDS and Neptune
- Increase RDS/Neptune instance sizes
- Scale Lambda concurrent executions
- Enable DynamoDB global tables (if multi-region)

### Security
- Enable VPC Flow Logs
- Configure AWS WAF on API Gateway
- Enable GuardDuty and Security Hub
- Implement least-privilege IAM policies
- Enable CloudTrail for audit logging

### Cost Optimization
- Right-size RDS and Neptune instances
- Use Reserved Instances for predictable workloads
- Enable S3 Intelligent-Tiering
- Configure DynamoDB auto-scaling
- Monitor and optimize Bedrock API usage

### Monitoring
- Set up CloudWatch alarms for all resources
- Configure SNS notifications
- Enable X-Ray tracing
- Set up custom dashboards
- Configure log retention policies

### Disaster Recovery
- Enable automated RDS snapshots (daily)
- Enable Neptune continuous backup
- Configure S3 versioning and lifecycle policies
- Document recovery procedures
- Test recovery process regularly

## Updating the System

To update an existing deployment:

```bash
# Pull latest changes
git pull origin main

# Review changes
cdk diff

# Deploy updates
cdk deploy --all

# Test updated components
./scripts/validate-deployment.sh
```

**Important**: Some updates may require resource replacement. Review the `cdk diff` output carefully before deploying.
