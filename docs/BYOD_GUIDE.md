# Bring Your Own Data (BYOD) Guide

This guide explains how to use the AI-Ready Semantic Layer with your own database and documents instead of the Northwind sample data.

## Table of Contents
- [Overview](#overview)
- [System Capabilities](#system-capabilities)
- [Database Requirements](#database-requirements)
- [Document Requirements](#document-requirements)
- [Configuration Steps](#configuration-steps)
- [Data Loading Process](#data-loading-process)
- [Discovery and Validation](#discovery-and-validation)
- [Troubleshooting](#troubleshooting)

## Overview

The AI-Ready Semantic Layer is **fully data-agnostic** and automatically adapts to your database schema and documents. You don't need to modify any code to use your own data.

### What Gets Discovered Automatically

✅ **Database Schema**: Tables, columns, data types, relationships
✅ **Entity Types**: Business entities from both structured and unstructured data
✅ **Relationships**: Foreign keys and inferred relationships
✅ **Document Entities**: Entity mentions in your documents
✅ **Entity Resolution**: Automatic linking of document mentions to database entities

## System Capabilities

### Supported Data Sources

#### Structured Data
- **Primary**: PostgreSQL-compatible databases
  - PostgreSQL 12+
  - Amazon Aurora PostgreSQL
  - PostgreSQL-compatible databases (CockroachDB, YugabyteDB, etc.)
- **Through RDS Aurora**: The system uses RDS Aurora PostgreSQL Serverless v2

#### Unstructured Data
- **Documents**: PDF, TXT, MD, DOCX
- **Storage**: AWS S3
- **Size**: No hard limit, but consider costs for large datasets

### What The System Discovers

1. **Schema Discovery Agent** analyzes your database:
   - All tables and their columns
   - Data types and constraints
   - Primary and foreign keys
   - Inferred relationships from naming patterns (e.g., `customer_id` → `customers` table)
   - Generates semantic descriptions for SQL generation

2. **Entity Discovery Agent** identifies entities:
   - Entities from database tables (e.g., Customer, Product, Order)
   - Entities mentioned in documents
   - Entity types that appear in both structured and unstructured data
   - Custom extraction prompts for each entity type

3. **Entity Resolution Agent** links data:
   - Matches entity mentions in documents to database records
   - Multi-signal matching (exact, partial, word overlap, similarity)
   - Confidence scores for all matches
   - Flags low-confidence matches for human review

## Database Requirements

### Schema Requirements

#### Minimum Requirements
- At least 1 table with data
- Standard PostgreSQL data types
- UTF-8 encoding

#### Recommended Structure
- **Primary Keys**: Use auto-incrementing integers or UUIDs
- **Foreign Keys**: Name consistently (e.g., `customer_id` references `customers.id`)
- **Naming Conventions**:
  - Tables: plural lowercase (e.g., `customers`, `orders`)
  - Columns: snake_case (e.g., `first_name`, `created_at`)
  - Foreign keys: `{table_singular}_id` (e.g., `customer_id`)

#### Example Schema

```sql
-- Good naming for automatic discovery
CREATE TABLE customers (
    id SERIAL PRIMARY KEY,
    customer_name VARCHAR(100),
    email VARCHAR(100),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),  -- Clear FK relationship
    order_date DATE,
    total_amount DECIMAL(10,2)
);

CREATE TABLE order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    product_id INTEGER REFERENCES products(id),
    quantity INTEGER,
    unit_price DECIMAL(10,2)
);
```

### Data Volume Considerations

| Database Size | Expected Performance | Recommendations |
|---------------|---------------------|-----------------|
| < 1 GB | Excellent | Use serverless v2 minimum (0.5 ACU) |
| 1-10 GB | Good | Scale to 1-2 ACU |
| 10-100 GB | Moderate | Consider 2-4 ACU, add read replicas |
| > 100 GB | Varies | Benchmark performance, optimize queries |

### Unsupported Features

❌ **Not Supported** (yet):
- Multiple databases per deployment (workaround: deploy multiple stacks)
- NoSQL databases (Neptune is for knowledge graph, not primary data)
- MySQL (use PostgreSQL instead)
- Database views (only tables are discovered)
- Materialized views (convert to tables)

## Document Requirements

### Supported Formats

✅ **Fully Supported**:
- Plain text (.txt)
- Markdown (.md)
- PDF (.pdf) - text-based PDFs only
- Microsoft Word (.docx)

⚠️ **Limited Support**:
- Scanned PDFs - requires OCR pre-processing
- Images - requires OCR/image-to-text conversion
- HTML - strip tags or convert to markdown first

### Document Structure

#### Recommended Format

```markdown
# Document Title

**Date**: 2024-01-15
**Author**: John Doe
**Type**: Quality Report

## Summary

This document describes quality issues with [Product Name] shipped to [Customer Name]
on [Date]. The product was manufactured by [Supplier Name].

## Details

The customer reported the following issues:
- Issue 1 description mentioning specific products or entities
- Issue 2 description

## Resolution

Actions taken by [Employee Name] to resolve the issues.
```

#### Best Practices

1. **Entity Mentions**: Use clear, consistent entity names
   - Good: "Alice's Restaurant placed an order for Chai"
   - Avoid: "The customer (see ticket #123) wanted product SKU-001"

2. **Metadata**: Include structured metadata at the top
   - Date, author, document type, related entities
   - Helps with discovery and resolution

3. **Formatting**: Use markdown for structure
   - Headers for sections
   - Lists for structured information
   - Bold/italics for emphasis on entity names

4. **File Naming**: Use descriptive names
   - Good: `quality_report_chai_2024-01-15.md`
   - Avoid: `report123.txt`

### Document Organization

Organize documents in S3 with a clear structure:

```
s3://your-data-bucket/
├── unstructured/
│   ├── quality-reports/
│   │   ├── 2024/
│   │   │   ├── 01/
│   │   │   │   ├── quality_report_chai_20240115.md
│   │   │   │   └── quality_report_queso_20240116.md
│   │   └── ...
│   ├── customer-complaints/
│   │   └── ...
│   ├── supplier-audits/
│   │   └── ...
│   └── policies/
│       └── ...
```

## Configuration Steps

### Step 1: Configure Database Name

Edit `infrastructure/cdk.context.json`:

```json
{
  "databaseName": "your-database-name",
  "@aws-cdk/core:enableStackNameDuplicates": "true",
  "@aws-cdk/core:stackRelativeExports": "true"
}
```

**Important**:
- Use lowercase letters, numbers, and hyphens only
- Start with a letter
- Max 63 characters
- This name is used for: RDS database, Glue catalog, crawler, secrets

### Step 2: Prepare Database Export

Export your PostgreSQL database:

```bash
# Export schema
pg_dump -h your-host -U your-user -d your-database --schema-only > schema.sql

# Export data
pg_dump -h your-host -U your-user -d your-database --data-only > data.sql

# Or export everything
pg_dump -h your-host -U your-user -d your-database > full-dump.sql
```

### Step 3: Prepare Documents

1. Convert documents to supported formats (TXT, MD, PDF, DOCX)
2. Organize into directory structure
3. Optionally, add metadata headers to each document

### Step 4: Deploy Infrastructure

```bash
cd infrastructure
cdk deploy --all
```

This creates:
- RDS Aurora PostgreSQL cluster with your database name
- Glue catalog named `{your-database-name}-catalog`
- All necessary infrastructure

## Data Loading Process

### Step 1: Load Database Schema and Data

Use the jump host to access RDS:

```bash
# Get jump host instance ID from stack outputs
JUMP_HOST_ID=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`JumpHostInstanceId`].OutputValue' \
  --output text)

# Start SSM session
aws ssm start-session --target $JUMP_HOST_ID

# On jump host, get RDS endpoint and credentials
RDS_ENDPOINT=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`RdsEndpoint`].OutputValue' \
  --output text)

SECRET_ARN=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`RdsSecretArn`].OutputValue' \
  --output text)

# Get database password
DB_PASSWORD=$(aws secretsmanager get-secret-value \
  --secret-id $SECRET_ARN \
  --query SecretString \
  --output text | jq -r .password)

# Upload your SQL dump to S3 first (from local machine)
aws s3 cp schema.sql s3://YOUR-DATA-BUCKET/scripts/
aws s3 cp data.sql s3://YOUR-DATA-BUCKET/scripts/

# Download on jump host
aws s3 cp s3://YOUR-DATA-BUCKET/scripts/schema.sql /tmp/
aws s3 cp s3://YOUR-DATA-BUCKET/scripts/data.sql /tmp/

# Load into RDS
PGPASSWORD=$DB_PASSWORD psql -h $RDS_ENDPOINT -U postgres -d YOUR-DATABASE-NAME -f /tmp/schema.sql
PGPASSWORD=$DB_PASSWORD psql -h $RDS_ENDPOINT -U postgres -d YOUR-DATABASE-NAME -f /tmp/data.sql
```

### Step 2: Upload Documents to S3

```bash
# Upload your documents
aws s3 cp your-documents-directory/ \
  s3://YOUR-DATA-BUCKET/unstructured/ \
  --recursive

# Verify upload
aws s3 ls s3://YOUR-DATA-BUCKET/unstructured/ --recursive
```

### Step 3: Run Glue Crawler

Discover your database schema:

```bash
# Get crawler name from stack outputs
CRAWLER_NAME=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`GlueCrawlerName`].OutputValue' \
  --output text)

# Start crawler
aws glue start-crawler --name $CRAWLER_NAME

# Monitor progress
aws glue get-crawler --name $CRAWLER_NAME \
  --query 'Crawler.State' \
  --output text

# Wait for READY state (usually 2-5 minutes)
```

**Verify**: Check Glue console > Databases > your-catalog > Tables

### Step 4: Run Discovery Agents

The discovery agents will automatically analyze your data:

```bash
# Get API URL
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text)

# 1. Discover schema
curl -X POST "${API_URL}v3/discover/schema" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "database_name": "your-database-name-catalog"
  }'

# 2. Discover entities
curl -X POST "${API_URL}v3/discover/entities" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "database_name": "your-database-name-catalog",
    "data_bucket": "YOUR-DATA-BUCKET",
    "prefix": "unstructured/"
  }'
```

### Step 5: Populate Knowledge Graph

Load discovered entities into Neptune:

```bash
# Invoke Neptune populator
aws lambda invoke \
  --function-name SemanticLayerStack-NeptunePopulator \
  --payload '{"database_name": "your-database-name-catalog"}' \
  /tmp/neptune-response.json

# Check result
cat /tmp/neptune-response.json
```

### Step 6: Index Documents

Create vector embeddings for semantic search:

```bash
# Setup OpenSearch index
curl -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "action": "setup_index",
    "index_name": "documents"
  }'

# Index documents
curl -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "action": "index_s3_documents",
    "prefix": "unstructured/",
    "index_name": "documents"
  }'
```

## Discovery and Validation

### Validate Schema Discovery

```bash
# Query discovered schema
curl -X POST "${API_URL}v3/discover/schema" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "database_name": "your-database-name-catalog",
    "invalidate_cache": true
  }' | jq .

# Expected output:
# {
#   "success": true,
#   "result": {
#     "tables": [...],
#     "relationships": [...],
#     "sql_prompt": "..."
#   }
# }
```

### Validate Entity Discovery

```bash
# Query discovered entities
curl -X POST "${API_URL}v3/discover/entities" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "database_name": "your-database-name-catalog",
    "data_bucket": "YOUR-DATA-BUCKET",
    "prefix": "unstructured/",
    "invalidate_cache": true
  }' | jq .

# Expected output:
# {
#   "success": true,
#   "result": {
#     "entity_types": [...],
#     "structured_entities": [...],
#     "document_entity_patterns": [...]
#   }
# }
```

### Test Entity Resolution

```bash
# Test resolving entity mentions
curl -X POST "${API_URL}v3/discover/resolve" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "database_name": "your-database-name-catalog",
    "data_bucket": "YOUR-DATA-BUCKET",
    "entity_mentions": [
      {
        "type": "YourEntityType",
        "text": "Example Entity Name",
        "source": "test_document.md"
      }
    ],
    "confidence_threshold": 0.7
  }' | jq .

# Expected output:
# {
#   "success": true,
#   "result": {
#     "resolutions": [...],
#     "unresolved": [...],
#     "stats": {...}
#   }
# }
```

### Test Semantic Search

```bash
# Search for entities
curl -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:REGION:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "your search query",
    "index_name": "documents",
    "limit": 5,
    "similarity_threshold": 0.5
  }' | jq .
```

## Troubleshooting

### Common Issues

#### Schema Not Discovered

**Symptoms**: Glue crawler completes but no tables found

**Solutions**:
1. Verify database credentials in Secrets Manager
2. Check Glue connection can reach RDS
3. Verify security group rules allow Glue → RDS
4. Check CloudWatch logs for Glue crawler errors

#### Entity Discovery Returns Empty Results

**Symptoms**: Entity Discovery agent returns no entities

**Solutions**:
1. Verify Glue crawler found tables
2. Check S3 documents are uploaded correctly
3. Verify schema discovery completed successfully
4. Check CloudWatch logs for discovery agent

#### Entity Resolution Low Confidence

**Symptoms**: Many entity mentions flagged for human review

**Solutions**:
1. **Improve entity naming**: Use consistent names in documents
2. **Add context**: Include more entity attributes in mentions
3. **Lower threshold**: Try 0.5 or 0.6 instead of 0.7
4. **Review unresolved**: Check why matches failed

#### Documents Not Indexed

**Symptoms**: Semantic search returns no results

**Solutions**:
1. Verify documents uploaded to S3
2. Check document formats are supported
3. Review OpenSearch index creation logs
4. Verify Bedrock embeddings model access

### Performance Optimization

#### Large Databases (> 10 GB)

1. **Scale RDS**: Increase ACU to 2-4
2. **Add Indexes**: Create indexes on frequently queried columns
3. **Partition Tables**: Consider table partitioning for very large tables
4. **Read Replicas**: Add read replicas for query-heavy workloads

#### Many Documents (> 1000)

1. **Batch Processing**: Index documents in batches
2. **Parallel Processing**: Use Step Functions for parallel indexing
3. **Incremental Updates**: Only index new/changed documents
4. **Separate Indexes**: Use multiple OpenSearch indexes by category

#### Slow Discovery

1. **Cache Results**: Discovery agents cache for 24 hours
2. **Sampling**: For entity discovery, sample documents instead of all
3. **Async Processing**: Use Step Functions for long-running discovery

### Data Quality Tips

#### Improve Schema Discovery

1. **Use Foreign Keys**: Define explicit FK relationships
2. **Consistent Naming**: Follow naming conventions
3. **Add Comments**: PostgreSQL column comments are discovered
4. **Avoid Abbreviations**: Use clear, full names

#### Improve Entity Resolution

1. **Canonical Names**: Use the same entity name in DB and documents
2. **Include IDs**: Mention entity IDs when possible
3. **Add Aliases**: Include common variations in documents
4. **Structured Metadata**: Add entity references in document headers

#### Improve Semantic Search

1. **Rich Content**: Include context around entity mentions
2. **Consistent Terminology**: Use domain-specific terminology consistently
3. **Document Structure**: Use markdown headers and lists
4. **Keywords**: Include relevant keywords naturally

## Next Steps

After successfully loading your data:

1. ✅ **Test all endpoints**: Run validation tests above
2. ✅ **Monitor performance**: Check CloudWatch metrics
3. ✅ **Review entity resolutions**: Check low-confidence matches
4. ✅ **Optimize queries**: Add indexes if queries are slow
5. ✅ **Set up automation**: Configure automatic document indexing
6. ✅ **Document your schema**: Add to project documentation
7. ✅ **Train users**: Create user guides for your specific data

## Example: E-commerce Database

Here's a complete example for an e-commerce database:

### 1. Schema Structure

```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255),
    name VARCHAR(100),
    created_at TIMESTAMP
);

CREATE TABLE products (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(50),
    name VARCHAR(255),
    description TEXT,
    price DECIMAL(10,2),
    category VARCHAR(100)
);

CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    order_date TIMESTAMP,
    status VARCHAR(50),
    total DECIMAL(10,2)
);

CREATE TABLE order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    product_id INTEGER REFERENCES products(id),
    quantity INTEGER,
    price DECIMAL(10,2)
);
```

### 2. Sample Documents

```markdown
# Customer Complaint - Order #12345

**Date**: 2024-01-15
**Customer**: john.doe@example.com
**Product**: Wireless Mouse Pro

## Issue

Customer John Doe reported that the Wireless Mouse Pro received in Order #12345
was defective. The left button stopped working after 2 days of use.

## Resolution

Replacement sent via Order #12346. Customer satisfied.
```

### 3. Discovery Results

The system will automatically discover:
- **Entities**: User, Product, Order, OrderItem
- **Relationships**: Order → User, OrderItem → Order, OrderItem → Product
- **Document Mentions**: "John Doe", "Wireless Mouse Pro", "Order #12345"
- **Resolutions**: Links document mentions to actual DB records

### 4. Query Capabilities

After discovery, you can ask:
- "Show me all complaints about Wireless Mouse Pro"
- "What products did John Doe order?"
- "Find similar issues to Order #12345"
- "Which products have the most complaints?"

The system automatically generates SQL, searches documents, and combines results!
