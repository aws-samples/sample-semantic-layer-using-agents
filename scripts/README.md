# Deployment and Setup Scripts

Essential scripts for deploying and configuring the semantic layer infrastructure.

## Scripts Overview

### 1. `validate-deployment.sh`
**Purpose:** Verify infrastructure deployment is complete and healthy
**Usage:**
```bash
./scripts/validate-deployment.sh
```

**What it checks:**
- CloudFormation stack status (CREATE_COMPLETE or UPDATE_COMPLETE)
- RDS Aurora cluster availability
- Neptune cluster endpoint accessibility
- OpenSearch domain status
- Lambda function deployments
- API Gateway endpoints
- S3 buckets creation
- AgentCore Runtime deployments

**When to run:**
- After initial CDK deployment
- After stack updates
- When troubleshooting deployment issues

---

### 2. `load-data-via-jumphost.sh`
**Purpose:** Load Northwind sample data into RDS Aurora via jump host
**Usage:**
```bash
./scripts/load-data-via-jumphost.sh
```

**Prerequisites:**
- Download Northwind SQL files first (see `data/README.md`)
- Files must exist: `data/northwind_ddl.sql` and `data/northwind_data.sql`
- Infrastructure deployed (VPC, RDS, jump host)

**What it does:**
1. Starts Session Manager connection to jump host
2. Copies SQL files to jump host
3. Executes DDL to create database schema
4. Loads sample data
5. Verifies data loaded correctly

**Expected output:**
```
✓ Connected to jump host
✓ Schema created (9 tables)
✓ Data loaded (830 orders, 91 customers, 77 products)
```

---

### 3. `populate_opensearch.py`
**Purpose:** Index documents and products into OpenSearch with vector embeddings
**Usage:**
```bash
AWS_PROFILE=your-profile python3 scripts/populate_opensearch.py
```

**Prerequisites:**
- Infrastructure deployed (OpenSearch domain, Lambda functions)
- Sample documents in `data/unstructured/`
- Bedrock Titan Embeddings access enabled

**What it does:**
1. Discovers OpenSearch endpoint from CloudFormation
2. Reads documents from `data/unstructured/`
3. Generates vector embeddings via Bedrock Titan
4. Creates OpenSearch indices (`documents`, `products`)
5. Indexes documents with metadata and embeddings
6. Queries products from RDS and indexes with embeddings

**Duration:** ~5-10 minutes depending on data volume

---

### 4. `populate_neptune.py`
**Purpose:** Build knowledge graph in Neptune from database schema and entities
**Usage:**
```bash
# Must run from jump host (Neptune is in private subnet)
AWS_DEFAULT_REGION=us-west-2 python3 populate_neptune.py
```

**Prerequisites:**
- Infrastructure deployed (Neptune cluster)
- RDS data loaded
- VPC connectivity (run from jump host or VPN)

**What it does:**
1. Connects to Neptune and RDS
2. Extracts database schema (tables, columns, relationships)
3. Queries entity data (customers, suppliers, products, orders)
4. Creates property graph:
   - Vertices: Entities (Customer, Supplier, Product, Order, etc.)
   - Edges: Relationships (SUPPLIES, ORDERS, CONTAINS, etc.)
5. Adds properties to vertices (names, IDs, attributes)

**Graph structure created:**
```
Supplier --[SUPPLIES]--> Product --[ORDERED_BY]--> Customer
                           |
                      [PART_OF]
                           |
                      OrderDetail --[BELONGS_TO]--> Order
```

**Duration:** ~2-5 minutes

---

## Typical Setup Workflow

After deploying infrastructure with CDK:

```bash
# 1. Verify deployment
./scripts/validate-deployment.sh

# 2. Download Northwind SQL files
cd data
curl -O https://raw.githubusercontent.com/yugabyte/yugabyte-db/master/sample/northwind_ddl.sql
curl -O https://raw.githubusercontent.com/yugabyte/yugabyte-db/master/sample/northwind_data.sql
cd ..

# 3. Load database
./scripts/load-data-via-jumphost.sh

# 4. Populate OpenSearch (requires AWS credentials)
AWS_PROFILE=your-profile python3 scripts/populate_opensearch.py

# 5. Populate Neptune (run from jump host)
# First, connect to jump host via Session Manager
aws ssm start-session --target <instance-id> --profile your-profile
# Then on jump host:
AWS_DEFAULT_REGION=us-west-2 python3 populate_neptune.py
```

---

## Troubleshooting

### "AWS credentials not found"
```bash
# Set AWS profile
export AWS_PROFILE=your-profile

# Or configure credentials
aws configure --profile your-profile
```

### "CloudFormation stack not found"
Verify stack is deployed:
```bash
aws cloudformation describe-stacks --stack-name SemanticLayerStack
```

### "Cannot connect to RDS"
- Check security groups allow traffic from jump host
- Verify RDS cluster status: `aws rds describe-db-clusters`
- Ensure jump host is running: `aws ec2 describe-instances`

### "Neptune connection timeout"
Neptune is in private subnet. Must connect from:
- Jump host (via Session Manager)
- VPN connection to VPC
- Lambda function in same VPC

### "OpenSearch domain unavailable"
Wait 2-3 minutes after deployment for cluster to be ready:
```bash
aws opensearch describe-domain --domain-name <name>
```

---

## Additional Resources

- **[Deployment Guide](../docs/DEPLOYMENT.md)**: Complete deployment instructions
- **[Demo Guide](../docs/DEMO_GUIDE.md)**: Testing and demonstrations
- **[Data README](../data/README.md)**: Sample data details
- **[Architecture Documentation](../docs/ARCHITECTURE.md)**: System design
