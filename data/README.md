# Sample Data for AI-Ready Semantic Layer

## Structured Data: Northwind Database

This project uses the Northwind database for structured data demonstrations. The SQL files are not included in the repository due to licensing considerations.

### Download Northwind Database

**Source**: [Yugabyte YugabyteDB Samples](https://github.com/yugabyte/yugabyte-db/tree/master/sample)

**Required files**:
1. `northwind_ddl.sql` - Database schema (tables, relationships, constraints)
2. `northwind_data.sql` - Sample data (customers, products, orders, etc.)

**Download instructions**:

```bash
# Navigate to the data directory
cd data

# Download the DDL (schema)
curl -O https://raw.githubusercontent.com/yugabyte/yugabyte-db/master/sample/northwind_ddl.sql

# Download the data
curl -O https://raw.githubusercontent.com/yugabyte/yugabyte-db/master/sample/northwind_data.sql
```

**Alternative**: Download manually from GitHub:
- DDL: https://raw.githubusercontent.com/yugabyte/yugabyte-db/master/sample/northwind_ddl.sql
- Data: https://raw.githubusercontent.com/yugabyte/yugabyte-db/master/sample/northwind_data.sql

### Verify Downloads

After downloading, verify the files exist:

```bash
ls -lh northwind_*.sql
```

You should see two files:
- `northwind_ddl.sql` (~11 KB) - Database schema
- `northwind_data.sql` (~600 KB) - Sample data

### Load Into Database

Once downloaded, use the deployment scripts to load the data:

```bash
# From project root
./scripts/load-data-via-jumphost.sh
```

This script will:
1. Connect to RDS Aurora via the jump host
2. Execute `northwind_ddl.sql` to create tables
3. Execute `northwind_data.sql` to populate data
4. Verify the data was loaded correctly

## Unstructured Data: Sample Documents

Sample unstructured documents are included in the `unstructured/` directory:

```
unstructured/
├── customer-complaint-queso.txt
├── customer-service-response.txt
├── dairy-storage-guide.md
├── holiday-marketing-campaign.md
├── q3-quality-audit.md
└── supplier-agreement-cooperativa.txt
```

These documents demonstrate:
- **Customer complaints**: Product quality issues
- **Quality audits**: Internal investigation reports
- **Marketing campaigns**: Product promotions
- **Supplier agreements**: Business contracts
- **Process guides**: Operational procedures

### Upload to S3

After deployment, upload documents to S3:

```bash
# Get the data bucket name
BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)

# Upload all documents
aws s3 cp unstructured/ s3://$BUCKET/unstructured/ --recursive
```

### Automatic Processing

When documents are uploaded to S3, the system automatically:
1. Extracts text (via Textract for PDFs/images)
2. Identifies entities (via Amazon Comprehend)
3. Generates vector embeddings (via Bedrock Titan)
4. Indexes in OpenSearch
5. Links entities to database records (via Entity Resolution Agent)

## Using Your Own Data

To use your own data instead of Northwind:

1. **Database**: See [BYOD Guide](../docs/BYOD_GUIDE.md) for PostgreSQL requirements
2. **Documents**: Upload any PDF, TXT, MD, DOCX, or DOC files to S3
3. **Configuration**: Update `infrastructure/cdk.context.json` with your database name

The system will automatically discover your schema, extract entities, and build the knowledge graph.

## Data Schema Overview

The Northwind database includes:

**Core Entities**:
- **Customers** (91 records): Companies that place orders
- **Suppliers** (29 records): Product suppliers
- **Products** (77 records): Items for sale
- **Orders** (830 records): Customer purchases
- **Employees** (9 records): Company staff

**Relationships**:
- Products → Suppliers (many-to-one)
- Orders → Customers (many-to-one)
- Orders → Employees (many-to-one)
- OrderDetails → Products (many-to-one)
- OrderDetails → Orders (many-to-one)

**Categories**:
- Beverages
- Condiments
- Confections
- Dairy Products
- Grains/Cereals
- Meat/Poultry
- Produce
- Seafood

This rich dataset enables demonstrations of:
- Cross-domain queries (database + documents)
- Supply chain analysis (supplier → product → order → customer)
- Semantic search (finding products by description, not keywords)
- Entity resolution (linking document mentions to database records)

## Additional Resources

- **[Deployment Guide](../docs/DEPLOYMENT.md)**: Complete deployment instructions
- **[BYOD Guide](../docs/BYOD_GUIDE.md)**: Using your own data
- **[Demo Guide](../docs/DEMO_GUIDE.md)**: Example queries and use cases
- **[Architecture Documentation](../docs/ARCHITECTURE.md)**: How data flows through the system
