# Cost Estimation Guide

This guide provides detailed cost estimates for running the AI-Ready Semantic Layer on AWS.

**Important**: Costs vary significantly based on usage patterns, data volume, and query frequency. These are estimates based on typical usage patterns.

## Table of Contents
- [Quick Summary](#quick-summary)
- [Detailed Cost Breakdown](#detailed-cost-breakdown)
- [Usage Scenarios](#usage-scenarios)
- [Cost Optimization Strategies](#cost-optimization-strategies)
- [Cost Monitoring](#cost-monitoring)

## Quick Summary

### Development/Testing Environment
**Minimal usage** (10 queries/day, 100MB data):
- **~$150-200/month**
- Suitable for: POCs, development, testing

### Production Environment - Light Usage
**Light usage** (100 queries/day, 1GB data):
- **~$300-500/month**
- Suitable for: Small teams, internal tools

### Production Environment - Moderate Usage
**Moderate usage** (1000 queries/day, 10GB data):
- **~$800-1,200/month**
- Suitable for: Medium teams, regular business use

### Production Environment - Heavy Usage
**Heavy usage** (10,000+ queries/day, 100GB+ data):
- **~$2,000-5,000+/month**
- Suitable for: Large teams, mission-critical applications

### Cost Drivers (by impact)

1. **Amazon Neptune**: $100-300/month (always-on database)
2. **Amazon Bedrock**: $50-2,000+/month (varies dramatically by usage)
3. **RDS Aurora Serverless v2**: $30-200/month (ACU-based)
4. **OpenSearch**: $50-200/month (instance-based)
5. **Lambda + AgentCore**: $20-500/month (usage-based)
6. **Other services**: $30-100/month (S3, DynamoDB, etc.)

## Detailed Cost Breakdown

All prices are in USD and based on US-West-2 (Oregon) pricing as of 2025. Prices vary by region.

### 1. Compute Costs

#### AWS Lambda Functions (~25 functions)

**Pricing**:
- $0.20 per 1 million requests
- $0.0000166667 per GB-second

**Estimated Usage** (development):
- 10 queries/day × 30 days = 300 requests/month
- Average duration: 5 seconds
- Average memory: 512 MB
- **Cost**: ~$5/month

**Estimated Usage** (production - moderate):
- 1,000 queries/day × 30 days = 30,000 requests/month
- Average duration: 10 seconds
- Average memory: 1024 MB
- **Cost**: ~$50-100/month

#### Amazon Bedrock AgentCore Runtime (3 runtimes)

**Pricing**: Billed per invocation based on model usage (similar to Bedrock pricing)

**Schema Discovery Agent**:
- Model: Claude Sonnet 4.5
- Input: ~10,000 tokens (schema description)
- Output: ~5,000 tokens (structured response)
- Price per invocation: $0.30-0.45
- Usage: 1-10 invocations/day (cached 24hr)
- **Cost**: $10-50/month

**Entity Discovery Agent**:
- Model: Claude Sonnet 4.5
- Input: ~15,000 tokens (schema + documents)
- Output: ~8,000 tokens (entity catalog)
- Price per invocation: $0.50-0.70
- Usage: 1-10 invocations/day (cached 24hr)
- **Cost**: $15-75/month

**Entity Resolution Agent**:
- Model: Claude Sonnet 4.5
- Input: ~5,000 tokens (entity mentions)
- Output: ~3,000 tokens (resolutions)
- Price per invocation: $0.15-0.25
- Usage: 10-100 invocations/day
- **Cost**: $50-250/month

**Total AgentCore (Development)**: ~$75-100/month
**Total AgentCore (Production)**: ~$150-500/month

#### Amazon Bedrock - Query Processing

**Claude Sonnet 4.5 Pricing**:
- Input: $3.00 per 1M tokens
- Output: $15.00 per 1M tokens

**Estimated Usage** (development):
- 10 queries/day × 30 days = 300 queries/month
- Average input: 5,000 tokens (schema + query)
- Average output: 2,000 tokens (SQL + explanation)
- Input cost: (300 × 5,000 / 1,000,000) × $3.00 = $0.0045
- Output cost: (300 × 2,000 / 1,000,000) × $15.00 = $0.009
- **Total**: ~$0.01/month (negligible with other AgentCore costs)

**Estimated Usage** (production - moderate):
- 1,000 queries/day × 30 days = 30,000 queries/month
- Average input: 8,000 tokens
- Average output: 3,000 tokens
- Input cost: (30,000 × 8,000 / 1,000,000) × $3.00 = $0.72
- Output cost: (30,000 × 3,000 / 1,000,000) × $15.00 = $1.35
- **Total**: ~$2/month

**Estimated Usage** (production - heavy):
- 10,000 queries/day × 30 days = 300,000 queries/month
- Input cost: ~$7.20
- Output cost: ~$13.50
- **Total**: ~$21/month

**Titan Embeddings G1 Pricing**:
- $0.10 per 1M tokens

**Estimated Usage** (development):
- 100 documents × 1,000 tokens each = 100,000 tokens
- **Cost**: $0.01/month (one-time indexing)

**Estimated Usage** (production):
- 10,000 documents × 1,000 tokens each = 10M tokens
- Search queries: 1,000/day × 100 tokens = 3M tokens/month
- **Cost**: $1.00 (indexing) + $0.30/month (queries) = $1.30/month

**Total Bedrock (Development)**: ~$1-5/month
**Total Bedrock (Production - Moderate)**: ~$5-25/month
**Total Bedrock (Production - Heavy)**: ~$50-500/month

### 2. Database Costs

#### RDS Aurora PostgreSQL Serverless v2

**Pricing**:
- $0.12 per ACU-hour (includes I/O)
- Minimum 0.5 ACU, maximum 2 ACU (configurable)
- Storage: $0.10 per GB-month
- Backup storage: $0.021 per GB-month

**Estimated Costs** (development - low usage):
- ACU hours: 0.5 ACU × 24 hours × 30 days = 360 ACU-hours
- Compute: 360 × $0.12 = $43.20
- Storage: 10 GB × $0.10 = $1.00
- Backup: 10 GB × $0.021 = $0.21
- **Total**: ~$45/month

**Estimated Costs** (production - moderate):
- ACU hours: 1 ACU × 24 hours × 30 days = 720 ACU-hours
- Compute: 720 × $0.12 = $86.40
- Storage: 50 GB × $0.10 = $5.00
- Backup: 50 GB × $0.021 = $1.05
- **Total**: ~$92/month

**Estimated Costs** (production - heavy):
- ACU hours: 2 ACU × 24 hours × 30 days = 1,440 ACU-hours
- Compute: 1,440 × $0.12 = $172.80
- Storage: 200 GB × $0.10 = $20.00
- Backup: 200 GB × $0.021 = $4.20
- **Total**: ~$197/month

**Note**: Serverless v2 can auto-pause in development to save costs (not recommended for production).

#### Amazon Neptune

**Pricing**:
- db.r5.large: $0.348 per hour
- Storage: $0.10 per GB-month
- I/O: $0.20 per 1M requests
- Backup storage: $0.021 per GB-month

**Estimated Costs** (all environments - always running):
- Instance: $0.348 × 24 × 30 = $250.56
- Storage (development): 10 GB × $0.10 = $1.00
- Storage (production): 50 GB × $0.10 = $5.00
- I/O (development): ~100K requests × $0.20/1M = $0.02
- I/O (production): ~10M requests × $0.20/1M = $2.00
- **Total (Development)**: ~$252/month
- **Total (Production)**: ~$258/month

**Cost Optimization**: Neptune is the largest fixed cost. Consider:
- Using smaller instance (db.t3.medium) for dev/test: ~$100/month
- Stopping development instances when not in use (manual)
- For production, this is reasonable for the capability provided

#### Amazon OpenSearch Service

**Pricing** (t3.small.search for development):
- Instance: $0.036 per hour
- Storage: $0.135 per GB-month (EBS)

**Estimated Costs** (development):
- Instance: $0.036 × 24 × 30 = $25.92
- Storage: 10 GB × $0.135 = $1.35
- **Total**: ~$27/month

**Pricing** (m5.large.search for production):
- Instance: $0.154 per hour
- Storage: $0.135 per GB-month

**Estimated Costs** (production):
- Instance: $0.154 × 24 × 30 = $110.88
- Storage: 50 GB × $0.135 = $6.75
- **Total**: ~$118/month

#### Amazon ElastiCache Redis

**Pricing** (cache.t3.micro):
- Instance: $0.017 per hour

**Estimated Costs**:
- Instance: $0.017 × 24 × 30 = $12.24
- **Total**: ~$12/month

### 3. Storage Costs

#### Amazon S3

**Pricing**:
- Standard storage: $0.023 per GB-month
- Requests: $0.005 per 1,000 PUT requests
- Requests: $0.0004 per 1,000 GET requests
- Data transfer out: $0.09 per GB (first 10 TB)

**Estimated Costs** (development):
- Storage: 1 GB × $0.023 = $0.023
- Requests: ~10,000 × $0.0004/1,000 = $0.004
- **Total**: ~$0.03/month

**Estimated Costs** (production):
- Storage: 100 GB × $0.023 = $2.30
- Requests: ~1M × $0.0004/1,000 = $0.40
- Data transfer: 10 GB × $0.09 = $0.90
- **Total**: ~$3.60/month

#### Amazon DynamoDB

**Pricing** (On-Demand):
- Write: $1.25 per 1M write request units
- Read: $0.25 per 1M read request units
- Storage: $0.25 per GB-month

**Estimated Costs** (development):
- Writes: 1,000 × $1.25/1M = $0.00125
- Reads: 10,000 × $0.25/1M = $0.0025
- Storage: 0.1 GB × $0.25 = $0.025
- **Total**: ~$0.03/month

**Estimated Costs** (production):
- Writes: 100,000 × $1.25/1M = $0.125
- Reads: 1,000,000 × $0.25/1M = $0.25
- Storage: 1 GB × $0.25 = $0.25
- **Total**: ~$0.63/month

### 4. Networking Costs

#### VPC

**Pricing**:
- NAT Gateway: $0.045 per hour
- NAT Gateway data processing: $0.045 per GB
- VPC endpoints: Free for Gateway endpoints (S3)

**Estimated Costs** (all environments):
- NAT Gateway: $0.045 × 24 × 30 = $32.40
- Data processing (development): 5 GB × $0.045 = $0.23
- Data processing (production): 100 GB × $0.045 = $4.50
- **Total (Development)**: ~$33/month
- **Total (Production)**: ~$37/month

#### API Gateway

**Pricing**:
- $3.50 per million requests
- Data transfer out: $0.09 per GB

**Estimated Costs** (development):
- Requests: 10,000 × $3.50/1M = $0.035
- **Total**: ~$0.04/month

**Estimated Costs** (production):
- Requests: 1,000,000 × $3.50/1M = $3.50
- Data transfer: 10 GB × $0.09 = $0.90
- **Total**: ~$4.40/month

### 5. Other Services

#### AWS Glue

**Pricing**:
- Crawler: $0.44 per DPU-hour (minimum 2 DPUs)
- Data Catalog: First 1M objects stored free, $1.00 per 100,000 objects thereafter
- Requests: First 1M requests free, $1.00 per million thereafter

**Estimated Costs** (development):
- Crawler runs: 1/day × 0.1 hours × 2 DPUs × $0.44 × 30 = $2.64
- Data Catalog: Free (under 1M objects)
- **Total**: ~$3/month

**Estimated Costs** (production):
- Crawler runs: 1/day × 0.1 hours × 2 DPUs × $0.44 × 30 = $2.64
- Data Catalog: Free (under 1M objects)
- **Total**: ~$3/month

#### AWS Step Functions

**Pricing**:
- Standard workflow: $0.025 per 1,000 state transitions

**Estimated Costs** (development):
- Executions: 100 × 10 transitions × $0.025/1,000 = $0.025
- **Total**: ~$0.03/month

**Estimated Costs** (production):
- Executions: 10,000 × 10 transitions × $0.025/1,000 = $2.50
- **Total**: ~$2.50/month

#### CloudWatch

**Pricing**:
- Logs: $0.50 per GB ingested
- Logs storage: $0.03 per GB-month
- Metrics: First 10 custom metrics free, $0.30 per metric thereafter

**Estimated Costs** (all environments):
- Log ingestion: 5 GB × $0.50 = $2.50
- Log storage: 10 GB × $0.03 = $0.30
- Metrics: ~20 custom metrics × $0.30 = $6.00
- **Total**: ~$9/month

#### AWS Secrets Manager

**Pricing**:
- $0.40 per secret per month
- $0.05 per 10,000 API calls

**Estimated Costs**:
- Secrets: 5 × $0.40 = $2.00
- API calls: Negligible
- **Total**: ~$2/month

#### EC2 Instances (Jump Host + UI)

**Pricing** (t3.small):
- Instance: $0.0208 per hour

**Estimated Costs**:
- 2 instances × $0.0208 × 24 × 30 = $29.95
- **Total**: ~$30/month

## Usage Scenarios

### Scenario 1: Development/POC

**Profile**:
- 1-2 developers
- 10 queries per day
- 100 MB database
- 100 documents
- Testing and experimentation

**Monthly Cost Breakdown**:
| Service | Cost |
|---------|------|
| Neptune | $252 |
| RDS Aurora | $45 |
| OpenSearch | $27 |
| Lambda/AgentCore | $15 |
| Bedrock | $5 |
| S3 + DynamoDB | $5 |
| VPC (NAT Gateway) | $33 |
| EC2 (Jump + UI) | $30 |
| Other Services | $20 |
| **TOTAL** | **~$432/month** |

**Optimization Tips**:
- Use db.t3.medium Neptune (~$100/month savings)
- Stop instances when not in use
- Reduce log retention to 3 days

**Optimized Cost**: **~$200-250/month**

### Scenario 2: Production - Light Usage

**Profile**:
- 5-10 users
- 100 queries per day
- 1 GB database
- 1,000 documents
- Business hours only

**Monthly Cost Breakdown**:
| Service | Cost |
|---------|------|
| Neptune | $258 |
| RDS Aurora | $92 |
| OpenSearch | $118 |
| Lambda/AgentCore | $75 |
| Bedrock | $25 |
| S3 + DynamoDB | $10 |
| VPC (NAT Gateway) | $37 |
| EC2 (Jump + UI) | $30 |
| Other Services | $30 |
| **TOTAL** | **~$675/month** |

**Optimization**: Already optimized for this usage level

### Scenario 3: Production - Moderate Usage

**Profile**:
- 20-50 users
- 1,000 queries per day
- 10 GB database
- 10,000 documents
- 24/7 availability

**Monthly Cost Breakdown**:
| Service | Cost |
|---------|------|
| Neptune | $258 |
| RDS Aurora | $92 |
| OpenSearch | $118 |
| Lambda/AgentCore | $150 |
| Bedrock | $75 |
| S3 + DynamoDB | $15 |
| VPC (NAT Gateway) | $37 |
| EC2 (Jump + UI) | $30 |
| Other Services | $40 |
| **TOTAL** | **~$815/month** |

### Scenario 4: Production - Heavy Usage

**Profile**:
- 100+ users
- 10,000+ queries per day
- 100 GB database
- 100,000 documents
- Mission-critical, high availability

**Monthly Cost Breakdown**:
| Service | Cost |
|---------|------|
| Neptune (larger instance) | $500 |
| RDS Aurora (scaled up) | $197 |
| OpenSearch (multi-node) | $250 |
| Lambda/AgentCore | $500 |
| Bedrock | $500 |
| S3 + DynamoDB | $50 |
| VPC (NAT Gateway) | $50 |
| EC2 (Jump + UI) | $30 |
| Other Services | $100 |
| **TOTAL** | **~$2,177/month** |

**Additional Considerations**:
- Add read replicas for RDS (+$90/month per replica)
- Add Neptune replica (+$250/month)
- Multi-AZ OpenSearch (+$250/month)
- Enhanced monitoring (+$30/month)

**Production HA Total**: **~$2,800/month**

## Cost Optimization Strategies

### Immediate Savings (No Impact)

1. **S3 Intelligent-Tiering**
   - Enable for document storage
   - Savings: 30-50% on S3 costs
   - Impact: None (automatic)

2. **DynamoDB On-Demand Billing**
   - Already enabled (no minimum)
   - Savings: vs. Provisioned Capacity
   - Impact: None (automatic)

3. **CloudWatch Log Retention**
   - Reduce from 2 weeks to 3-7 days
   - Savings: 50-70% on logs
   - Impact: Less historical data

4. **VPC Endpoint for S3**
   - Already implemented
   - Savings: NAT Gateway data processing fees
   - Impact: None

### Development Environment Savings

1. **Stop Non-Production Instances**
   - Stop Neptune, RDS, OpenSearch at night/weekends
   - Savings: ~50-60% on database costs
   - Impact: Development downtime

2. **Use Smaller Instances**
   - Neptune: db.t3.medium instead of db.r5.large
   - OpenSearch: t3.small.search
   - Savings: ~$150/month
   - Impact: Lower performance (acceptable for dev)

3. **Auto-Pause RDS**
   - Configure Aurora Serverless v2 to auto-pause
   - Savings: ~70% when idle
   - Impact: Cold start latency

### Production Optimizations

1. **Reserved Instances**
   - 1-year commitment for Neptune, OpenSearch
   - Savings: 30-40%
   - Impact: Upfront commitment

2. **Bedrock Usage Optimization**
   - Cache more aggressively (48-72 hours)
   - Batch operations
   - Use smaller models where appropriate
   - Savings: 40-60% on Bedrock costs
   - Impact: Slightly stale cache data

3. **Query Optimization**
   - Add database indexes
   - Optimize SQL queries
   - Cache frequent queries longer
   - Savings: Reduced RDS ACU usage
   - Impact: Development effort

4. **Document Indexing**
   - Index incrementally (not full reindex)
   - Sample large document sets
   - Use smaller embedding models
   - Savings: 50-70% on embedding costs
   - Impact: None if done correctly

### Long-Term Savings

1. **Right-Size Resources**
   - Monitor usage for 30 days
   - Adjust instance sizes based on actual usage
   - Savings: 20-40%
   - Impact: None if sized correctly

2. **Archive Old Data**
   - Move old documents to S3 Glacier
   - Archive old RDS data to S3
   - Savings: 80-90% on archived data
   - Impact: Slower access to historical data

3. **Optimize Model Usage**
   - Use Claude Haiku for simple queries
   - Use Sonnet 4.5 only for complex reasoning
   - Savings: 50-70% on some queries
   - Impact: Development effort to route correctly

## Cost Monitoring

### Set Up Budget Alerts

```bash
# Create AWS Budget
aws budgets create-budget \
  --account-id ACCOUNT-ID \
  --budget file://budget.json \
  --notifications-with-subscribers file://notifications.json
```

**budget.json**:
```json
{
  "BudgetName": "SemanticLayerMonthly",
  "BudgetLimit": {
    "Amount": "500",
    "Unit": "USD"
  },
  "TimeUnit": "MONTHLY",
  "BudgetType": "COST"
}
```

### Monitor Key Metrics

**Daily Checks**:
- Bedrock API call volume
- Lambda invocation count
- RDS ACU utilization
- Neptune query count

**Weekly Reviews**:
- Cost by service in AWS Cost Explorer
- Unusual spikes or patterns
- Optimization opportunities

**Monthly Analysis**:
- Compare actual vs. estimated costs
- Identify cost trends
- Adjust budgets and alerts

### Cost Anomaly Detection

Enable AWS Cost Anomaly Detection:
- Automatic detection of unusual spending
- Email/SNS alerts
- No additional cost

### Tagging Strategy

Tag all resources for cost allocation:
- `Environment`: dev, staging, prod
- `Project`: semantic-layer
- `Component`: discovery, query, storage
- `Owner`: team-name

View costs by tag in Cost Explorer.

## Cost Calculator

Use this formula to estimate your costs:

```
Monthly Cost =
  (Fixed Costs) +
  (Query-Based Costs × Queries per Month) +
  (Storage Costs × GB of Data)

Fixed Costs (minimum):
  Neptune: $250-500
  RDS Aurora: $45-100
  OpenSearch: $30-120
  NAT Gateway: $35
  EC2 Instances: $30
  TOTAL FIXED: ~$390-785/month

Query-Based Costs (per 1,000 queries):
  Lambda/AgentCore: $2-5
  Bedrock API: $1-10
  TOTAL PER 1K QUERIES: ~$3-15

Storage Costs (per GB):
  S3: $0.023
  RDS: $0.10
  Neptune: $0.10
  OpenSearch: $0.135
  TOTAL PER GB: ~$0.35
```

**Example Calculation**:
- Fixed: $500/month
- 30,000 queries/month: $90-450
- 50 GB data: $17.50
- **Total: $607-967/month**

## Questions?

For specific cost optimization advice or questions about your usage pattern, see:
- AWS Cost Explorer for actual spending
- AWS Trusted Advisor for optimization recommendations
- AWS Support for architecture reviews
- This project's GitHub Issues for community advice

## Next Steps

1. **Before Deployment**:
   - Review this guide carefully
   - Set up AWS Budgets and alerts
   - Understand fixed vs. variable costs

2. **After Deployment**:
   - Monitor costs daily for first week
   - Compare actual vs. estimated
   - Implement optimization strategies

3. **Ongoing**:
   - Review costs weekly
   - Optimize based on actual usage
   - Update estimates as usage grows
