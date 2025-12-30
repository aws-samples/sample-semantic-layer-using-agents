# Semantic Layer Infrastructure

AWS CDK infrastructure for the AI-Ready Semantic Layer project.

## Overview

This directory contains the AWS CDK code that deploys the complete semantic layer infrastructure as a single unified stack.

## Stack: SemanticLayerStack

**Complete AI-Ready Semantic Layer** - All infrastructure in one deployment

**Resources** (~150):

### Data Layer
- **VPC**: 3 AZs with public/private/database subnets
- **RDS Aurora PostgreSQL Serverless v2**: Structured data storage
- **Amazon Neptune**: Knowledge graph database
- **Amazon OpenSearch**: Vector search and semantic indexing
- **ElastiCache Redis**: Query result caching
- **AWS Glue**: Data catalog and schema crawler
- **S3 Buckets**: Data storage, vectors, schema snapshots

### Compute Layer
- **Lambda Functions** (~25 functions):
  - Schema discovery and SQL generation
  - Entity discovery and resolution
  - Document processing and text extraction
  - Vector embeddings (Bedrock Titan)
  - Multi-hop reasoning (Neptune traversal)
  - Agent orchestration
  - Event-driven workflows
- **Amazon Bedrock AgentCore Runtimes** (3 discovery agents):
  - Schema Discovery Agent
  - Entity Discovery Agent
  - Entity Resolution Agent

### Integration Layer
- **API Gateway REST API**: Unified endpoint with IAM auth
  - `/v3/discover/*` - Discovery endpoints
  - `/v3/query` - Natural language to SQL
  - `/v3/embeddings` - Semantic search
  - `/v3/reasoning` - Graph traversal
  - `/v3/orchestrate` - Agent coordination
- **Step Functions**: Event-driven document processing workflow
- **EventBridge**: S3 event routing and automation
- **DynamoDB Tables**: Caching, execution control, metadata

### Monitoring & Security
- **CloudWatch**: Logs, metrics, alarms
- **Secrets Manager**: Database credentials
- **IAM Roles & Policies**: Least-privilege access
- **Security Groups**: Network isolation
- **VPC Endpoints**: Secure S3 access

**Key Outputs**:
- `ApiUrl`: REST API base URL
- `RdsEndpoint`: Aurora PostgreSQL endpoint
- `NeptuneEndpoint`: Neptune endpoint
- `OpenSearchEndpoint`: OpenSearch domain endpoint
- `DataBucketName`: S3 bucket for documents
- `VectorBucketName`: S3 bucket for vector embeddings
- `SchemaSnapshotsBucketName`: S3 bucket for schema versions
- `UIInstanceId`: EC2 instance ID for web UI (optional)

## Deployment

### Prerequisites

**Required Software**:
- Node.js 18+
- Python 3.12+
- AWS CLI configured with named profile
- AWS CDK CLI: `npm install -g aws-cdk`

**AWS Requirements**:
- AWS account with admin access
- Bedrock model access enabled (Claude Sonnet 4.5, Titan Embeddings)
- AgentCore availability in your region

**See [Prerequisites Guide](../docs/PREREQUISITES.md) for complete details**

### Configuration

Before deploying, configure the CDK context:

```bash
cd infrastructure

# Copy example context
cp cdk.context.example.json cdk.context.json

# Configure AgentCore availability zones for your account
# AgentCore only supports specific AZ IDs per region
aws ec2 describe-availability-zones --region us-east-1 \
  --query "AvailabilityZones[*].[ZoneName, ZoneId, State]" --output table

# Update cdk.context.json with correct AZ names for your account
# Example for us-east-1:
# {
#   "databaseName": "northwind",
#   "agentCoreAz1": "us-east-1d",  # Maps to use1-az1
#   "agentCoreAz2": "us-east-1a",  # Maps to use1-az2
#   "agentCoreAz3": "us-east-1b"   # Maps to use1-az4
# }
```

### Deploy

```bash
# Set AWS profile
export AWS_PROFILE=your-profile-name

# Install dependencies
npm install

# Bootstrap CDK (first time only)
npx cdk bootstrap

# Deploy all infrastructure
npx cdk deploy SemanticLayerStack --require-approval never
```

**Deployment Time**: ~30-45 minutes

**What happens**:
1. VPC and networking (5 min)
2. RDS Aurora cluster (10 min)
3. Neptune cluster (10 min)
4. OpenSearch domain (10 min)
5. Lambda functions, AgentCore runtimes, API Gateway (5-10 min)

### Verify Deployment

```bash
# Check stack status
aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].StackStatus'

# Should return "CREATE_COMPLETE"

# Get API URL
aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text

# Validate deployment
cd ..
./scripts/validate-deployment.sh
```

## Architecture Files

```
infrastructure/
├── bin/
│   └── app.ts                    # CDK app entry point
├── lib/
│   └── semantic-layer-stack.ts   # Main stack definition (~1,500 lines)
├── cdk.context.json              # Configuration (database name, AZs)
├── package.json                  # Dependencies
├── tsconfig.json                 # TypeScript config
└── README.md                     # This file
```

## Lambda Source Code

Lambda function source code is organized in `/src`:

```
src/
├── agents/                       # AgentCore discovery agents (Strands)
│   ├── schema-discovery-agent/
│   ├── entity-discovery-agent/
│   └── entity-resolution-agent/
├── agentcore/                    # AgentCore query agents
│   ├── bedrock-integration/
│   ├── multi-hop-reasoning/
│   ├── vector-embeddings/
│   └── agent-orchestrator/
└── lambda/                       # Lambda functions
    ├── schema-discovery-proxy/
    ├── entity-discovery-proxy/
    ├── entity-resolution-proxy/
    ├── document-orchestrator/
    ├── execution-control/
    ├── event-batching/
    └── ... (25+ functions)
```

## Useful Commands

### Build & Synth

```bash
# Compile TypeScript
npm run build

# Watch for changes
npm run watch

# Generate CloudFormation template
npx cdk synth SemanticLayerStack

# Show diff from deployed stack
npx cdk diff SemanticLayerStack
```

### Deploy Options

```bash
# Deploy with approval prompt
npx cdk deploy SemanticLayerStack

# Deploy without approval
npx cdk deploy SemanticLayerStack --require-approval never

# Deploy with hotswap (faster for Lambda code changes)
npx cdk deploy SemanticLayerStack --hotswap

# Deploy to specific region
npx cdk deploy SemanticLayerStack --region us-west-2
```

### Destroy

```bash
# Empty S3 buckets first (required)
BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)
aws s3 rm s3://$BUCKET --recursive

VECTOR_BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`VectorBucketName`].OutputValue' \
  --output text)
aws s3 rm s3://$VECTOR_BUCKET --recursive

SNAPSHOTS_BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`SchemaSnapshotsBucketName`].OutputValue' \
  --output text)
aws s3 rm s3://$SNAPSHOTS_BUCKET --recursive

# Destroy stack
npx cdk destroy SemanticLayerStack --force
```

**Note**: Neptune and RDS may require manual snapshot deletion after stack deletion.

## Monitoring

### CloudWatch Logs

```bash
# List Lambda log groups
aws logs describe-log-groups --log-group-name-prefix /aws/lambda/Semantic

# Tail specific function logs
aws logs tail /aws/lambda/SemanticLayerStack-SchemaDiscoveryProxy --follow

# Query logs
aws logs filter-log-events \
  --log-group-name /aws/lambda/SemanticLayerStack-QueryHandler \
  --filter-pattern "ERROR"
```

### AgentCore Logs

```bash
# Schema Discovery Agent logs
aws logs tail /aws/agentcore/schema-discovery-agent --follow

# Entity Discovery Agent logs
aws logs tail /aws/agentcore/entity-discovery-agent --follow

# Entity Resolution Agent logs
aws logs tail /aws/agentcore/entity-resolution-agent --follow
```

### Step Functions

```bash
# Get state machine ARN
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`StateMachineArn`].OutputValue' \
  --output text)

# List recent executions
aws stepfunctions list-executions \
  --state-machine-arn $STATE_MACHINE_ARN \
  --max-results 10

# Get execution details
aws stepfunctions describe-execution --execution-arn <execution-arn>
```

### API Gateway

```bash
# Get API Gateway ID
API_ID=$(aws apigateway get-rest-apis \
  --query 'items[?name==`SemanticLayerAPI`].id' \
  --output text)

# View recent API calls
aws logs tail /aws/apigateway/$API_ID/prod --follow
```

### DynamoDB Tables

```bash
# List tables
aws dynamodb list-tables --query 'TableNames[?contains(@, `Semantic`)]'

# Scan cache table
aws dynamodb scan --table-name schema-discovery-cache --max-items 10

# Get item count
aws dynamodb describe-table --table-name entity-resolution-cache \
  --query 'Table.ItemCount'
```

## Cost Monitoring

```bash
# Estimate monthly cost
aws ce get-cost-and-usage \
  --time-period Start=$(date -v-30d +%Y-%m-%d),End=$(date +%Y-%m-%d) \
  --granularity MONTHLY \
  --metrics BlendedCost \
  --filter file://cost-filter.json

# Monitor specific services
aws ce get-cost-and-usage \
  --time-period Start=$(date -v-7d +%Y-%m-%d),End=$(date +%Y-%m-%d) \
  --granularity DAILY \
  --metrics BlendedCost \
  --group-by Type=SERVICE
```

See [Cost Estimation Guide](../docs/COST_ESTIMATION.md) for detailed cost breakdown.

## Troubleshooting

### Deployment Issues

**"Model access denied" error**:
- Enable Bedrock model access in AWS Console
- Required models: Claude Sonnet 4.5, Titan Embeddings V2

**"AgentCore not available in region" error**:
- Check regional availability: us-east-1, us-west-2, eu-west-1, eu-central-1
- Verify AZ IDs in cdk.context.json match your account

**"VPC limit exceeded" error**:
- Request VPC limit increase in Service Quotas console
- Or delete unused VPCs

**CDK version mismatch**:
```bash
npm install -g aws-cdk@latest
npm install
npm run build
```

### Runtime Issues

**Lambda timeout errors**:
- Check CloudWatch logs for the specific function
- Increase timeout in `semantic-layer-stack.ts` if needed

**Neptune connection errors**:
- Verify security groups allow traffic from Lambda
- Check Neptune cluster status in console

**OpenSearch unavailable**:
- Wait 2-3 minutes after deployment for cluster to be ready
- Check domain status: `aws opensearch describe-domain --domain-name <name>`

## Development

### Local Testing

```bash
# Run TypeScript compiler in watch mode
npm run watch

# Test changes without deploying
npx cdk synth

# Compare with deployed stack
npx cdk diff
```

### Adding New Resources

1. Edit `lib/semantic-layer-stack.ts`
2. Add resource definitions
3. Test with `npx cdk synth`
4. Deploy with `npx cdk deploy --hotswap` (for Lambda changes)

### Updating Lambda Code

Lambda code changes can be deployed quickly:

```bash
# Make changes to Lambda function in /src
# Deploy with hotswap for fast iteration
npx cdk deploy SemanticLayerStack --hotswap

# Or use hotswap-fallback to update other resources if needed
npx cdk deploy SemanticLayerStack --hotswap-fallback
```

## Documentation

- **[Main README](../README.md)**: Project overview
- **[Deployment Guide](../docs/DEPLOYMENT.md)**: Complete deployment instructions
- **[Architecture Documentation](../docs/ARCHITECTURE.md)**: System design
- **[API Reference](../docs/API_REFERENCE.md)**: API endpoints and usage
- **[Demo Guide](../docs/DEMO_GUIDE.md)**: Testing and demonstrations
- **[Prerequisites Guide](../docs/PREREQUISITES.md)**: Requirements and setup
- **[Cost Estimation Guide](../docs/COST_ESTIMATION.md)**: Cost breakdown
- **[BYOD Guide](../docs/BYOD_GUIDE.md)**: Using your own data
- **[Testing Guide](../docs/TESTING.md)**: Testing procedures

## Support

For issues or questions:
1. Check [Deployment Guide troubleshooting](../docs/DEPLOYMENT.md#troubleshooting)
2. Review CloudWatch logs for error details
3. Validate configuration: `./scripts/validate-deployment.sh`
4. Create an issue in the repository with:
   - CDK version: `cdk --version`
   - Error message
   - CloudWatch logs snippet
   - Stack outputs
