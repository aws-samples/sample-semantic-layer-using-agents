# Demo Guide

## Quick Start

Run automated tests to see the semantic layer in action immediately:

```bash
# Comprehensive test suite via API Gateway
./scripts/test_semantic_integration.sh

# Direct orchestrator testing (bypasses API Gateway timeout)
AWS_PROFILE=your-profile python3 scripts/test_orchestrator_direct.py

# Full interactive demo
AWS_PROFILE=your-profile python3 scripts/demo_semantic_layer.py
```

---

## Individual API Tests (Copy & Paste)

Set your API URL:
```bash
export API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text)
```

### Test 1: Semantic Product Search 🔍

Find products by meaning, not keywords:

```bash
curl -s -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "European dairy cheese products",
    "index_name": "products",
    "limit": 5
  }' | jq '.'
```

**What to look for:** Products with "Queso", "Camembert", "Raclette" even though the query doesn't mention these specific names.

**Why this matters:** Traditional keyword search would miss these products. Semantic search understands that "dairy cheese" relates to these specific product names based on meaning, not text matching.

---

### Test 2: Supply Chain Graph Traversal 🕸️

Trace relationships from supplier to customer:

```bash
curl -s -X POST "${API_URL}v3/reasoning" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "action": "query_graph",
    "entity": "Queso Cabrales",
    "depth": 3
  }' | jq '.'
```

**What to look for:**
- Supplier: "Cooperativa de Quesos 'Las Cabras'"
- Product: "Queso Cabrales"
- Orders: Multiple order IDs
- Customers: Companies that purchased the product

**Why this matters:** Traditional SQL JOINs only go one direction. Graph traversal follows relationships naturally in any direction, revealing the complete supply chain path.

---

### Test 3: Document Search 📄

Find unstructured content semantically:

```bash
curl -s -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "quality issues customer complaints problems",
    "index_name": "documents",
    "limit": 5
  }' | jq '.'
```

**What to look for:** Documents about quality even if they use different words like "defects", "concerns", "feedback", "audit findings".

**Why this matters:** Business documents use varied terminology. Semantic search finds all relevant documents regardless of specific word choices.

---

### Test 4: Natural Language to SQL 📊

Query structured data without writing SQL:

```bash
curl -s -X POST "${API_URL}v3/query" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "query": "Show top 5 cheese products by order volume with supplier information"
  }' | jq '.'
```

**What to look for:** The system automatically:
1. Understands "cheese products" means filtering by category
2. Generates SQL with appropriate JOINs
3. Groups and orders results correctly
4. Returns formatted data

**Why this matters:** Business users can query data without SQL expertise. The AI translates natural language into optimized database queries.

---

### Test 5: Cross-Domain Integration 🎯

Combine all three data sources for complete context:

**Step 1 - Find relevant documents:**
```bash
curl -s -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "Queso Cabrales quality supplier",
    "index_name": "documents",
    "limit": 3
  }' | jq '.results'
```

**Step 2 - Trace relationships:**
```bash
curl -s -X POST "${API_URL}v3/reasoning" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "action": "query_graph",
    "entity": "Queso Cabrales",
    "depth": 2
  }' | jq '.graph'
```

**Step 3 - Get business metrics:**
```bash
curl -s -X POST "${API_URL}v3/query" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "query": "Total revenue from Queso Cabrales orders"
  }' | jq '.results'
```

**What to look for:** Three different data sources all providing complementary context about the same product:
- **Documents**: Qualitative context (complaints, quality reports)
- **Graph**: Relationships (suppliers, customers, orders)
- **Database**: Quantitative metrics (revenue, order counts)

---

## The "Wow" Moment: Semantic vs. Keyword

Demonstrate the power of semantic understanding:

**Traditional keyword search** (misses relevant results):
```bash
curl -s -X POST "${API_URL}v3/query" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "query": "SELECT product_name FROM products WHERE product_name LIKE '\''%creamy%'\'' OR product_name LIKE '\''%smooth%'\''"
  }' | jq '.results | length'
```
**Result:** Probably zero matches 🤷

**Semantic search** (understands meaning):
```bash
curl -s -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "creamy smooth texture",
    "index_name": "products",
    "limit": 5
  }' | jq '.results[].product_name'
```
**Result:** Relevant products even though descriptions don't contain those exact words! ✨

---

## Business Scenarios

### 🎯 Scenario 1: Supply Chain Risk Analysis

**Business Question:** "Are there any quality issues with our products, and which suppliers might be affected?"

**Traditional Approach:**
- Query database for products ❌ (no quality info in structured data)
- Search documents for "quality" ❌ (too many results, no context)
- Manually connect the dots ❌ (time-consuming, error-prone)

**Semantic Layer Solution:**

```bash
# 1. Find quality-related documents
curl -X POST "${API_URL}v3/embeddings" -d '{
  "action": "semantic_search",
  "query": "quality issues defects customer complaints",
  "index_name": "documents",
  "limit": 5
}'

# 2. Extract product mentions and trace to suppliers
curl -X POST "${API_URL}v3/reasoning" -d '{
  "action": "query_graph",
  "entity": "Queso Cabrales",
  "depth": 3
}'

# 3. Get business impact metrics
curl -X POST "${API_URL}v3/query" -d '{
  "query": "Total revenue from Queso Cabrales in last 6 months"
}'
```

**Result:** Complete picture in seconds:
- Products mentioned in quality documents
- Suppliers who provide those products
- Customers who ordered them
- Revenue at risk

**Value:** What would take hours of manual investigation now takes seconds with automatic cross-referencing.

---

### 🎯 Scenario 2: Customer Intelligence

**Business Question:** "Which customers ordered products from suppliers mentioned in complaint documents?"

**Why It's Hard Traditionally:**
- Complaints are in unstructured documents (Word, PDF, text)
- No direct link between documents and database
- Would require manual reading and cross-referencing

**Semantic Layer Solution:**

The agent orchestrator handles the complexity:

```bash
curl -X POST "${API_URL}v3/orchestrate/start" -d '{
  "query": "Find customers who ordered products from suppliers mentioned in complaint documents"
}'
```

**The Magic Behind the Scenes:**
1. **Semantic search** finds documents about complaints
2. **Entity extraction** identifies supplier mentions using NLP
3. **Graph traversal** finds products from those suppliers
4. **Graph + SQL** finds orders with those products
5. **Structured query** identifies the customers
6. **Synthesis** combines everything into a comprehensive answer

**Value:** Impossible to do manually at scale. The semantic layer automatically discovers connections across data silos.

---

### 🎯 Scenario 3: Multi-Hop Reasoning

**Business Question:** "Show me the complete journey from supplier to customer for Queso Cabrales, including any documents mentioning anything in the chain"

**Visualization:**
```
Cooperativa de Quesos (Supplier)
    ↓ supplies
Queso Cabrales (Product)
    ↓ in_order
Order #12345
    ↓ placed_by
QUICK-Stop (Customer)

Documents:
  📄 "Quality control report mentions Queso Cabrales"
  📄 "Customer feedback from QUICK-Stop"
```

**Command:**
```bash
curl -X POST "${API_URL}v3/reasoning" -d '{
  "action": "query_graph",
  "entity": "Queso Cabrales",
  "depth": 4,
  "include_documents": true
}'
```

**Why This Matters:**
- Traditional JOIN: Only goes one direction
- Graph traversal: Follows relationships naturally in any direction
- Document integration: Adds qualitative context to quantitative data
- Real-time: No ETL pipeline needed

---

### 🎯 Scenario 4: Semantic Product Discovery

**Business Question:** "Find products similar to what the customer described: 'something creamy from Europe for a cheese board'"

**Traditional Search:**
```sql
SELECT * FROM products
WHERE product_name LIKE '%cheese%'
  AND country LIKE '%Europe%'
```
❌ Misses products described differently
❌ No understanding of "creamy" or "cheese board"

**Semantic Search:**
```bash
curl -X POST "${API_URL}v3/embeddings" -d '{
  "action": "semantic_search",
  "query": "creamy European cheese perfect for cheese board",
  "index_name": "products",
  "limit": 10
}'
```

**Results:**
- Queso Cabrales (Spain) ✅
- Camembert Pierrot (France) ✅
- Raclette Courdavault (France) ✅
- Mascarpone Fabioli (Italy) ✅

Even though descriptions don't contain "creamy" or "cheese board"!

**Value:** Customers describe products in their own words. Semantic search matches intent, not exact text.

---

### 🎯 Scenario 5: Root Cause Analysis

**Business Question:** "Sales dropped 40% for Product X. Why?"

**Data Sources:**
- **Structured:** Sales data shows the drop
- **Unstructured:** Quality report mentions defect
- **Graph:** Links product to specific supplier

**Investigation Flow:**

```bash
# 1. Confirm sales trend (structured)
curl -X POST "${API_URL}v3/query" -d '{
  "query": "Show daily sales trend for Queso Cabrales over last 90 days"
}'

# 2. Find documents mentioning the product (semantic)
curl -X POST "${API_URL}v3/embeddings" -d '{
  "action": "semantic_search",
  "query": "Queso Cabrales quality issues problems",
  "index_name": "documents"
}'

# 3. Trace to supplier (graph)
curl -X POST "${API_URL}v3/reasoning" -d '{
  "action": "query_graph",
  "entity": "Queso Cabrales",
  "relationship_types": ["supplied_by"]
}'
```

**The Answer:** Quality report (2 weeks ago) → Mentions defect → From Supplier X → Sales dropped after report

**Value:**
- **Without Semantic Layer:** Days of manual investigation
- **With Semantic Layer:** Answer in seconds with full evidence trail

---

## Presentation Guide

Use this guide when demonstrating the semantic layer to stakeholders.

### Act 1: The Problem (1 minute)

**Opening Statement:**
"Imagine you're a product manager investigating a customer complaint. Traditionally, you'd need to search emails, look up products in the database, find supplier information, check quality reports, and manually connect all these pieces. This takes hours or days. Our semantic layer does this in seconds."

**Show:** Simple diagram with disconnected data sources

---

### Act 2: Simple Query (1 minute)

**Demo:** Natural language to SQL
```
Query: "Show me all dairy products from European suppliers"
```

**Key Points:**
- No SQL required
- System understands "dairy products" means category filtering
- Automatically joins products and suppliers tables
- Filters for European countries

---

### Act 3: Finding Unstructured Data (1 minute)

**Demo:** Semantic document search
```
Search: "customer complaints about product quality"
```

**Key Points:**
- Not just keyword matching - semantic understanding
- Finds documents using words like "defects", "concerns", "feedback"
- Vector embeddings capture meaning

---

### Act 4: The Connection (2 minutes)

**Demo:** Graph visualization
```
Query: "Show relationships for Queso Cabrales"
```

**The Story:**
1. **Product**: Queso Cabrales (Product ID: 11)
2. **Supplier**: Cooperativa de Quesos in Spain
3. **Customer**: Maria Anders (Alfreds Futterkiste) ordered it
4. **Problem**: Customer complaint about temperature during delivery
5. **Investigation**: Steven Buchanan (Quality Manager) investigated
6. **Resolution**: Q3 Quality Audit documented the cold chain failure

**Key Point:** All these connections exist in the knowledge graph, combining structured database relationships with entities extracted from documents using AI.

---

### Act 5: Complex Query (2 minutes)

**Demo:** Agent orchestration
```
Query: "Which products mentioned in customer complaints are supplied by European suppliers, and what were the quality issues?"
```

**Show:** Real-time progress updates as the agent works

**Key Points:**
1. Searching documents for complaints
2. Extracting product names with AI
3. Querying database for supplier information
4. Traversing knowledge graph for relationships
5. Synthesizing comprehensive answer

**Result Example:**
- Queso Cabrales from Spain
- Quality issue: Cold chain failure (48°F delivery)
- Customer: Maria Anders
- Resolution: New IoT temperature monitoring implemented

---

### Act 6: The Value (1 minute)

**Before/After Comparison:**

**Before:**
- Hours of manual searching
- Disconnected data silos
- No relationship visibility
- Requires SQL expertise
- Missed connections

**After:**
- Seconds for complex queries
- Unified semantic layer
- Automatic relationship discovery
- Natural language interface
- AI-powered insights

---

## Key Messages

### For Technical Audiences (Developers/Architects)

**Emphasize:**
- Architecture: Aurora, Neptune, OpenSearch, Bedrock
- API integration patterns and SigV4 authentication
- Strands framework and Claude Sonnet 4.5
- Graph query patterns and optimization
- Scalability with AWS-native services

**Show:**
- API endpoints and service integration
- Real CloudWatch logs
- Performance metrics
- Infrastructure as code (CDK)

---

### For Business Audiences (Executives/Product Managers)

**Emphasize:**
- Time savings (hours → seconds)
- No code required - natural language interface
- ROI through faster decision-making
- Cross-functional insights previously impossible

**Show:**
- Customer complaint story with real data
- Before/after comparison
- Business impact metrics
- Cost estimation

---

### For Data Teams (Analysts/Data Scientists)

**Emphasize:**
- Semantic understanding vs keyword matching
- Vector embeddings and similarity search
- Knowledge graph relationship discovery
- Integration with existing tools (doesn't replace, augments)

**Show:**
- Vector search results with confidence scores
- Graph traversal with relationship types
- SQL generation from natural language
- Data lineage and provenance

---

## API Gateway vs Direct Lambda Invocation

### API Gateway (30-second timeout)

**Use for:**
- ✅ Simple queries (semantic search, basic graph traversal)
- ✅ Quick structured queries
- ✅ Public-facing APIs
- ✅ REST-compliant interfaces

**Limitations:**
- ❌ Complex orchestration will timeout
- ❌ 30-second hard limit (AWS limitation)

### Direct Lambda Invocation (15-minute timeout)

**Use for:**
- ✅ Complex orchestration workflows
- ✅ Multi-step analysis
- ✅ Deep graph traversals
- ✅ Large dataset processing
- ✅ Internal/backend operations

**Requirements:**
- ❌ Requires AWS credentials
- ❌ Not suitable for public APIs

**How to invoke:**

```python
import boto3
import json

lambda_client = boto3.client('lambda', region_name='us-west-2')

response = lambda_client.invoke(
    FunctionName='your-lambda-arn',
    InvocationType='RequestResponse',
    Payload=json.dumps({
        "operation": "cross_domain_analysis",
        "query": "your complex query here"
    })
)

result = json.loads(response['Payload'].read())
```

**Or use the test script:**
```bash
AWS_PROFILE=your-profile python3 scripts/test_orchestrator_direct.py
```

---

## Troubleshooting

### No results from semantic search

**Check OpenSearch indices:**
```bash
curl -X POST "${API_URL}v3/embeddings" -d '{"action": "health_check"}'
```

**Verify indices are populated:**
- Products index should have ~77 documents
- Documents index should have documents from S3

**Solution:** Re-run `populate-opensearch-via-jumphost.sh`

---

### Connection error on graph queries

**Check Neptune availability:**
```bash
curl -X POST "${API_URL}v3/reasoning" -d '{"action": "health_check"}'
```

**Verify Neptune has data:**
```bash
# Via jump host
aws neptune execute-gremlin-query \
  --cluster-id your-cluster \
  --gremlin-query "g.V().count()"
```

**Solution:** Re-run `populate-neptune-via-jumphost.sh`

---

### Timeout errors on /orchestrate endpoint

**Expected behavior:** API Gateway has a 30-second hard timeout limit.

**Solutions:**
1. **Use direct Lambda invocation** (recommended):
   ```bash
   AWS_PROFILE=your-profile python3 scripts/test_orchestrator_direct.py
   ```

2. **Implement async pattern** (production):
   - Client gets request ID immediately
   - Poll for results with separate endpoint
   - Use WebSocket for real-time updates

3. **Use Step Functions** (complex workflows):
   - State machine coordination
   - Built-in retry and error handling
   - Can run for up to 1 year

---

### Access denied on API calls

**Check IAM permissions:**
```bash
aws sts get-caller-identity
```

**Required permissions:**
- `execute-api:Invoke` on API Gateway
- AWS SigV4 authentication configured

**Verify AWS CLI profile:**
```bash
export AWS_PROFILE=your-profile-name
aws configure list
```

---

### Access denied on Lambda invocation

**Check IAM permissions:**
- `lambda:InvokeFunction` permission required
- AWS credentials properly configured

**Verify function name:**
```bash
aws lambda list-functions --query 'Functions[?contains(FunctionName, `Orchestrator`)].FunctionName'
```

---

## Common Demo Queries

### Supply Chain
- "Find all products from European suppliers"
- "Trace the supply chain for Product X"
- "Which suppliers are mentioned in quality documents?"
- "Show supplier contact info for products mentioned in complaints"

### Customer Intelligence
- "Which customers ordered products mentioned in complaints?"
- "Find customers in the same region as suppliers"
- "Show customer order patterns for Product Category X"
- "Identify high-value customers at risk from quality issues"

### Product Discovery
- "Find products similar to [description]"
- "Show me all dairy products from Spain"
- "What products are frequently ordered together?"
- "Search for products matching 'rich creamy dessert ingredients'"

### Risk Analysis
- "Products mentioned in negative documents"
- "Suppliers with quality issues in last 90 days"
- "Orders affected by Product X recall"
- "Calculate revenue at risk from quality problems"

---

## Success Metrics

Track these to demonstrate value:

1. **Query Time**: Seconds vs. hours for manual analysis
2. **Data Coverage**: % of questions answerable (target: 80%+)
3. **User Satisfaction**: Can business users query without IT help?
4. **Decision Speed**: Time from question to action
5. **Insight Quality**: Finding connections previously missed

---

## Next Steps

After successful demo:

1. **Add More Data Sources**: Connect additional databases, documents, APIs
2. **Enhance Ontology**: Add domain-specific relationship types
3. **Build Specialized Agents**: Create agents for specific use cases
4. **Deploy MCP Servers**: Make available to Claude and other AI tools
5. **Scale Infrastructure**: Add capacity based on usage patterns
6. **Implement Monitoring**: Set up CloudWatch alarms and dashboards
7. **Create Dashboards**: Build visualization layers on top of the API

---

## Additional Resources

- **[API Reference](API_REFERENCE.md)**: Complete API documentation
- **[Architecture Documentation](ARCHITECTURE.md)**: System design and technical details
- **[Deployment Guide](DEPLOYMENT.md)**: Installation and configuration
- **[Diagram Usage Guide](../demo-diagrams/DIAGRAM-USAGE-GUIDE.md)**: Presentation visuals
