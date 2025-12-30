# Prerequisites

This document outlines the requirements and setup needed to deploy the AI-Ready Semantic Layer system.

## AWS Account Requirements

### Account Access
- AWS account with administrative access
- AWS CLI configured with appropriate credentials
- Recommended: Use AWS profiles for multi-account setups

### Service Quotas
Verify that your AWS account has sufficient service quotas for the following:

#### Compute & Networking
- **VPC**: 1 VPC with 3 availability zones
- **NAT Gateway**: 1 NAT Gateway
- **Elastic IPs**: 1 for NAT Gateway
- **EC2 Instances**: 2 instances (t3.small for jump host and UI)
- **Lambda Functions**: ~25 functions
- **Lambda Concurrent Executions**: Recommend at least 100

#### Databases
- **RDS Aurora PostgreSQL**: 1 serverless v2 cluster (0.5-2 ACUs)
- **Neptune**: 1 cluster with 1 db.r5.large instance
- **ElastiCache Redis**: 1 cache.t3.micro node
- **OpenSearch**: 1 domain with 1 t3.small.search instance

#### Storage
- **S3 Buckets**: 3 buckets (data, vector embeddings, schema snapshots)
- **DynamoDB Tables**: 10 tables (on-demand billing)

#### AI/ML Services
- **Amazon Bedrock**: Access to Claude Sonnet 4.5 model (`global.anthropic.claude-sonnet-4-5-20250929-v1:0`)
- **Amazon Bedrock AgentCore**: Service access enabled in your region
- **AWS Glue**: 1 database, 1 connection, 1 crawler

#### API & Integration
- **API Gateway**: 1 REST API with IAM authorization
- **Step Functions**: 2 state machines
- **EventBridge**: 5 rules for automation

### Required IAM Permissions

The deploying user/role needs permissions for:
- CloudFormation (create/update/delete stacks)
- All services listed above (create, update, delete)
- IAM (create roles and policies)
- Secrets Manager (create and read secrets)
- CloudWatch Logs (create log groups)

## Regional Availability

### Supported Regions
The system can be deployed in regions that support:
- Amazon Bedrock with Claude Sonnet 4.5
- Amazon Bedrock AgentCore Runtime
- Neptune
- OpenSearch Service
- RDS Aurora PostgreSQL Serverless v2

**Recommended Regions** (as of 2025):
- `us-east-1` (US East - N. Virginia)
- `us-west-2` (US West - Oregon)
- `eu-west-1` (Europe - Ireland)

**Check availability**: Use the AWS Knowledge MCP server or AWS documentation to verify service availability in your desired region.

## Software Requirements

### Local Development Machine

#### Required
- **Node.js**: Version 18 or later (for CDK)
- **npm**: Latest version
- **Python**: Version 3.12 (for Lambda functions and agents)
- **AWS CDK**: Version 2.x
- **AWS CLI**: Version 2.x
- **Git**: For version control

#### Recommended
- **Docker**: For building AgentCore agent images locally
- **uv**: For Python environment management
- **jq**: For JSON processing in scripts

### Installation Commands

```bash
# Install Node.js 18+ (via nvm)
nvm install 18
nvm use 18

# Install AWS CDK
npm install -g aws-cdk@latest

# Install Python 3.12 (via pyenv or system package manager)
pyenv install 3.12
pyenv global 3.12

# Install uv (recommended for Python)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Install AWS CLI v2
# macOS
brew install awscli

# Linux
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install

# Verify installations
node --version    # Should be 18+
npm --version
cdk --version     # Should be 2.x
python --version  # Should be 3.12
aws --version     # Should be aws-cli/2.x
```

## AWS CLI Configuration

### Configure AWS Profile

```bash
# Configure default profile
aws configure

# Or create a named profile
aws configure --profile semantic-layer
```

You'll need to provide:
- AWS Access Key ID
- AWS Secret Access Key
- Default region (e.g., `us-west-2`)
- Default output format (recommend `json`)

### Verify Configuration

```bash
# Check credentials
aws sts get-caller-identity

# Check region
aws configure get region

# List available regions
aws ec2 describe-regions --output table
```

## Amazon Bedrock Setup

### Enable Model Access

1. Navigate to Amazon Bedrock console
2. Go to "Model access" in the left navigation
3. Click "Manage model access"
4. Enable access to:
   - **Anthropic Claude Sonnet 4.5** (`global.anthropic.claude-sonnet-4-5-20250929-v1:0`)
5. Wait for approval (usually instant for Claude models)

### Verify Model Access

```bash
aws bedrock list-foundation-models \
  --by-provider anthropic \
  --query 'modelSummaries[?contains(modelId, `sonnet-4`)].{ModelId:modelId,Status:modelLifecycle.status}' \
  --output table
```

### Enable AgentCore Runtime

Amazon Bedrock AgentCore Runtime is automatically available in regions where Bedrock is supported. No additional setup required.

## Data Preparation (Optional)

### Sample Data: Northwind Database

The system includes the Northwind sample database for testing:
- SQL schema: `data/northwind-schema.sql`
- Sample data: `data/northwind-data.sql`
- Unstructured documents: `data/unstructured/`

### Bring Your Own Data (BYOD)

If you want to use your own database:
1. Prepare a PostgreSQL-compatible database dump
2. Create unstructured documents (PDF, TXT, MD) for semantic search
3. See `BYOD_GUIDE.md` for detailed instructions

## Cost Estimation

**Important**: This system uses AWS services that incur costs. See `COST_ESTIMATION.md` for detailed pricing breakdown.

**Estimated monthly cost** (development/testing):
- **Minimum**: ~$150/month (low usage)
- **Typical**: ~$300-500/month (moderate usage)
- **Production**: $1,000+/month (high usage with multiple queries)

**Major cost drivers**:
- Neptune database (~$100-200/month)
- Amazon Bedrock API calls (varies by usage)
- RDS Aurora Serverless v2 (~$30-100/month)
- OpenSearch domain (~$50/month)

## Network Requirements

### VPC Configuration
The CDK stack creates a VPC with:
- 3 Availability Zones
- Public subnets (for NAT Gateway)
- Private subnets with egress (for Lambda, RDS, Neptune, OpenSearch)
- VPC Endpoints for S3 (to reduce data transfer costs)

### Connectivity
- **Lambda functions**: Run in private subnets with NAT Gateway for internet access
- **Jump host**: EC2 instance in private subnet for database access via SSM Session Manager
- **UI instance**: EC2 instance in private subnet with nginx proxy
- **No public database access**: All databases are in private subnets

## Storage Requirements

### Initial Deployment
- **S3 Data Bucket**: ~100 MB for Northwind sample data
- **CDK Assets**: ~500 MB for Lambda deployment packages and Docker images
- **CloudWatch Logs**: ~1 GB/month (varies by usage)

### Production Scale
- **S3 Data Bucket**: Depends on your unstructured data (GB-TB scale)
- **Vector Embeddings**: ~1-10 GB (depends on document count)
- **Neptune**: ~10-100 GB (depends on graph size)
- **OpenSearch**: ~10-50 GB (depends on indexed documents)

## Security Considerations

### Secrets Management
- RDS credentials stored in AWS Secrets Manager
- Automatic secret rotation supported
- No plaintext credentials in code or environment variables

### Network Security
- All databases in private subnets (no internet access)
- Security groups with least-privilege rules
- IAM roles with minimum required permissions
- API Gateway with IAM authorization

### Data Protection
- S3 buckets with encryption at rest
- RDS with encryption at rest
- Neptune with encryption at rest
- TLS/SSL for all data in transit

## Monitoring & Observability

### CloudWatch
- Lambda function logs (retention: 2 weeks)
- AgentCore Runtime logs (retention: 2 weeks)
- Step Functions execution logs
- API Gateway access logs

### Recommended Alarms
- Lambda function errors
- API Gateway 4xx/5xx errors
- RDS/Neptune high CPU utilization
- DynamoDB throttling events

## Next Steps

Once prerequisites are met:
1. Review `DEPLOYMENT.md` for deployment instructions
2. Review `ARCHITECTURE.md` to understand the system architecture
3. Review `COST_ESTIMATION.md` for detailed cost breakdown
4. Follow deployment steps in `DEPLOYMENT.md`
5. If using your own data, see `BYOD_GUIDE.md`

## Troubleshooting

### Common Issues

**Issue**: CDK deployment fails with "Service quota exceeded"
- **Solution**: Request service quota increases in AWS Service Quotas console

**Issue**: Bedrock model access denied
- **Solution**: Enable model access in Bedrock console (see "Amazon Bedrock Setup" above)

**Issue**: AgentCore Runtime not available
- **Solution**: Verify your region supports AgentCore Runtime

**Issue**: VPC creation fails
- **Solution**: Check VPC quota (default is 5 VPCs per region)

**Issue**: Lambda deployment package too large
- **Solution**: CDK handles this automatically with Docker bundling

### Support Resources
- AWS Documentation: https://docs.aws.amazon.com/
- AWS CDK Documentation: https://docs.aws.amazon.com/cdk/
- Amazon Bedrock Documentation: https://docs.aws.amazon.com/bedrock/
- Project Issues: [Your GitHub Issues URL]

## Validation Checklist

Before deployment, verify:
- [ ] AWS account with admin access configured
- [ ] AWS CLI configured and authenticated
- [ ] Node.js 18+ installed
- [ ] AWS CDK installed globally
- [ ] Python 3.12 installed
- [ ] Bedrock access to Claude Sonnet 4.5 enabled
- [ ] Region supports all required services
- [ ] Service quotas sufficient for deployment
- [ ] Budget alert configured (recommended)
- [ ] Read DEPLOYMENT.md deployment guide
- [ ] Read COST_ESTIMATION.md cost guide

Once all items are checked, proceed to `DEPLOYMENT.md`.
