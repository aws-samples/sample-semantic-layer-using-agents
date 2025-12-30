# Northwind Unstructured Data Collection

This directory contains synthetic unstructured data that complements the structured Northwind database. These documents are designed to demonstrate the semantic layer's ability to connect structured and unstructured data through relationships and context.

## Directory Structure

```
unstructured/
├── product-docs/           # Product specifications, guides, and documentation
├── emails/                 # Customer and internal communications
├── quality-reports/        # Quality audit reports and metrics
├── marketing/             # Marketing campaigns and materials
└── vendor-communications/ # Supplier contracts and correspondence
```

## Document Inventory

### Product Documentation (product-docs/)

1. **chai-tea-product-spec.md**
   - Product ID: 1 (Chai)
   - Complete product specification with ingredients, quality standards, market performance
   - Links to: Products, Suppliers (Exotic Liquids), Categories (Beverages)

2. **dairy-products-storage-guide.md**
   - Operations manual for dairy product handling
   - References multiple Product IDs: 11, 12, 69, 72, 83, 63
   - Links to: Quality procedures, Customer complaints, Temperature monitoring

### Email Communications (emails/)

3. **customer-complaint-queso-cabrales.md**
   - From: Maria Anders (Customer: Alfreds Futterkiste)
   - Order: #10692
   - Product: Queso Cabrales (Product ID: 11)
   - Links to: Customers, Orders, Products, Quality issues

4. **customer-service-response-queso.md**
   - From: Janet Leverling (Employee)
   - Response to complaint above
   - Links to: Employees, Customers, Orders, Quality actions

5. **vendor-price-increase-notification.md**
   - From: Mayumi Ohno (Supplier: Tokyo Traders)
   - Products affected: Ikura (10), Konbu (13), Carnarvon Tigers (18)
   - Links to: Suppliers, Products, Pricing changes

### Quality Reports (quality-reports/)

6. **q3-2024-quality-audit.md**
   - Comprehensive quarterly quality audit
   - References 30+ Product IDs across all categories
   - Links to: Products, Suppliers, Customers, Quality metrics, Complaints
   - Contains: Performance ratings, complaint analysis, supplier ratings

### Marketing Materials (marketing/)

7. **holiday-2024-campaign-brief.md**
   - Complete holiday marketing campaign plan
   - Features 20+ Product IDs in gift basket collections
   - Links to: Products, Sales targets, Customers, Marketing channels
   - Contains: Budget, metrics, promotional calendar

### Vendor Communications (vendor-communications/)

8. **exotic-liquids-supply-agreement.md**
   - Supplier: Exotic Liquids
   - Products: Chai (1), Aniseed Syrup (3), Cajun Seasoning (4)
   - Links to: Suppliers, Products, Pricing, Quality standards, Employees

## Key Relationships to Northwind Database

### Product Linkages
The documents reference the following Product IDs from the Northwind database:

**Beverages:** 1 (Chai), 2 (Chang), 3 (Aniseed Syrup), 35 (Steeleye Stout), 76 (Lakkalikööri)

**Dairy:** 11 (Queso Cabrales), 12 (Queso Manchego), 60 (Camembert), 63 (Raclette), 69 (Gorgonzola), 72 (Mozzarella)

**Seafood:** 9 (Gravad lax), 10 (Ikura), 13 (Konbu), 18 (Carnarvon Tigers), 40 (Boston Crab Meat), 58 (Escargots), 73 (Röd Kaviar)

**Confections:** 16 (Pavlova), 19 (Teatime Chocolate Biscuits), 25 (Gumbär)

**Condiments:** 4 (Cajun Seasoning), 6 (Boysenberry Spread), 8 (Northwoods Cranberry Sauce), 15 (Vegie-spread), 61 (Sauerkraut), 77 (Frankfurter Soße)

### Customer Linkages
- **Alfreds Futterkiste** (Customer ID: ALFKI) - Maria Anders
- References to order #10692, #10643, #10658

### Supplier Linkages
- **Exotic Liquids** (Supplier ID: 1) - Charlotte Cooper
- **Tokyo Traders** (Supplier ID: 4) - Mayumi Ohno
- Multiple other suppliers referenced in quality reports

### Employee Linkages
- **Janet Leverling** - Customer Service Manager
- **Steven Buchanan** - Quality Assurance Director
- **Laura Callahan** - Procurement/Marketing Manager
- **Andrew Fuller** - VP Operations
- **Anne Dodsworth** - Marketing Director
- **Michael Suyama** - Sales Director

### Order Linkages
- Order #10692 (Queso Cabrales quality issue)
- Order #10643 (Queso Manchego - successful)
- Order #10658 (Gorgonzola - successful)

## Semantic Relationships

These documents create rich semantic relationships that can be explored:

### Quality to Products to Customers
- Quality reports → Product performance → Customer complaints → Orders
- Example: Track Queso Cabrales issues across quality reports, emails, and customer orders

### Suppliers to Products to Pricing
- Supply agreements → Product pricing → Marketing campaigns
- Example: Tokyo Traders price increase → Affected products → Holiday campaign pricing strategy

### Employees to Departments to Processes
- Employee communications → Departmental procedures → Quality standards
- Example: Janet's customer service response → QA procedures → Temperature monitoring upgrades

### Marketing to Products to Sales
- Campaign briefs → Featured products → Sales targets → Historical performance
- Example: Holiday campaign → Gift basket products → Q3 quality performance

## Use Cases for Semantic Layer Demonstration

### 1. Cross-Domain Queries
**Question:** "Which products mentioned in customer complaints also appear in the holiday marketing campaign?"

**Answer involves:**
- Parsing emails for product mentions
- Extracting product IDs from marketing brief
- Joining with complaints data
- Result: Queso Cabrales (11) appears in both

### 2. Relationship Discovery
**Question:** "What's the connection between Maria Anders and Steven Buchanan?"

**Answer involves:**
- Maria filed complaint about Product 11
- Steven's quality report addresses Product 11 issues
- Both reference Order #10692
- Relationship: Customer complaint → Quality investigation

### 3. Temporal Analysis
**Question:** "How did the September cold chain incident impact Q3 performance and Q4 planning?"

**Answer involves:**
- Email dated Sept 28 (complaint)
- Quality report Q3 (incident documented)
- Marketing campaign (Nov 1 launch with new monitoring)
- Timeline: Incident → Root cause → Corrective action → Campaign assurance

### 4. Sentiment Analysis
**Question:** "What's the sentiment around dairy products across different document types?"

**Answer involves:**
- Email: Negative (complaint)
- Quality report: Mixed (issues but corrective actions)
- Marketing: Positive (featured in holiday campaign)
- Supply agreement: Positive (strong partnership)

### 5. Entity Extraction and Linking
**Question:** "Find all mentions of 'temperature' or 'cold chain' across documents."

**Answer involves:**
- Storage guide: Temperature requirements
- Complaint email: 48°F delivery temperature
- Service response: Refrigeration failure details
- Quality report: IoT monitoring implementation
- Links to: Products affected, corrective actions, costs

## Loading into S3

To upload these documents to your S3 data bucket:

```bash
# Get the bucket name from CloudFormation outputs
BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text --profile oregon)

# Upload all unstructured documents
aws s3 cp data/unstructured/ s3://$BUCKET/unstructured/ \
  --recursive --profile oregon

# Verify upload
aws s3 ls s3://$BUCKET/unstructured/ --recursive --profile oregon
```

## Processing for Semantic Layer

Once loaded into S3, these documents can be:

1. **Extracted** - Use Amazon Textract to extract text
2. **Analyzed** - Use Amazon Comprehend for entity extraction
3. **Embedded** - Use Amazon Bedrock Titan for vector embeddings
4. **Indexed** - Store in OpenSearch for semantic search
5. **Linked** - Connect entities to Neptune graph database
6. **Queried** - Access via MCP agents for AI-powered discovery

## Sample Queries

```python
# Discover products with quality issues mentioned in documents
semantic_search("quality problems dairy products")

# Find customer sentiment about specific product
discover_entities("Queso Cabrales customer feedback")

# Trace lineage from complaint to resolution
trace_relationships("Maria Anders complaint resolution")

# Multi-hop reasoning across structured and unstructured data
query_ontology("products with complaints AND mentioned in marketing campaigns")
```

## Document Metadata

Each document includes:
- **Creation date** - When the document was created
- **Document type** - Category and purpose
- **Related entities** - Product IDs, Customer IDs, Employee names
- **Keywords** - For semantic search and classification
- **Relationships** - Explicit links to database records

## Future Additions

Planned additions to the unstructured data collection:
- Product catalogs (PDF format)
- Safety data sheets (regulatory compliance)
- Training materials (employee procedures)
- Market research reports (competitive analysis)
- Customer feedback surveys (satisfaction data)
- Shipping manifests (logistics documentation)

---

**Last Updated:** October 1, 2024
**Maintainer:** Semantic Layer Team
**Contact:** semantic-layer@northwind.com
