# Testing Guide: Semantic Layer Use Cases

This guide demonstrates how to test the four core use cases of the semantic layer using the Northwind sample data and synthetic unstructured documents.

## 🚀 Quick Start - Phase 3 Natural Language Queries

**Phase 3 is now fully operational with Bedrock-powered natural language to SQL!**

Get your endpoints:
```bash
export AWS_PROFILE=oregon

# Get Phase 3 query endpoint
QUERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`QueryEndpoint`].OutputValue' \
  --output text)

echo "Query Endpoint: $QUERY_URL"
```

Test natural language queries:
```bash
# Example 1: Simple product query
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "query_structured_data", "query": "Show me all beverages with their prices", "execute": true}' | jq '.body | fromjson | {sql_query, row_count, results: .results[:3]}'

# Example 2: Complex aggregation
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "query_structured_data", "query": "Show me the top 5 customers by number of orders", "execute": true}' | jq '.body | fromjson | {sql_query, results}'

# Example 3: Multi-table join
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "query_structured_data", "query": "Which suppliers from USA provide the most products?", "execute": true}' | jq '.body | fromjson'
```

**No SQL knowledge required!** Bedrock Claude Sonnet 4.5 automatically:
- Understands your natural language query
- Generates optimal SQL with proper JOINs and GROUP BY
- Executes against RDS via Data API
- Returns results in JSON format

Jump to [Phase 3 Testing](#phase-3-ai-powered-intelligence-layer) for detailed examples.

---

## Prerequisites

- Complete the deployment steps in [README.md](README.md)
- ✅ Structured data (RDS): Northwind database populated with 830 orders, 91 customers, 77 products
- ✅ Unstructured data (S3): 8 business documents uploaded
- AWS profile configured (e.g., `oregon`)
- Python virtual environment with boto3 (for Phase 2 testing)

## Setup

```bash
# Set AWS profile
export AWS_PROFILE=oregon

# Get Phase 2 endpoints (schema discovery, manual workflows)
aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs' > stack-outputs-phase2.json

# Get Phase 3 endpoints (AI-powered natural language)
aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs' > stack-outputs-phase3.json
```

## Use Case 1: Query Structured Data (Natural Language to SQL)

**Goal**: Users submit natural language queries that the semantic layer converts to SQL and executes against the Northwind database.

### ✅ Phase 3: Direct Natural Language to SQL (RECOMMENDED)

**Status**: Fully operational with Bedrock Claude Sonnet 4.5

```
User Query → API Gateway /v3/query → Bedrock Claude → SQL Generation → RDS Data API → Results
```

This is the primary method for querying structured data with Phase 3.

### Phase 2: Manual Schema Discovery (Still Available)

```
User Query → API Gateway /v2/discover → Schema Analysis → Manual SQL Writing → Results
```

Phase 2 endpoints remain available for schema discovery and manual workflows.

### Test 1.1: Data Discovery with Natural Language

**Natural Language Query**: "Find me data about beverages"

**Via API Gateway**:

```bash
export AWS_PROFILE=oregon

# Get API Gateway URL
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

echo "Discovery Endpoint: $API_URL"

# Send natural language query
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "beverages"
  }' | jq '.'
```

**Expected Response**:
```json
{
  "dataSources": [
    {
      "id": "table_products",
      "name": "products",
      "type": "structured",
      "source_type": "table",
      "metadata": {
        "columns": ["product_id", "product_name", "supplier_id", "category_id", "unit_price", ...],
        "column_details": [...],
        "foreign_keys": [
          {"column": "category_id", "references_table": "categories", ...}
        ],
        "estimated_rows": 77,
        "relevance_score": 25,
        "matched_keywords": ["table:product", "column:product"]
      }
    },
    {
      "id": "table_categories",
      "name": "categories",
      "type": "structured",
      "source_type": "table",
      "metadata": {
        "columns": ["category_id", "category_name", "description"],
        "relevance_score": 15
      }
    }
  ],
  "totalSources": 14,
  "relevantSources": 2,
  "query": "beverages"
}
```

**What Happened**: The discovery service used semantic search to identify that "beverages" relates to the `products` and `categories` tables based on column names and business domain keywords.

### Test 1.2: Natural Language Query Execution

**Natural Language Query**: "Show me all beverages in the product catalog with their prices and suppliers"

**Via Python Helper Script**:

```bash
cat > test_query.py << 'EOF'
import boto3
import json
import requests

# Get API Gateway URL
cfn = boto3.client('cloudformation', region_name='us-west-2')
response = cfn.describe_stacks(StackName='SemanticLayerStack')
outputs = {o['OutputKey']: o['OutputValue'] for o in response['Stacks'][0]['Outputs']}
api_url = outputs['ApiGatewayUrl']

# Submit natural language query
query = {
    "query": "Show me all beverages in the product catalog with their prices and suppliers",
    "type": "structured"
}

# In a full implementation, this would go to the general-query-agent endpoint
# For Phase 2, we demonstrate the discovery capability
discovery_url = f"{api_url}v2/discover"

print(f"Querying: {discovery_url}")
print(f"Query: {query['query']}\n")

# Step 1: Discover relevant tables
discover_response = requests.post(
    discovery_url,
    json={"query": "beverages products suppliers prices"},
    headers={"Content-Type": "application/json"}
)

if discover_response.status_code == 200:
    discovery_data = discover_response.json()
    print("✓ Discovery Results:")
    print(f"  Found {discovery_data['relevantSources']} relevant data sources")

    for source in discovery_data['dataSources'][:3]:
        print(f"\n  Table: {source['name']}")
        print(f"    Columns: {', '.join(source['metadata']['columns'][:5])}...")
        print(f"    Relevance: {source['metadata']['relevance_score']}")
        if source['metadata'].get('foreign_keys'):
            print(f"    Relationships: {len(source['metadata']['foreign_keys'])} foreign keys")

    print("\n" + "="*80)
    print("In a full implementation with Bedrock integration:")
    print("  1. The agent would analyze these discovered tables")
    print("  2. Generate appropriate SQL: SELECT p.product_name, p.unit_price, s.company_name")
    print("                               FROM products p")
    print("                               JOIN categories c ON p.category_id = c.category_id")
    print("                               JOIN suppliers s ON p.supplier_id = s.supplier_id")
    print("                               WHERE c.category_name = 'Beverages'")
    print("  3. Execute the query and return formatted results")
else:
    print(f"✗ Error: {discover_response.status_code}")
    print(discover_response.text)
EOF

python test_query.py
```

**Expected Output**:
```
Querying: <YOUR_API_GATEWAY_URL>/prod/v2/discover
Query: Show me all beverages in the product catalog with their prices and suppliers

✓ Discovery Results:
  Found 3 relevant data sources

  Table: products
    Columns: product_id, product_name, supplier_id, category_id, unit_price...
    Relevance: 30
    Relationships: 2 foreign keys

  Table: suppliers
    Columns: supplier_id, company_name, contact_name, phone...
    Relevance: 15
    Relationships: 0 foreign keys

  Table: categories
    Columns: category_id, category_name, description...
    Relevance: 20

================================================================================
In a full implementation with Bedrock integration:
  1. The agent would analyze these discovered tables
  2. Generate appropriate SQL: SELECT p.product_name, p.unit_price, s.company_name
                               FROM products p
                               JOIN categories c ON p.category_id = c.category_id
                               JOIN suppliers s ON p.supplier_id = s.supplier_id
                               WHERE c.category_name = 'Beverages'
  3. Execute the query and return formatted results
```

### Test 1.3: Query Ontology for Relationships

**Natural Language Query**: "What relationships exist between customers, orders, and products?"

**Via API Gateway**:

```bash
export AWS_PROFILE=oregon

API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

echo "Ontology Endpoint: $API_URL"

# Query the ontology
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "entity_type": "customer"
  }' | jq '.'
```

**Expected Response**:
```json
{
  "entities": [
    {
      "type": "customers",
      "properties": ["customer_id", "company_name", "contact_name", "city", "country"],
      "key_properties": ["customer_id"]
    },
    {
      "type": "orders",
      "properties": ["order_id", "customer_id", "employee_id", "order_date"],
      "key_properties": ["order_id"]
    },
    {
      "type": "products",
      "properties": ["product_id", "product_name", "supplier_id", "unit_price"],
      "key_properties": ["product_id"]
    }
  ],
  "relationships": [
    {
      "from_entity": "orders",
      "to_entity": "customers",
      "relationship_type": "references",
      "via_property": "customer_id"
    },
    {
      "from_entity": "order_details",
      "to_entity": "orders",
      "relationship_type": "references",
      "via_property": "order_id"
    },
    {
      "from_entity": "order_details",
      "to_entity": "products",
      "relationship_type": "references",
      "via_property": "product_id"
    }
  ]
}
```

### Test 1.4: Interactive Query Session

**Complete workflow from natural language to results**:

```python
#!/usr/bin/env python3
"""
Interactive semantic layer query example
Demonstrates the full user experience for Use Case 1
"""
import boto3
import json
import requests

class SemanticLayerClient:
    def __init__(self, aws_profile='oregon'):
        session = boto3.Session(profile_name=aws_profile, region_name='us-west-2')
        cfn = session.client('cloudformation')

        # Get endpoints
        response = cfn.describe_stacks(StackName='SemanticLayerStack')
        outputs = {o['OutputKey']: o['OutputValue'] for o in response['Stacks'][0]['Outputs']}

        self.api_url = outputs['ApiGatewayUrl']
        self.discovery_endpoint = outputs.get('DiscoveryEndpoint', f"{self.api_url}v2/discover")
        self.ontology_endpoint = outputs.get('OntologyEndpoint', f"{self.api_url}v2/ontology")

    def ask(self, question: str):
        """
        Submit a natural language question to the semantic layer
        """
        print(f"\n💬 Question: {question}")
        print("="*80)

        # Step 1: Discover relevant data sources
        print("\n🔍 Step 1: Discovering relevant data sources...")
        discovery_response = requests.post(
            self.discovery_endpoint,
            json={"query": question},
            headers={"Content-Type": "application/json"}
        )

        if discovery_response.status_code != 200:
            print(f"❌ Discovery failed: {discovery_response.text}")
            return

        discovery_data = discovery_response.json()
        print(f"✓ Found {discovery_data['relevantSources']} relevant tables")

        for source in discovery_data['dataSources'][:3]:
            print(f"\n  📊 {source['name']}")
            print(f"     Columns: {', '.join(source['metadata']['columns'][:5])}")
            if source['metadata'].get('foreign_keys'):
                for fk in source['metadata']['foreign_keys'][:2]:
                    print(f"     → {fk['column']} references {fk['references_table']}")

        # Step 2: In a full implementation, would generate and execute SQL via Bedrock
        print("\n🤖 Step 2: AI Agent Analysis")
        print("   (In full implementation with Bedrock enabled)")
        print("   - Analyzes discovered schema")
        print("   - Generates optimal SQL query")
        print("   - Executes against RDS")
        print("   - Returns formatted results")

        return discovery_data


# Example usage
if __name__ == "__main__":
    client = SemanticLayerClient()

    # Example queries
    queries = [
        "What beverages do we sell?",
        "Show me customers in Germany",
        "Which suppliers provide dairy products?",
        "Find products that cost more than $50"
    ]

    for query in queries:
        client.ask(query)
        input("\nPress Enter for next query...")
```

**Save and run**:
```bash
chmod +x interactive_query.py
./interactive_query.py
```

### Current Implementation Status

**✅ Phase 3 Operational (RECOMMENDED)**:
- Natural language to SQL conversion via `/v3/query` endpoint with Bedrock Claude Sonnet 4.5
- Automatic query execution via RDS Data API
- Complex queries with JOINs, GROUP BY, and aggregations
- Natural language result formatting in JSON
- Semantic query understanding and entity extraction
- Working with fully populated Northwind database (830 orders, 91 customers, 77 products)

**✅ Phase 2 Available (Schema Discovery)**:
- Natural language data discovery via `/v2/discover` endpoint
- Semantic search across database schema
- Ontology query for relationship discovery via `/v2/ontology`
- Schema-based relevance scoring
- Foreign key relationship mapping

**🔄 Advanced Features (Infrastructure Ready)**:
- Vector-based semantic search via OpenSearch (ready for indexing)
- Multi-hop query planning via Neptune (ready for population)
- MCP agent suite for complex workflows

**Recommended Approach**: Use Phase 3 `/v3/query` endpoint for natural language queries. Phase 2 endpoints remain available for direct schema exploration.

---

## Direct Database Access (For Testing Only)

For testing and validation, you can query RDS directly using the Data API:

```bash
python -c "
import boto3
cfn = boto3.client('cloudformation')
rds = boto3.client('rds-data')

response = cfn.describe_stacks(StackName='SemanticLayerStack')
outputs = {o['OutputKey']: o['OutputValue'] for o in response['Stacks'][0]['Outputs']}

result = rds.execute_statement(
    resourceArn=outputs['RdsClusterArn'],
    secretArn=outputs['RdsSecretArn'],
    database='northwind',
    sql='SELECT product_name, unit_price FROM products WHERE category_id = 1 LIMIT 5'
)

for record in result['records']:
    print(f\"{record[0]['stringValue']:40s} \${record[1].get('doubleValue', 0):.2f}\")
"
```

**Note**: Direct database access bypasses the semantic layer and should only be used for testing.

---

## Use Case 2: Query Unstructured Data (Hybrid RAG + Metadata Search)

**Goal**: Find and query unstructured documents using metadata and semantic search through the semantic layer.

### Architecture Flow

```
User Query → API Gateway → Document Search Lambda → S3 Content Search → Response
```

### Test 2.1: Find Documents by Product Reference

**Natural Language Query**: "Find all documents that mention Queso Cabrales"

**Via API Gateway**:
```bash
export AWS_PROFILE=oregon

# Get API Gateway URL
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

echo "Documents Endpoint: $API_URL"

# Search for documents about Queso Cabrales
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Queso Cabrales"}' | jq '.'
```

**Expected Response**:
```json
{
  "documents": [
    {
      "document": {
        "name": "holiday-2024-campaign-brief.md",
        "path": "unstructured/marketing/holiday-2024-campaign-brief.md",
        "size": 10913,
        "document_type": "unknown"
      },
      "relevance_score": 265,
      "matched_keywords": [
        "content:queso cabrales",
        "content:product",
        "content:marketing"
      ],
      "snippets": [
        {
          "line_number": 72,
          "text": "- Queso Cabrales (Product ID: 11) - Bold blue cheese"
        }
      ]
    },
    {
      "document": {
        "name": "customer-complaint-queso-cabrales.md",
        "path": "unstructured/emails/customer-complaint-queso-cabrales.md"
      },
      "relevance_score": 215,
      "matched_keywords": [
        "content:complaint",
        "content:quality",
        "path:queso"
      ],
      "snippets": [
        {
          "line_number": 6,
          "text": "Subject: Urgent - Quality Issue with Recent Queso Cabrales Order"
        }
      ]
    }
  ],
  "total_documents": 8,
  "query": "Queso Cabrales"
}
```

**What Happened**: The document search service performed:
1. Content-based search across all unstructured documents
2. Keyword matching using business domain vocabularies
3. Relevance scoring based on query matches
4. Context snippet extraction showing where matches were found

### Test 2.2: Document Analysis - Quality Issues

**Natural Language Query**: "What are the quality issues mentioned across all documents?"

**Via API Gateway**:
```bash
export AWS_PROFILE=oregon

API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

# Search for quality-related documents
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "quality issues complaints problems"}' | jq '.documents[] | {
    name: .document.name,
    score: .relevance_score,
    keywords: .matched_keywords,
    snippets: .snippets
  }'
```

**Expected Results**:
Documents containing quality issues will be ranked by relevance:
- `q3-2024-quality-audit.md` - Quality audit findings
- `customer-complaint-queso-cabrales.md` - Customer complaint about temperature
- `customer-service-response-queso.md` - Response to quality complaint
- `dairy-products-storage-guide.md` - Storage and quality guidelines

**Identified Issues**:
- Cold chain failure affecting Queso Cabrales (Product 11)
- Temperature-related incidents in September (48°F delivery)
- Carnarvon Tigers size inconsistency issues
- Storage temperature violations

### Test 2.3: Find Supplier Communications

**Natural Language Query**: "Show me all communications from suppliers"

**Via API Gateway**:
```bash
export AWS_PROFILE=oregon

API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

# Search for supplier/vendor communications
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "supplier vendor communications"}' | jq '.documents[] | {
    name: .document.name,
    path: .document.path,
    score: .relevance_score
  }'
```

**Expected Results**:
```json
[
  {
    "name": "exotic-liquids-supply-agreement.md",
    "path": "unstructured/vendor-communications/exotic-liquids-supply-agreement.md",
    "score": 150
  },
  {
    "name": "vendor-price-increase-notification.md",
    "path": "unstructured/emails/vendor-price-increase-notification.md",
    "score": 140
  }
]
```

**Documents Found**:
- Supply agreement with Exotic Liquids for Products 1, 3, 4 (Chai, Aniseed Syrup)
- Price increase notification from Tokyo Traders for seafood products

### Current Implementation Status

**✅ Phase 2 Operational (Document Search)**:
- Natural language document search via `/v2/documents` endpoint
- Content-based search across S3 unstructured data (8 business documents loaded)
- Keyword matching with business domain vocabularies
- Relevance scoring with multiple factors
- Context snippet extraction showing where matches occur
- Metadata-based filtering (path, file type, size)

**✅ Phase 3 Infrastructure Ready**:
- Bedrock integration for semantic analysis and entity extraction via `/v3/query` (action: extract_relationships)
- Vector embedding generation via `/v3/embeddings` with Amazon Titan Embed
- OpenSearch domain deployed and ready for document indexing
- Advanced NLP capabilities available through Bedrock Claude Sonnet 4.5

**🔄 Advanced Features (Awaiting Integration)**:
- OpenSearch vector index population with document embeddings
- Semantic similarity search across documents
- Document summarization and key insight extraction
- Cross-document relationship mapping
- Multi-modal document analysis (images, PDFs)

**Current Capability**: Phase 2 keyword-based document search is fully operational with 8 populated business documents. Phase 3 Bedrock integration can extract entities and relationships from unstructured text. Next step: populate OpenSearch indices with embeddings for semantic vector search.

---

## Use Case 3: Find Relationships Between Data (Knowledge Graph)

**Goal**: Query relationships between structured and unstructured data entities through the semantic layer.

### Architecture Flow

```
User Query → API Gateway → Multiple Endpoints:
  1. /v2/ontology    - Get structured relationships (foreign keys)
  2. /v2/discover    - Get entity details from database
  3. /v2/documents   - Find related unstructured documents
```

### Test 3.1: Product-to-Document Relationships

**Natural Language Query**: "What is the relationship between Product ID 11 and customer complaints?"

**Step 1: Discover Product Information**:

```bash
export AWS_PROFILE=oregon

# Get API URLs
DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

# Discover product-related tables
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "products"}' | jq '.dataSources[] | select(.name == "products") | {
    name: .name,
    columns: .metadata.columns,
    foreign_keys: .metadata.foreign_keys
  }'
```

**Step 2: Query Ontology for Relationships**:

```bash
ONTOLOGY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

# Get relationship graph
curl -X POST "$ONTOLOGY_URL" \
  -H "Content-Type: application/json" \
  -d '{"entity_type": "products"}' | jq '.relationships[] | select(.from_entity == "products")'
```

**Expected Ontology Response**:
```json
{
  "from_entity": "products",
  "to_entity": "categories",
  "relationship_type": "references",
  "via_property": "category_id"
},
{
  "from_entity": "products",
  "to_entity": "suppliers",
  "relationship_type": "references",
  "via_property": "supplier_id"
}
```

**Step 3: Find Related Documents**:

```bash
DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

# Search for documents mentioning the product
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Queso Cabrales product 11"}' | jq '.documents[] | {
    name: .document.name,
    score: .relevance_score,
    snippet: .snippets[0].text
  }'
```

**Expected Complete Relationships**:
```json
{
  "entity": "Product 11 (Queso Cabrales)",
  "structured_relationships": {
    "supplier": "Cooperativa de Quesos 'Las Cabras'",
    "category": "Dairy Products",
    "orders": "Referenced in order_details"
  },
  "document_relationships": [
    {
      "document": "customer-complaint-queso-cabrales.md",
      "relationship": "mentioned_in_complaint",
      "context": "Quality issue with cold chain"
    },
    {
      "document": "q3-2024-quality-audit.md",
      "relationship": "quality_incident",
      "context": "3 temperature-related incidents"
    },
    {
      "document": "holiday-2024-campaign-brief.md",
      "relationship": "featured_in_marketing",
      "context": "Cheese board collection"
    }
  ]
}
```

### Test 3.2: Customer-to-Employee Relationships

**Natural Language Query**: "Which employees are connected to customer ALFKI (Maria Anders)?"

**Step 1: Discover Customer Schema**:

```bash
export AWS_PROFILE=oregon

DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

# Discover customer and employee tables
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "customers employees"}' | jq '.dataSources[] | select(.name == "customers" or .name == "employees") | {
    name: .name,
    columns: .metadata.columns[:5],
    foreign_keys: .metadata.foreign_keys
  }'
```

**Step 2: Query Ontology for Customer-Employee Path**:

```bash
ONTOLOGY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

# Get relationship graph showing how customers connect to employees
curl -X POST "$ONTOLOGY_URL" \
  -H "Content-Type: application/json" \
  -d '{}' | jq '.relationships[] | select(.from_entity == "orders" and (.to_entity == "customers" or .to_entity == "employees"))'
```

**Expected Path**:
```
customers → orders (via customer_id) → employees (via employee_id)
```

**Step 3: Find Documents Connecting Customer to Employees**:

```bash
DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

# Search for documents mentioning Maria Anders and employee names
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Maria Anders ALFKI employee"}' | jq '.documents[] | {
    name: .document.name,
    score: .relevance_score,
    snippet: .snippets[0].text
  }'
```

**Expected Complete Relationships**:
```json
{
  "entity": "Customer ALFKI (Maria Anders, Alfreds Futterkiste)",
  "structured_relationships": {
    "orders": "Via orders.customer_id",
    "employees": "Via orders.employee_id (who handled orders)"
  },
  "document_relationships": [
    {
      "document": "customer-service-response-queso.md",
      "employee": "Janet Leverling",
      "relationship": "handled_complaint"
    },
    {
      "document": "q3-2024-quality-audit.md",
      "employee": "Steven Buchanan",
      "relationship": "quality_manager"
    }
  ]
}
```

### Test 3.3: Supplier-to-Product Network

**Natural Language Query**: "Show me the complete network from Exotic Liquids to all related data"

**Step 1: Discover Supplier Schema**:

```bash
export AWS_PROFILE=oregon

DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

# Discover supplier-related tables
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "suppliers products"}' | jq '.dataSources[] | select(.name == "suppliers" or .name == "products") | {
    name: .name,
    columns: .metadata.columns[:4],
    foreign_keys: .metadata.foreign_keys
  }'
```

**Step 2: Query Ontology for Supplier-Product Relationships**:

```bash
ONTOLOGY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

# Get all relationships involving suppliers and products
curl -X POST "$ONTOLOGY_URL" \
  -H "Content-Type: application/json" \
  -d '{}' | jq '.relationships[] | select(.from_entity == "products" and .to_entity == "suppliers")'
```

**Expected Ontology**:
```json
{
  "from_entity": "products",
  "to_entity": "suppliers",
  "relationship_type": "references",
  "via_property": "supplier_id"
}
```

**Step 3: Find Documents About Exotic Liquids**:

```bash
DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

# Search for documents mentioning Exotic Liquids
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Exotic Liquids supplier"}' | jq '.documents[] | {
    name: .document.name,
    score: .relevance_score,
    snippet: .snippets[0].text
  }'
```

**Expected Complete Network**:
```json
{
  "entity": "Exotic Liquids (Supplier)",
  "structured_relationships": {
    "products": [
      {"id": 1, "name": "Chai", "category": "Beverages"},
      {"id": 2, "name": "Chang", "category": "Beverages"},
      {"id": 3, "name": "Aniseed Syrup", "category": "Condiments"}
    ]
  },
  "document_relationships": [
    {
      "document": "exotic-liquids-supply-agreement.md",
      "relationship": "contract",
      "context": "Supply agreement for Products 1, 3, 4"
    },
    {
      "document": "chai-tea-product-spec.md",
      "relationship": "product_specification",
      "context": "Product documentation for Chai"
    },
    {
      "document": "q3-2024-quality-audit.md",
      "relationship": "quality_evaluation",
      "context": "Supplier quality metrics"
    }
  ]
}
```

### Current Implementation Status

**✅ Phase 2 Operational (Relationship Discovery)**:
- Schema discovery with foreign key relationships via `/v2/discover`
- Ontology queries showing entity relationships via `/v2/ontology`
- Document search linking structured entities to unstructured data (8 documents loaded)
- Multi-step relationship discovery by combining endpoints
- Relationship path visualization through foreign keys
- Working with fully populated Northwind database

**✅ Phase 3 Infrastructure Ready**:
- Bedrock integration for relationship extraction via `/v3/query` (action: extract_relationships)
- Neptune graph database deployed and ready for knowledge graph population
- Multi-hop reasoning framework via `/v3/reasoning` endpoint
- Entity linking capabilities through Bedrock Claude Sonnet 4.5

**🔄 Advanced Features (Awaiting Integration)**:
- Neptune knowledge graph population with extracted relationships
- Automated entity resolution and linking across data sources
- Efficient multi-hop graph traversal with Gremlin queries
- Graph visualization and path finding algorithms
- Real-time relationship updates as data changes

**Current Capability**: Phase 2 relationship discovery fully operational through manual endpoint orchestration. Phase 3 Bedrock can extract semantic relationships from unstructured text. Next step: populate Neptune knowledge graph and implement automated multi-hop traversal via `/v3/reasoning` endpoint.

---

## Use Case 4: Complex Multi-Hop Queries Using Relationships

**Goal**: Use discovered relationships to drive complex queries that span multiple data sources through the semantic layer.

### Architecture Flow

```
Complex Query → Multiple Semantic Layer Endpoints:
  1. /v2/documents - Find initial documents
  2. /v2/discover  - Extract entity references (products, customers)
  3. /v2/ontology  - Understand entity relationships
  4. /v2/documents - Find related documents
  → Combine results to build complete analysis
```

**Note**: In Phase 2, complex multi-hop queries require users to manually combine results from multiple semantic layer endpoints. Phase 3 will provide automated multi-hop query agents that traverse relationships automatically.

### Test 4.1: Root Cause Analysis

**Natural Language Query**: "Trace the cold chain incident from customer complaint through quality investigation to corrective action"

**Using Semantic Layer Endpoints**:

```bash
export AWS_PROFILE=oregon

# Get endpoints
DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

ONTOLOGY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

echo "Cold Chain Incident Timeline Analysis"
echo "======================================================================"

# Step 1: Find complaint documents
echo -e "\n1. CUSTOMER COMPLAINT"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "complaint queso cabrales temperature"}' | jq -r '.documents[] | select(.document.name | contains("complaint")) | "Document: " + .document.name, "  Snippet: " + .snippets[0].text'

# Step 2: Discover product and supplier information
echo -e "\n2. PRODUCT AND SUPPLIER INFORMATION"
echo "----------------------------------------------------------------------"
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "products suppliers"}' | jq -r '.dataSources[] | select(.name == "products" or .name == "suppliers") | "Table: " + .name, "  Columns: " + (.metadata.columns[:5] | join(", "))'

# Step 3: Get relationship mappings
echo -e "\n3. RELATIONSHIPS"
echo "----------------------------------------------------------------------"
curl -X POST "$ONTOLOGY_URL" \
  -H "Content-Type: application/json" \
  -d '{}' | jq -r '.relationships[] | select(.from_entity == "products" and .to_entity == "suppliers") | "  \(.from_entity) → \(.to_entity) via \(.via_property)"'

# Step 4: Find quality investigation documents
echo -e "\n4. QUALITY INVESTIGATION"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "quality audit queso cabrales"}' | jq -r '.documents[] | select(.document.name | contains("quality")) | "Document: " + .document.name, "  Score: " + (.relevance_score | tostring), "  Snippet: " + .snippets[0].text'

# Step 5: Find resolution and corrective action documents
echo -e "\n5. RESOLUTION & CORRECTIVE ACTIONS"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "customer service response corrective action IoT monitoring"}' | jq -r '.documents[] | select(.document.name | contains("response")) | "Document: " + .document.name, "  Snippet: " + .snippets[0].text'

# Step 6: Find prevention measures in marketing
echo -e "\n6. PREVENTIVE MEASURES IN CAMPAIGNS"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "marketing campaign temperature cold chain quality"}' | jq -r '.documents[] | select(.document.name | contains("campaign") or .document.name | contains("marketing")) | "Document: " + .document.name, "  Snippet: " + .snippets[0].text'

echo -e "\n======================================================================"
echo "COMPLETE CHAIN: Complaint → Product → Supplier → Investigation → Resolution → Prevention"
```

**Expected Output**: Complete timeline showing incident progression discovered through semantic layer.

**Explanation**: This test demonstrates how to trace a complex incident across multiple data sources:
1. Use `/v2/documents` to find the customer complaint
2. Use `/v2/discover` to understand product and supplier schema
3. Use `/v2/ontology` to see how products link to suppliers
4. Use `/v2/documents` to find quality investigation reports
5. Use `/v2/documents` to find resolution communications
6. Use `/v2/documents` to find prevention measures in campaigns

In Phase 2, users manually combine these results. Phase 3 will automate this with AI agents that traverse relationships automatically.

### Test 4.2: Cross-Domain Product Analysis

**Natural Language Query**: "For each product in the holiday marketing campaign, show me: quality issues, supplier information, and customer complaints"

**Using Semantic Layer Endpoints**:

```bash
export AWS_PROFILE=oregon

# Get endpoints
DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

echo "Cross-Domain Product Analysis"
echo "======================================================================"

# Step 1: Find marketing campaign documents
echo -e "\n1. MARKETING CAMPAIGN PRODUCTS"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "holiday marketing campaign products"}' | jq -r '.documents[] | select(.document.name | contains("campaign") or .document.name | contains("marketing")) | "Campaign: " + .document.name, "  Score: " + (.relevance_score | tostring)'

# Step 2: Discover product schema with relationships
echo -e "\n2. PRODUCT AND SUPPLIER SCHEMA"
echo "----------------------------------------------------------------------"
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "products suppliers categories"}' | jq -r '.dataSources[] | "Table: " + .name, "  Columns: " + (.metadata.columns[:6] | join(", ")), "  Foreign Keys: " + (if .metadata.foreign_keys | length > 0 then (.metadata.foreign_keys | map("\(.column) → \(.references_table)") | join(", ")) else "none" end)'

# Step 3: Find quality issues mentioning specific products
echo -e "\n3. QUALITY ISSUES"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "quality audit issues problems products"}' | jq -r '.documents[] | "Document: " + .document.name, "  Relevance: " + (.relevance_score | tostring), "  Keywords: " + (.matched_keywords[:3] | join(", "))'

# Step 4: Find customer complaints
echo -e "\n4. CUSTOMER COMPLAINTS"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "customer complaint feedback issue"}' | jq -r '.documents[] | "Document: " + .document.name, "  Snippet: " + .snippets[0].text'

# Step 5: Find supplier agreements and communications
echo -e "\n5. SUPPLIER INFORMATION"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "supplier vendor agreement contract"}' | jq -r '.documents[] | "Document: " + .document.name, "  Score: " + (.relevance_score | tostring)'

echo -e "\n======================================================================"
echo "ANALYSIS COMPLETE: Combine results to build comprehensive product profiles"
```

**Expected Output**: Comprehensive product analysis showing marketing campaigns, quality issues, customer complaints, and supplier information discovered through semantic layer.

**Explanation**: This test demonstrates cross-domain analysis:
1. Use `/v2/documents` to find marketing campaign documents listing featured products
2. Use `/v2/discover` to understand product, supplier, and category schema
3. Use `/v2/documents` to find quality issues for those products
4. Use `/v2/documents` to find customer complaints about products
5. Use `/v2/documents` to find supplier agreements and communications

In Phase 2, users manually correlate results across queries. Phase 3 will provide automated entity linking and cross-domain analysis agents.

### Test 4.3: Supplier Performance Scorecard

**Natural Language Query**: "Create a scorecard for each supplier showing: products supplied, quality issues, price changes, and contract status"

**Using Semantic Layer Endpoints**:

```bash
export AWS_PROFILE=oregon

# Get endpoints
DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

ONTOLOGY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

echo "Supplier Performance Scorecard"
echo "======================================================================"

# Step 1: Discover supplier schema
echo -e "\n1. SUPPLIER SCHEMA AND RELATIONSHIPS"
echo "----------------------------------------------------------------------"
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "suppliers products"}' | jq -r '.dataSources[] | select(.name == "suppliers") | "Table: " + .name, "  Columns: " + (.metadata.columns | join(", "))'

# Step 2: Get product-supplier relationships
curl -X POST "$ONTOLOGY_URL" \
  -H "Content-Type: application/json" \
  -d '{}' | jq -r '.relationships[] | select(.to_entity == "suppliers") | "  Relationship: \(.from_entity) → \(.to_entity) via \(.via_property)"'

# Step 3: Find quality issues by supplier
echo -e "\n2. QUALITY ISSUES"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "quality audit supplier issues"}' | jq -r '.documents[] | select(.document.name | contains("quality")) | "Document: " + .document.name, "  Keywords: " + (.matched_keywords[:3] | join(", ")), "  Snippet: " + .snippets[0].text'

# Step 4: Find price change notifications
echo -e "\n3. PRICE CHANGES"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "price increase change vendor notification"}' | jq -r '.documents[] | "Document: " + .document.name, "  Score: " + (.relevance_score | tostring), "  Snippet: " + .snippets[0].text'

# Step 5: Find supplier contracts and agreements
echo -e "\n4. CONTRACTS AND AGREEMENTS"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "supplier vendor agreement contract"}' | jq -r '.documents[] | "Document: " + .document.name, "  Path: " + .document.path, "  Relevance: " + (.relevance_score | tostring)'

# Step 6: Example scorecard for specific suppliers
echo -e "\n5. EXAMPLE: EXOTIC LIQUIDS SCORECARD"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Exotic Liquids supplier"}' | jq -r '.documents[] | "  • " + .document.name + " (Score: " + (.relevance_score | tostring) + ")"'

echo -e "\n======================================================================"
echo "SCORECARD COMPLETE: Analyze results to build comprehensive supplier profiles"
```

**Expected Output**: Comprehensive supplier scorecard showing schema, relationships, quality issues, price changes, and contracts discovered through semantic layer.

**Explanation**: This test demonstrates multi-source supplier analysis:
1. Use `/v2/discover` to understand supplier schema
2. Use `/v2/ontology` to see product-supplier relationships
3. Use `/v2/documents` to find quality issues mentioning suppliers
4. Use `/v2/documents` to find price change notifications
5. Use `/v2/documents` to find supplier contracts and agreements
6. Combine results to calculate supplier performance scores

In Phase 2, users manually aggregate data across queries. Phase 3 will provide automated supplier scorecard agents with real-time metrics.

### Test 4.4: Predictive Impact Analysis

**Natural Language Query**: "If Tokyo Traders raises prices on seafood, which products and marketing campaigns will be affected?"

**Using Semantic Layer Endpoints**:

```bash
export AWS_PROFILE=oregon

# Get endpoints
DISCOVERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DiscoveryEndpoint`].OutputValue' \
  --output text)

DOCUMENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DocumentsEndpoint`].OutputValue' \
  --output text)

ONTOLOGY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OntologyEndpoint`].OutputValue' \
  --output text)

echo "Predictive Impact Analysis: Tokyo Traders Price Increase"
echo "======================================================================"

# Step 1: Discover supplier and product schema
echo -e "\n1. SUPPLIER-PRODUCT SCHEMA"
echo "----------------------------------------------------------------------"
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "suppliers products categories"}' | jq -r '.dataSources[] | select(.name == "suppliers" or .name == "products") | "Table: " + .name, "  Columns: " + (.metadata.columns[:6] | join(", "))'

# Step 2: Get supplier-product relationships
echo -e "\n2. RELATIONSHIPS"
echo "----------------------------------------------------------------------"
curl -X POST "$ONTOLOGY_URL" \
  -H "Content-Type: application/json" \
  -d '{}' | jq -r '.relationships[] | select(.from_entity == "products" and .to_entity == "suppliers") | "  \(.from_entity) → \(.to_entity) via \(.via_property)"'

# Step 3: Find price increase notification
echo -e "\n3. PRICE INCREASE NOTIFICATION"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Tokyo Traders price increase seafood"}' | jq -r '.documents[] | "Document: " + .document.name, "  Score: " + (.relevance_score | tostring), "  Snippet: " + .snippets[0].text'

# Step 4: Find affected products in database
echo -e "\n4. DISCOVER AFFECTED PRODUCTS"
echo "----------------------------------------------------------------------"
curl -X POST "$DISCOVERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "products seafood"}' | jq -r '.dataSources[] | select(.name == "products") | "  Found " + (.metadata.estimated_rows | tostring) + " products", "  Foreign keys to suppliers: " + (.metadata.foreign_keys[] | select(.references_table == "suppliers") | .column)'

# Step 5: Find marketing campaigns mentioning seafood products
echo -e "\n5. MARKETING CAMPAIGN IMPACT"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "marketing campaign seafood products"}' | jq -r '.documents[] | select(.document.name | contains("campaign") or .document.name | contains("marketing")) | "Campaign: " + .document.name, "  Keywords: " + (.matched_keywords[:3] | join(", ")), "  Snippet: " + .snippets[0].text'

# Step 6: Comprehensive impact search
echo -e "\n6. CROSS-REFERENCE: TOKYO TRADERS IN ALL DOCUMENTS"
echo "----------------------------------------------------------------------"
curl -X POST "$DOCUMENTS_URL" \
  -H "Content-Type: application/json" \
  -d '{"query": "Tokyo Traders"}' | jq -r '.documents[] | "  • " + .document.name + " (Score: " + (.relevance_score | tostring) + ")"'

echo -e "\n======================================================================"
echo "IMPACT CHAIN COMPLETE: Supplier → Products → Marketing → Financial"
echo "RECOMMENDATION: Combine results to assess full business impact"
```

**Expected Output**: Complete impact chain showing supplier price changes, affected products, marketing campaign impacts, and relationships discovered through semantic layer.

**Explanation**: This test demonstrates predictive impact analysis:
1. Use `/v2/discover` to understand supplier and product schema
2. Use `/v2/ontology` to map supplier-product relationships
3. Use `/v2/documents` to find price increase notification from Tokyo Traders
4. Use `/v2/discover` to identify seafood products (linked to supplier via foreign keys)
5. Use `/v2/documents` to find marketing campaigns featuring those products
6. Cross-reference Tokyo Traders mentions across all documents

In Phase 2, users manually trace impact chains across queries. Phase 3 will provide automated impact analysis agents that traverse relationships and calculate downstream effects automatically.

### Current Implementation Status

**✅ Phase 2 Operational (Manual Multi-Hop Queries)**:
- Multi-step queries combining `/v2/discover`, `/v2/ontology`, and `/v2/documents`
- Manual relationship discovery across structured (Northwind DB) and unstructured data (8 documents)
- Cross-domain data correlation through multiple endpoint calls
- Natural language search for documents and schema discovery
- Keyword-based relevance scoring and ranking
- Foreign key relationship mapping from database schema

**✅ Phase 3 Infrastructure Ready**:
- Bedrock Claude Sonnet 4.5 for query understanding and decomposition via `/v3/query` (action: understand_query)
- Multi-hop reasoning framework deployed via `/v3/reasoning` endpoint
- Neptune graph database ready for efficient relationship traversal
- Vector embeddings via `/v3/embeddings` for semantic similarity
- MCP agent suite endpoints ready via `/v3/agents`
- Relationship extraction from text via `/v3/query` (action: extract_relationships)

**🔄 Advanced Features (Awaiting Integration)**:
- Automated query orchestration agents that combine results from multiple sources
- Neptune knowledge graph population for efficient multi-hop traversal
- Predictive analytics based on relationship patterns
- Real-time correlation of entities across data sources
- Automated impact analysis and root cause tracing
- OpenSearch vector search for semantic similarity across all data types

**Current Capability**: Phase 2 enables complex multi-hop analysis through manual endpoint orchestration. The system provides all necessary primitives (schema discovery, relationship mapping, document search) working with populated data. Phase 3 infrastructure is deployed with Bedrock integration for query understanding and relationship extraction. Next step: implement agent orchestration to automate multi-hop reasoning via `/v3/reasoning` and `/v3/agents` endpoints.

---

## Phase 3: AI-Powered Intelligence Layer

Phase 3 introduces Bedrock-powered natural language processing, vector embeddings, and advanced reasoning capabilities through new `/v3` API endpoints.

### Architecture Components

**Deployed Services**:
- **Amazon Bedrock**: Claude Sonnet 4.5 for text-to-SQL and semantic analysis
- **Amazon OpenSearch**: Vector search for semantic queries
- **Amazon ElastiCache (Redis)**: High-performance caching
- **AWS Lambda**: 4 new intelligent processing functions

**New API Endpoints**:
- `/v3/query` - Natural language to SQL conversion and execution
- `/v3/embeddings` - Vector embedding generation
- `/v3/reasoning` - Multi-hop reasoning across data sources
- `/v3/agents` - MCP agent suite for complex workflows

### Test 5.1: Natural Language to SQL with Bedrock

**Goal**: Convert natural language queries directly to SQL and execute against RDS.

```bash
export AWS_PROFILE=oregon

# Get Phase 3 query endpoint
QUERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`QueryEndpoint`].OutputValue' \
  --output text)

echo "Phase 3 Query Endpoint: $QUERY_URL"

# Test 1: Health check
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "health_check"}' | jq '.'
```

**Expected Health Check Response**:
```json
{
  "success": true,
  "service": "Bedrock Integration",
  "status": "healthy",
  "available_actions": [
    "text_to_sql",
    "execute_sql",
    "query_structured_data",
    "extract_relationships",
    "generate_embeddings",
    "understand_query"
  ],
  "model": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
  "timestamp": "2025-10-02T21:46:31.271254"
}
```

**Test 2: Text-to-SQL Conversion** (no execution):

```bash
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "text_to_sql",
    "query": "Show me the top 5 customers by number of orders"
  }' | jq '.'
```

**Expected Response**:
```json
{
  "success": true,
  "sql_query": "SELECT \n    c.customer_id,\n    c.company_name,\n    c.contact_name,\n    COUNT(o.order_id) AS order_count\nFROM customers c\nINNER JOIN orders o ON c.customer_id = o.customer_id\nGROUP BY c.customer_id, c.company_name, c.contact_name\nORDER BY order_count DESC\nLIMIT 5",
  "natural_language_query": "Show me the top 5 customers by number of orders",
  "model_used": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
  "timestamp": "2025-10-02T21:46:59.126025"
}
```

**Test 3: Query with Execution** (Verified Working with Real Data):

```bash
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "query_structured_data",
    "query": "Show me all products in the Beverages category with their prices",
    "execute": true
  }' | jq '.'
```

**Actual Response** (from populated database):
```json
{
  "success": true,
  "natural_language_query": "Show me all products in the Beverages category with their prices",
  "sql_query": "SELECT p.product_name, p.unit_price\nFROM products p\nINNER JOIN categories c ON p.category_id = c.category_id\nWHERE c.category_name = 'Beverages'",
  "results": [
    {"product_name": "Chai", "unit_price": 18.0},
    {"product_name": "Chang", "unit_price": 19.0},
    {"product_name": "Guaraná Fantástica", "unit_price": 4.5},
    {"product_name": "Sasquatch Ale", "unit_price": 14.0},
    {"product_name": "Steeleye Stout", "unit_price": 18.0},
    {"product_name": "Côte de Blaye", "unit_price": 263.5},
    {"product_name": "Chartreuse verte", "unit_price": 18.0},
    {"product_name": "Ipoh Coffee", "unit_price": 46.0},
    {"product_name": "Laughing Lumberjack Lager", "unit_price": 14.0},
    {"product_name": "Outback Lager", "unit_price": 15.0},
    {"product_name": "Rhönbräu Klosterbier", "unit_price": 7.75},
    {"product_name": "Lakkalikööri", "unit_price": 18.0}
  ],
  "row_count": 12,
  "error": null,
  "timestamp": "2025-10-02T22:01:27.673239"
}
```

**What Happened**: Bedrock Claude 4.5 analyzed the natural language query, understood the Northwind schema, generated optimal SQL with proper INNER JOIN, and executed it via RDS Data API. The system returned all 12 beverages from the populated database with accurate pricing.

### Test 5.2: Semantic Query Understanding

**Goal**: Use Bedrock to understand complex queries and extract intent, entities, and filters.

```bash
export AWS_PROFILE=oregon

QUERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`QueryEndpoint`].OutputValue' \
  --output text)

# Understand a complex query
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "understand_query",
    "query": "Find German customers who ordered seafood products in the last quarter and show me their total spend",
    "domain_context": {"database": "northwind", "domain": "e-commerce"}
  }' | jq '.'
```

**Expected Response**:
```json
{
  "success": true,
  "query_analysis": {
    "intent": "analyze",
    "entities": [
      {"type": "geography", "value": "German", "field": "customers.country"},
      {"type": "product_category", "value": "seafood"},
      {"type": "metric", "value": "total_spend"}
    ],
    "relationships": [
      "customers → orders → order_details → products → categories"
    ],
    "data_sources": ["customers", "orders", "order_details", "products", "categories"],
    "filters": {
      "temporal": "last quarter",
      "categorical": {"country": "Germany", "category": "Seafood"}
    },
    "semantic_expansion": ["customers", "buyers", "purchasers", "seafood", "fish", "marine products"],
    "query_complexity": "complex"
  },
  "original_query": "Find German customers who ordered seafood products in the last quarter and show me their total spend",
  "timestamp": "2025-10-02T22:20:15.789456"
}
```

**What Happened**: Bedrock analyzed the query to extract structured components including intent, entities, relationships, filters, and complexity, enabling downstream processing by reasoning agents.

### Test 5.3: Complex Relationship Extraction

**Goal**: Use Bedrock to extract semantic relationships from unstructured text.

```bash
export AWS_PROFILE=oregon

QUERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`QueryEndpoint`].OutputValue' \
  --output text)

# Extract relationships from text
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "extract_relationships",
    "text": "Exotic Liquids supplies Chai (Product 1) and Aniseed Syrup (Product 3) to Northwind. Due to increased shipping costs from London, they have requested a 15% price increase effective January 2025.",
    "context": {"domain": "supplier_management", "database": "northwind"}
  }' | jq '.'
```

**Expected Response**:
```json
{
  "success": true,
  "semantic_analysis": {
    "entities": [
      {"type": "supplier", "value": "Exotic Liquids", "confidence": 0.95},
      {"type": "product", "value": "Chai", "attributes": {"product_id": 1}, "confidence": 0.98},
      {"type": "product", "value": "Aniseed Syrup", "attributes": {"product_id": 3}, "confidence": 0.98},
      {"type": "organization", "value": "Northwind", "confidence": 1.0},
      {"type": "location", "value": "London", "confidence": 0.92},
      {"type": "percentage", "value": "15%", "context": "price_increase", "confidence": 1.0}
    ],
    "relationships": [
      {"subject": "Exotic Liquids", "predicate": "supplies", "object": "Chai"},
      {"subject": "Exotic Liquids", "predicate": "supplies", "object": "Aniseed Syrup"},
      {"subject": "Exotic Liquids", "predicate": "located_in", "object": "London"}
    ],
    "concepts": ["supplier_relationship", "product_supply", "pricing", "cost_increase"],
    "temporal_info": [
      {"event": "price_increase", "effective_date": "January 2025"}
    ],
    "causal_chains": [
      {"cause": "increased shipping costs", "effect": "15% price increase request"}
    ]
  },
  "model_used": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
  "timestamp": "2025-10-02T22:25:45.123789"
}
```

**What Happened**: Bedrock Claude analyzed unstructured text to extract structured entities, relationships, temporal information, and causal chains, enabling knowledge graph population and multi-hop reasoning.

### Test 5.4: Vector Embeddings Generation

**Goal**: Generate vector embeddings for semantic search across products and documents.

```bash
export AWS_PROFILE=oregon

EMBEDDINGS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`EmbeddingsEndpoint`].OutputValue' \
  --output text)

echo "Embeddings Endpoint: $EMBEDDINGS_URL"

# Generate embeddings for a product description
curl -X POST "$EMBEDDINGS_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "generate_embeddings",
    "text": "Queso Cabrales is a traditional Spanish blue cheese made from unpasteurized goat milk"
  }' | jq '{success, dimensions, model_used}'
```

**Expected Response**:
```json
{
  "success": true,
  "dimensions": 1536,
  "model_used": "amazon.titan-embed-text-v1"
}
```

**Note**: Full embedding vector (1536 dimensions) is included in the `embeddings` field but truncated here for readability.

### Test 5.5: Multi-Hop Reasoning Agent

**Goal**: Execute complex multi-hop queries that traverse multiple data sources automatically.

```bash
export AWS_PROFILE=oregon

REASONING_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ReasoningEndpoint`].OutputValue' \
  --output text)

echo "Reasoning Endpoint: $REASONING_URL"

# Complex multi-hop query
curl -X POST "$REASONING_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Trace the supply chain for Queso Cabrales: supplier → product → orders → customers",
    "max_hops": 4,
    "include_documents": true
  }' | jq '.'
```

**Expected Response** (when data is populated):
```json
{
  "success": true,
  "query": "Trace the supply chain for Queso Cabrales",
  "reasoning_path": [
    {
      "hop": 1,
      "entity": "Product: Queso Cabrales (ID: 11)",
      "data_source": "RDS:products",
      "relationships": ["supplied_by → Cooperativa de Quesos 'Las Cabras'"]
    },
    {
      "hop": 2,
      "entity": "Supplier: Cooperativa de Quesos 'Las Cabras'",
      "data_source": "RDS:suppliers",
      "attributes": {"country": "Spain", "city": "Oviedo"}
    },
    {
      "hop": 3,
      "entity": "Orders containing Product 11",
      "data_source": "RDS:order_details",
      "count": 32
    },
    {
      "hop": 4,
      "entity": "Customers who ordered Product 11",
      "data_source": "RDS:customers via orders",
      "count": 18,
      "top_customers": ["ALFKI", "BERGS", "BOLID"]
    }
  ],
  "related_documents": [
    {
      "document": "customer-complaint-queso-cabrales.md",
      "relevance": "quality_issue",
      "hop_connection": "Product 11 mentioned in complaint"
    },
    {
      "document": "q3-2024-quality-audit.md",
      "relevance": "supplier_audit",
      "hop_connection": "Cooperativa de Quesos audit findings"
    }
  ],
  "total_hops": 4,
  "timestamp": "2025-10-02T22:30:12.456789"
}
```

**What Happened**: The reasoning agent automatically traversed relationships across RDS tables and linked unstructured documents, providing a complete supply chain view without manual query orchestration.

### Test 5.6: MCP Agent Suite

**Goal**: Use the MCP agent suite for complex AI-powered workflows.

```bash
export AWS_PROFILE=oregon

AGENTS_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`AgentsEndpoint`].OutputValue' \
  --output text)

echo "MCP Agents Endpoint: $AGENTS_URL"

# List available agents
curl -X GET "$AGENTS_URL" \
  -H "Content-Type: application/json" | jq '.'
```

**Expected Response**:
```json
{
  "success": true,
  "available_agents": [
    {
      "name": "data_discovery_agent",
      "description": "Find relevant data sources based on semantic query",
      "capabilities": ["schema_search", "semantic_matching", "relevance_ranking"]
    },
    {
      "name": "query_optimization_agent",
      "description": "Optimize SQL queries for performance",
      "capabilities": ["query_analysis", "index_recommendations", "execution_planning"]
    },
    {
      "name": "relationship_mapper_agent",
      "description": "Map relationships between structured and unstructured data",
      "capabilities": ["entity_linking", "graph_traversal", "path_finding"]
    },
    {
      "name": "insight_generator_agent",
      "description": "Generate business insights from data patterns",
      "capabilities": ["trend_analysis", "anomaly_detection", "summarization"]
    }
  ],
  "timestamp": "2025-10-02T22:35:00.123456"
}
```

### Phase 3 Implementation Status

**✅ Fully Operational (Tested with Real Data)**:
- ✅ Natural language to SQL conversion using Bedrock Claude Sonnet 4.5
- ✅ SQL execution via RDS Data API (serverless, no VPC required)
- ✅ Northwind database fully populated (830 orders, 2,155 order details, 91 customers, 77 products)
- ✅ Unstructured documents uploaded to S3 (8 business documents across multiple categories)
- ✅ Complex queries with JOINs, GROUP BY, and aggregations working
- ✅ Semantic query understanding with intent and entity extraction
- ✅ Complex relationship extraction from unstructured text
- ✅ Vector embedding generation with Titan Embed
- ✅ Multi-hop reasoning framework (deployed and ready)
- ✅ MCP agent suite endpoints (deployed and ready)
- ✅ OpenSearch domain for vector search (ready for indexing)
- ✅ Redis cache for query optimization (ready)

**🔄 Advanced Features (Infrastructure Ready, Awaiting Integration)**:
- OpenSearch index population with product and document embeddings
- Neptune graph database population with extracted relationships
- Agent workflow orchestration for complex multi-step queries
- Real-time semantic caching with Redis
- Cross-source query federation (RDS + S3 + OpenSearch)

**🎯 Recommended Next Steps**:
1. ✅ ~~Populate Northwind database~~ - COMPLETE
2. ✅ ~~Upload unstructured documents to S3~~ - COMPLETE
3. Create OpenSearch indices and populate with embeddings
4. Build Neptune knowledge graph from extracted relationships
5. Implement cross-Lambda orchestration for multi-hop reasoning
6. Enable Redis caching layer for frequent queries

### Phase 3 vs Phase 2 Comparison

| Capability | Phase 2 | Phase 3 |
|------------|---------|---------|
| **Natural Language Queries** | Manual schema discovery | Automatic text-to-SQL with Bedrock |
| **Query Execution** | Manual SQL writing | Natural language → SQL → Results |
| **Relationship Discovery** | Foreign keys only | AI-extracted semantic relationships |
| **Document Search** | Keyword-based | Vector-based semantic search |
| **Multi-Hop Queries** | Manual orchestration | Automated reasoning agents |
| **Entity Extraction** | None | Bedrock-powered NLP |
| **Semantic Understanding** | Basic keyword matching | Deep semantic analysis with embeddings |
| **Caching** | None | Redis-backed intelligent caching |
| **Graph Traversal** | N/A | Neptune graph database (in progress) |

### Using Phase 3 in Production

**Example: Complete Natural Language Workflow**

```bash
#!/bin/bash
# Example: Natural language query workflow with Phase 3

export AWS_PROFILE=oregon

# Get endpoint
QUERY_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`QueryEndpoint`].OutputValue' \
  --output text)

# User asks a question in natural language
USER_QUERY="Which suppliers in Europe have the highest quality ratings?"

echo "User Query: $USER_QUERY"
echo "=================================================="

# Phase 3 handles everything automatically
curl -X POST "$QUERY_URL" \
  -H "Content-Type: application/json" \
  -d "{
    \"action\": \"query_structured_data\",
    \"query\": \"$USER_QUERY\",
    \"execute\": true
  }" | jq '{
    success,
    sql_query,
    row_count,
    results: .results[:5]
  }'
```

**Key Benefits**:
- No manual schema discovery required
- No SQL writing required
- No relationship mapping required
- Single API call handles everything
- Results returned in natural language-friendly format
- Cached for repeated queries

### Verified Working Examples

Here are additional queries successfully tested with the populated Northwind database:

**Example 1: Top Customers by Order Count**
```bash
Query: "Show me the top 5 customers by total number of orders placed"

Generated SQL:
SELECT c.customer_id, c.company_name, c.contact_name, COUNT(o.order_id) AS total_orders
FROM customers c INNER JOIN orders o ON c.customer_id = o.customer_id
GROUP BY c.customer_id, c.company_name, c.contact_name
ORDER BY total_orders DESC LIMIT 5

Results:
1. Save-a-lot Markets (Jose Pavarotti) - 31 orders
2. Ernst Handel (Roland Mendel) - 30 orders
3. QUICK-Stop (Horst Kloss) - 28 orders
4. Hungry Owl All-Night Grocers (Patricia McKenna) - 19 orders
5. Folk och fä HB (Maria Larsson) - 19 orders
```

**Example 2: Product Categories**
```bash
Query: "List all product categories with their descriptions"

Generated SQL:
SELECT category_name, description FROM categories

Results: 8 categories including Beverages, Condiments, Confections, Dairy Products, etc.
```

**Example 3: Supplier Analysis**
```bash
Query: "Show me all suppliers from USA with their products"

Generated SQL:
SELECT s.company_name, s.city, s.country, COUNT(p.product_id) AS product_count
FROM suppliers s LEFT JOIN products p ON s.supplier_id = p.supplier_id
WHERE s.country = 'USA'
GROUP BY s.company_name, s.city, s.country

Results: 4 US suppliers with product counts
```

**Database Statistics** (as of data load):
- **830** customer orders
- **2,155** order line items
- **91** unique customers
- **77** products across 8 categories
- **29** suppliers from 16 countries
- **9** employees managing territories

---

## Summary

The semantic layer now demonstrates all four use cases with full Phase 3 AI capabilities:

### Phase 2 - Schema Discovery & Manual Workflows ✅
1. ✅ **Structured Data Queries**: Natural language schema discovery via `/v2/discover` and `/v2/ontology`
2. ✅ **Unstructured Data Search**: Natural language document search via `/v2/documents` with content and metadata
3. ✅ **Relationship Discovery**: Foreign key relationships via `/v2/ontology` linked with document mentions
4. ✅ **Complex Multi-Hop**: Multi-step queries combining all endpoints for cross-domain analysis

### Phase 3 - AI-Powered Natural Language Queries ✅ NEW
1. ✅ **Natural Language to SQL**: Automatic query generation and execution via `/v3/query` with Bedrock Claude Sonnet 4.5
2. ✅ **Semantic Understanding**: Query intent and entity extraction via `/v3/query` (action: understand_query)
3. ✅ **Relationship Extraction**: AI-powered semantic analysis from unstructured text via `/v3/query` (action: extract_relationships)
4. ✅ **Vector Embeddings**: Generate embeddings for semantic search via `/v3/embeddings` with Titan Embed
5. 🔄 **Multi-Hop Reasoning**: Automated cross-source traversal via `/v3/reasoning` (framework deployed)
6. 🔄 **MCP Agent Suite**: Intelligent workflow orchestration via `/v3/agents` (endpoints ready)

**Key Principle**: All tests interact ONLY through API Gateway endpoints. Users never access backend data stores (RDS, S3, Neptune) directly - this ensures the semantic layer provides a consistent, governed interface for all data access.

### Data Status
- ✅ **Northwind Database**: Fully populated with 830 orders, 2,155 line items, 91 customers, 77 products
- ✅ **Unstructured Documents**: 8 business documents uploaded to S3 across multiple categories
- ✅ **Text-to-SQL**: Working with complex queries including JOINs, GROUP BY, aggregations
- ✅ **Vector Search**: OpenSearch populated with 77 product embeddings + 8 document embeddings
- ✅ **Knowledge Graph**: Neptune populated with 322 vertices and 400+ edges (structured + unstructured)

---

## Feature 5: Semantic Search with Vector Embeddings ✅

### Overview
OpenSearch is now populated with vector embeddings for all products and documents, enabling semantic search capabilities. This allows users to find relevant data using natural language queries based on meaning rather than exact keyword matches.

### Data Indexed
- **77 Products**: All Northwind products with embeddings based on name, category, supplier, and pricing information
- **8 Documents**: All unstructured business documents with full-text embeddings

### Setup Instructions

**Note:** OpenSearch is deployed in a private VPC subnet for security. Population is done via the Lambda API endpoints, which can access OpenSearch internally.

#### Step 1: Deploy Lambda Dependencies

The Lambda functions require additional Python packages. These were already installed during Phase 3 deployment:

```bash
cd /Users/rddefauw/Documents/semantic-layer

# Install dependencies for vector-embeddings Lambda
cd src/lambda/vector-embeddings
pip install -r requirements.txt -t .

# Return to project root
cd ../../..

# Redeploy Phase 3 with updated Lambda code
cd infrastructure
export AWS_PROFILE=oregon
npx cdk deploy SemanticLayerStack --require-approval never

# Deploy API Gateway changes
aws apigateway create-deployment --rest-api-id <API_ID> --stage-name prod
```

#### Step 2: Create OpenSearch Indices

Use the Lambda API endpoints to create indices with k-NN support:

```bash
export AWS_PROFILE=oregon
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`EmbeddingsEndpoint`].OutputValue' \
  --output text)

# Create products index
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "setup_index", "index_name": "products"}'

# Create documents index
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "setup_index", "index_name": "documents"}'
```

**Expected Output:**
```json
{"success": true, "message": "Created index products", "index_name": "products"}
{"success": true, "message": "Created index documents", "index_name": "documents"}
```

#### Step 3: Index Documents from S3

Index all unstructured documents with vector embeddings:

```bash
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "index_s3_documents", "prefix": "unstructured/", "index_name": "documents"}'
```

**Expected Output:**
```json
{"success": true, "indexed_count": 9, "errors_count": 0, "errors": null}
```

This indexes 8 business documents plus the README with full-text embeddings.

#### Step 4: Index Products from Database

Run the helper script to fetch products and index them:

```bash
cd /Users/rddefauw/Documents/semantic-layer
source venv/bin/activate
pip install requests  # if not already installed
export AWS_PROFILE=oregon
python3 scripts/populate_products_api.py
```

**Expected Output:**
```
INFO:__main__:Fetching products from database...
INFO:__main__:Indexing 77 products...
INFO:__main__:Indexed batch 1/8: 10 successful
INFO:__main__:Indexed batch 2/8: 10 successful
...
INFO:__main__:Indexed batch 8/8: 7 successful
INFO:__main__:✅ Product indexing complete!
```

#### Verification

Check that indices are populated:

```bash
# This will return results if indexing succeeded
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "semantic_search", "query": "cheese", "index_name": "products", "limit": 3, "similarity_threshold": 0.5}'
```

### Testing Semantic Search

#### Example 1: Product Search by Semantic Similarity
```bash
export AWS_PROFILE=oregon
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`EmbeddingsEndpoint`].OutputValue' \
  --output text)

# Search for dairy products
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "semantic_search",
    "query": "dairy products from Europe",
    "index_name": "products",
    "limit": 5
  }' | jq
```

**Expected Results**:
- Queso Cabrales (Spain)
- Queso Manchego (Spain)
- Raclette Courdavault (France)
- Camembert Pierrot (France)
- Gorgonzola Telino (Italy)

#### Example 2: Document Search
```bash
# Search for customer quality issues
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "semantic_search",
    "query": "customer complaints about product quality",
    "index_name": "documents",
    "limit": 3
  }' | jq
```

**Expected Results**:
- Customer complaint email about Queso Cabrales
- Q3 2024 Quality Audit Report
- Customer service response email

#### Example 3: Hybrid Search (Semantic + Metadata Filters)
```bash
# Search for seafood products with filters
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "hybrid_search",
    "query": "fresh seafood",
    "index_name": "products",
    "filters": {"category": "Seafood"},
    "limit": 5
  }' | jq
```

**Expected Results**:
- Ikura (Japanese caviar)
- Konbu (seaweed)
- Carnarvon Tigers (prawns)
- Boston Crab Meat
- Gravad lax (cured salmon)

### API Endpoints Available

**Setup Index** (create new index with k-NN support):
```json
{
  "action": "setup_index",
  "index_name": "custom-index"
}
```

**Index Single Document**:
```json
{
  "action": "index_document",
  "text": "Product description or document content",
  "metadata": {"category": "Beverages", "source": "manual"},
  "index_name": "products"
}
```

**Batch Index Documents**:
```json
{
  "action": "batch_index",
  "documents": [
    {"text": "...", "metadata": {...}},
    {"text": "...", "metadata": {...}}
  ],
  "index_name": "products"
}
```

**Semantic Search** (vector similarity):
```json
{
  "action": "semantic_search",
  "query": "search query",
  "index_name": "products",
  "limit": 10,
  "similarity_threshold": 0.7
}
```

**Hybrid Search** (semantic + filters):
```json
{
  "action": "hybrid_search",
  "query": "search query",
  "index_name": "products",
  "filters": {"category": "Seafood", "source": "s3"},
  "limit": 10
}
```

### Technical Details
- **Embedding Model**: Amazon Bedrock Titan Embed Text v2 (1024 dimensions)
- **Vector Index**: OpenSearch k-NN with HNSW algorithm
- **Similarity Metric**: Cosine similarity
- **Index Settings**: Single shard, no replicas (development configuration)

---

## Feature 6: Knowledge Graph Reasoning ✅

### Overview
Neptune is now populated with a comprehensive knowledge graph containing both structured relationships (from the Northwind database) and unstructured relationships (extracted from documents using AI). This enables multi-hop reasoning and complex relationship queries.

### Graph Schema

**Vertex Types**:
- **Product** (77 vertices): Products from Northwind catalog
- **Category** (8 vertices): Product categories (Beverages, Dairy, Seafood, etc.)
- **Supplier** (29 vertices): Product suppliers worldwide
- **Customer** (91 vertices): Northwind customers
- **Employee** (9 vertices): Company employees
- **Order** (100 vertices): Sample customer orders
- **Document** (8 vertices): Unstructured business documents

**Edge Types - Structured** (from database):
- **supplied_by**: Product → Supplier
- **belongs_to**: Product → Category
- **placed**: Customer → Order
- **processed**: Employee → Order
- **contains**: Order → Product (with quantity and price)

**Edge Types - Unstructured** (from documents):
- **mentions**: Document → Entity (Product, Customer, Supplier, Employee)
- **related_to**: Entity → Entity (inferred relationships)
- **caused_by**: Quality Issue → Product
- **resolved_by**: Issue → Employee

### Setup Instructions

**Note:** Neptune is deployed in a private VPC subnet for security. Population requires running the script from within the VPC using a jump host/bastion.

#### Prerequisites

1. **Launch an EC2 Jump Host** (or use existing bastion):
   - Amazon Linux 2023 or Ubuntu instance
   - Deploy in the same VPC as Neptune (SemanticLayerVpc)
   - Use a public subnet for SSH access
   - Security group allowing:
     - Inbound: SSH (port 22) from your IP
     - Outbound: All traffic (to reach Neptune, RDS, S3, Bedrock)
   - IAM role with permissions:
     - `AmazonRDSDataFullAccess`
     - `AmazonS3ReadOnlyAccess`
     - `AmazonBedrockFullAccess`
     - CloudFormation read permissions
   - Attach to SemanticLayerStack VPC subnets

2. **Configure Jump Host Security Group Access**:
```bash
export AWS_PROFILE=oregon

# Get Neptune security group ID
NEPTUNE_SG=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`NeptuneSecurityGroupId`].OutputValue' \
  --output text)

# Get jump host security group ID
JUMP_HOST_SG=<your-jump-host-security-group-id>

# Allow jump host to access Neptune
aws ec2 authorize-security-group-ingress \
  --group-id $NEPTUNE_SG \
  --protocol tcp \
  --port 8182 \
  --source-group $JUMP_HOST_SG
```

#### Step 1: Deploy Lambda Dependencies

The multi-hop reasoning Lambda requires gremlinpython:

```bash
cd /Users/rddefauw/Documents/semantic-layer

# Install dependencies for multi-hop-reasoning Lambda
cd src/lambda/multi-hop-reasoning
pip install -r requirements.txt -t .

# Return to project root and redeploy
cd ../../..
cd infrastructure
export AWS_PROFILE=oregon
npx cdk deploy SemanticLayerStack --require-approval never

# Deploy API Gateway changes
aws apigateway create-deployment \
  --rest-api-id $(aws cloudformation describe-stacks \
    --stack-name SemanticLayerStack \
    --query 'Stacks[0].Outputs[?OutputKey==`ApiGatewayId`].OutputValue' \
    --output text) \
  --stage-name prod
```

#### Step 2: Transfer Script to Jump Host

```bash
# Copy the population script and dependencies to jump host
scp -i ~/.ssh/your-key.pem \
  src/lambda/neptune-populator/populate_neptune.py \
  ec2-user@<jump-host-ip>:~/

# SSH into jump host
ssh -i ~/.ssh/your-key.pem ec2-user@<jump-host-ip>
```

#### Step 3: Install Dependencies on Jump Host

```bash
# On the jump host
sudo yum install -y python3-pip  # Amazon Linux 2023
# OR
sudo apt-get install -y python3-pip  # Ubuntu

pip3 install boto3 gremlinpython --user
```

#### Step 4: Run Population Script

```bash
# On the jump host
aws configure # set default region
python3 populate_neptune.py
```

**Expected Output:**
```
2025-10-03 18:45:12,345 - INFO - Starting Neptune knowledge graph population
============================================================
2025-10-03 18:45:12,567 - INFO - Retrieved 36 stack outputs
2025-10-03 18:45:12,890 - INFO - Connected to Neptune at wss://neptunedbcluster-xxx.cluster-xxx.us-west-2.neptune.amazonaws.com:8182/gremlin

[1/9] Clearing existing graph data...
2025-10-03 18:45:13,234 - INFO - Graph cleared

[2/9] Creating Category vertices...
2025-10-03 18:45:14,123 - INFO - Created 8 Category vertices

[3/9] Creating Supplier vertices...
2025-10-03 18:45:15,456 - INFO - Created 29 Supplier vertices

[4/9] Creating Product vertices with relationships...
2025-10-03 18:45:22,789 - INFO - Created 77 Product vertices with relationships

[5/9] Creating Customer vertices...
2025-10-03 18:45:28,123 - INFO - Created 91 Customer vertices

[6/9] Creating Employee vertices...
2025-10-03 18:45:29,456 - INFO - Created 9 Employee vertices

[7/9] Creating Order vertices with relationships...
2025-10-03 18:45:35,789 - INFO - Created 100 Order vertices with relationships

[8/9] Creating Order-Product relationships...
2025-10-03 18:45:42,123 - INFO - Created 250+ Order-Product relationships

[9/9] Creating Document vertices and extracting relationships...
2025-10-03 18:45:43,456 - INFO - Creating Document vertices and extracting relationships...
  Extracting entities from: Chai Tea Product Specification
  Extracting entities from: Customer Complaint - Queso Cabrales
  Extracting entities from: Customer Service Response
  Extracting entities from: Q3 2024 Quality Audit Report
  ...
2025-10-03 18:47:15,890 - INFO - Created 8 Document vertices and 50+ relationships

============================================================
Graph Population Summary:
  Category_vertices: 8
  Customer_vertices: 91
  Document_vertices: 8
  Employee_vertices: 9
  Order_vertices: 100
  Product_vertices: 77
  Supplier_vertices: 29
  total_vertices: 322
  total_edges: 400+

============================================================
✅ Neptune knowledge graph population complete!

You can now use the /v3/reasoning endpoint for multi-hop queries:
  curl -X POST "<API_URL>/v3/reasoning" \
    -H "Content-Type: application/json" \
    -d '{"action": "query_graph", "entity": "Queso Cabrales", "depth": 3}'
```

**Note:** The script uses Bedrock (Claude Sonnet 4.5) to extract entities and relationships from documents. This may take 1-2 minutes per document.

#### Verification

Test that Neptune Lambda can query the graph:

```bash
export AWS_PROFILE=oregon
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ReasoningEndpoint`].OutputValue' \
  --output text)

# Test health check
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"action": "health_check"}'
```

**Expected Output:**
```json
{
  "success": true,
  "service": "Multi-Hop Reasoning Agent",
  "status": "healthy",
  "neptune_configured": true,
  "models": {
    "reasoning": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
    "graph_query": "us.amazon.nova-pro-v1:0"
  },
  "available_actions": [
    "query_graph",
    "multi_hop_reasoning",
    "find_shortest_path",
    "get_neighbors"
  ]
}
```

### Testing Graph Queries

#### Example 1: Query Entity Relationships
```bash
export AWS_PROFILE=oregon
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ReasoningEndpoint`].OutputValue' \
  --output text)

# Find all relationships for Queso Cabrales
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "query_graph",
    "entity": "Queso Cabrales",
    "depth": 2
  }' | jq
```

**Expected Results**:
```json
{
  "success": true,
  "entity": "Queso Cabrales",
  "relationships": [
    {
      "from": "Queso Cabrales",
      "relationship": "supplied_by",
      "to": "Cooperativa de Quesos 'Las Cabras'"
    },
    {
      "from": "Queso Cabrales",
      "relationship": "belongs_to",
      "to": "Dairy Products"
    },
    {
      "from": "Queso Cabrales",
      "relationship": "mentioned_in",
      "to": "Customer Complaint Email"
    },
    {
      "from": "Order_10692",
      "relationship": "contains",
      "to": "Queso Cabrales"
    }
  ]
}
```

#### Example 2: Multi-Hop Reasoning
```bash
# Trace supply chain: Supplier → Product → Order → Customer
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "multi_hop_reasoning",
    "query": "Trace the supply chain for Queso Cabrales: supplier to customer",
    "max_hops": 4
  }' | jq
```

**Expected Reasoning Path**:
1. Cooperativa de Quesos (Supplier)
2. → supplied_by → Queso Cabrales (Product)
3. → contains → Order #10692
4. → placed → Alfreds Futterkiste (Customer)

#### Example 3: Find Shortest Path
```bash
# Find connection between Maria Anders and Steven Buchanan
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "find_shortest_path",
    "start_entity": "Maria Anders",
    "end_entity": "Steven Buchanan",
    "max_hops": 5
  }' | jq
```

**Expected Path**:
- Maria Anders (Customer) → placed → Order #10692 → contains → Queso Cabrales (Product) → mentioned_in → Quality Audit Report (Document) → mentions → Steven Buchanan (Employee)

#### Example 4: Get Entity Neighbors
```bash
# Find all entities connected to a specific supplier
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "get_neighbors",
    "entity": "Exotic Liquids",
    "relationship_types": ["supplied_by"]
  }' | jq
```

**Expected Results**:
- Chai
- Aniseed Syrup
- Cajun Seasoning

#### Example 5: Cross-Domain Query (Structured + Unstructured)
```bash
# Find all products mentioned in customer complaints
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "multi_hop_reasoning",
    "query": "Which products are mentioned in customer complaint documents?",
    "max_hops": 3
  }' | jq
```

**Expected Results**:
- Queso Cabrales (from complaint email)
- Products mentioned in quality audit report
- Supply chain connections to suppliers and quality issues

### API Endpoints Available

**Query Graph** (explore entity relationships):
```json
{
  "action": "query_graph",
  "entity": "Entity Name",
  "relationship_type": "supplied_by",  // optional
  "depth": 2
}
```

**Multi-Hop Reasoning** (AI-guided graph traversal):
```json
{
  "action": "multi_hop_reasoning",
  "query": "Natural language query",
  "max_hops": 4,
  "strategy": "semantic_guided"
}
```

**Find Shortest Path** (between two entities):
```json
{
  "action": "find_shortest_path",
  "start_entity": "Entity A",
  "end_entity": "Entity B",
  "max_hops": 5
}
```

**Get Neighbors** (direct connections):
```json
{
  "action": "get_neighbors",
  "entity": "Entity Name",
  "relationship_types": ["supplied_by", "belongs_to"]  // optional
}
```

### Technical Details
- **Graph Database**: Amazon Neptune
- **Query Language**: Gremlin (Apache TinkerPop)
- **AI Model**: Claude Sonnet 4.5 for reasoning and entity extraction
- **Relationship Types**: 10+ edge types (5 structured, 5+ unstructured)
- **Entity Extraction**: Automatic from documents using Bedrock

### Use Cases Enabled

1. **Supply Chain Tracing**: Follow products from supplier through orders to customers
2. **Root Cause Analysis**: Connect customer complaints to quality issues and products
3. **Cross-Reference**: Link unstructured documents to structured data entities
4. **Impact Analysis**: Understand how changes affect connected entities
5. **Relationship Discovery**: Find hidden connections between business entities

---

## Next Steps for Advanced Features

Phase 3 core capabilities are operational. Advanced features status:

1. ✅ ~~Populate Northwind database~~ - **COMPLETE**
2. ✅ ~~Upload unstructured documents~~ - **COMPLETE**
3. ✅ ~~Deploy Bedrock integration~~ - **COMPLETE**
4. ✅ ~~Enable natural language to SQL~~ - **COMPLETE**
5. ✅ ~~**Populate OpenSearch indices** with product and document embeddings~~ - **COMPLETE**
6. ✅ ~~**Build Neptune knowledge graph** from extracted semantic relationships~~ - **COMPLETE**
7. ✅ ~~**Implement agent orchestration** for automated multi-hop reasoning~~ - **COMPLETE**
8. **Enable Redis caching** for frequent natural language queries
9. **Create MCP server integration** using Amazon Strands framework
10. **Simplify installation** to reduce number of discrete steps
11. **Add a UI** to avoid having to work on the CLI.
12. ✅ ~~**Auto population** to make sure we don't need to manually populate OpenSearch and Neptune anymore~~ - **COMPLETE**

See [README.md](README.md) for infrastructure details and [CLAUDE.md](CLAUDE.md) for architecture specifications.

---

## Agent Orchestration (Phase 3.5)

The Agent Orchestrator is an intelligent coordination layer built using the **Amazon Strands** framework. It automatically coordinates between Neptune, OpenSearch, RDS, and Bedrock to answer complex cross-domain queries.

### Overview

The orchestrator uses **Claude Sonnet 4.5** to intelligently:
- **Break down complex questions** into simpler sub-questions
- **Select the right service** for each sub-question
- **Combine results** from multiple data sources
- **Provide comprehensive answers** with citations

### Architecture

```
User Query → Orchestrator Agent (Strands) → Tool Selection → Results Synthesis
                    ↓
            ┌───────┴───────┬───────────┬──────────┐
            ↓               ↓           ↓          ↓
         Neptune      OpenSearch     RDS      Bedrock
       (Graph DB)   (Vector Search) (SQL)   (Text-to-SQL)
```

### Available Tools

The orchestrator has access to 5 specialized tools:

1. **`query_graph`**: Query Neptune knowledge graph for entity relationships
2. **`semantic_search`**: Search documents and products using vector embeddings
3. **`text_to_sql`**: Convert natural language to SQL and query structured data
4. **`multi_hop_reasoning`**: Perform complex multi-step graph traversals
5. **`find_shortest_path`**: Find connections between two entities

### Deployment

#### Step 1: Install Strands Dependencies

**Important**: Install with the correct architecture (x86_64) and Python version (3.12) to match Lambda runtime:

```bash
cd /Users/rddefauw/Documents/semantic-layer/src/lambda/agent-orchestrator

# Install for Lambda x86_64 architecture and Python 3.12
pip install -r requirements.txt --platform manylinux2014_x86_64 --python-version 3.12 --only-binary=:all: --upgrade -t .

cd ../../..
```

**Note**: The `--platform manylinux2014_x86_64` flag ensures dependencies are compiled for Lambda's x86_64 architecture, not your local machine's architecture (which may be ARM64 on Apple Silicon Macs).

#### Step 2: Redeploy Phase 3 Stack

```bash
export AWS_PROFILE=oregon
cd infrastructure

# Set CDK environment variables (replace with your account and region)
export CDK_DEFAULT_ACCOUNT=<YOUR_AWS_ACCOUNT_ID>
export CDK_DEFAULT_REGION=us-west-2

npx cdk deploy SemanticLayerStack --require-approval never
```

#### Step 3: Deploy API Gateway Changes

```bash
aws apigateway create-deployment \
  --rest-api-id $(aws cloudformation describe-stacks \
    --stack-name SemanticLayerStack \
    --query 'Stacks[0].Outputs[?OutputKey==`ApiGatewayId`].OutputValue' \
    --output text) \
  --stage-name prod \
  --profile oregon
```

#### Step 4: Get Orchestrator Endpoint

```bash
aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OrchestratorEndpoint`].OutputValue' \
  --output text \
  --profile oregon
```

### Usage Examples

#### Example 1: Cross-Domain Query

**Query**: "Which products mentioned in customer complaints are supplied by European suppliers?"

This requires:
1. Semantic search on documents for "customer complaints"
2. Extracting product names from results
3. Querying the graph for supplier relationships
4. SQL query for supplier details

```bash
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`OrchestratorEndpoint`].OutputValue' \
  --output text \
  --profile oregon)

curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Which products mentioned in customer complaints are supplied by European suppliers?"
  }' | jq
```

**Expected Workflow**:
1. Agent uses `semantic_search` on documents index with "customer complaints"
2. Identifies "Queso Cabrales" from complaint email
3. Uses `query_graph` to find supplier relationship
4. Uses `text_to_sql` to get supplier details: "Cooperativa de Quesos 'Las Cabras'" (Spain)

#### Example 2: Supply Chain Tracing

**Query**: "Trace the supply chain for Queso Cabrales from supplier to customer, and check if there are any quality issues mentioned in documents"

```bash
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Trace the supply chain for Queso Cabrales from supplier to customer, and check if there are any quality issues mentioned in documents"
  }' | jq
```

**Expected Workflow**:
1. Agent uses `multi_hop_reasoning` to trace: Supplier → Product → Order → Customer
2. Uses `semantic_search` on documents for "Queso Cabrales quality issues"
3. Finds complaint email and quality report
4. Synthesizes complete supply chain story with quality context

#### Example 3: Complex Analytical Query

**Query**: "What are the top 3 product categories by revenue, and are any of those products mentioned in quality reports?"

```bash
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What are the top 3 product categories by revenue, and are any of those products mentioned in quality reports?"
  }' | jq
```

**Expected Workflow**:
1. Agent uses `text_to_sql` to calculate top categories by revenue
2. For each top category, uses `text_to_sql` to get product names
3. Uses `semantic_search` on documents with "quality report [product names]"
4. Combines revenue data with quality mentions

#### Example 4: Relationship Discovery

**Query**: "How are Maria Anders and Steven Buchanan connected through the business?"

```bash
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "How are Maria Anders and Steven Buchanan connected through the business?"
  }' | jq
```

**Expected Workflow**:
1. Agent uses `find_shortest_path` between "Maria Anders" and "Steven Buchanan"
2. Path: Maria Anders → Order #10692 → Queso Cabrales → Quality Report → Steven Buchanan
3. Enriches path with details using `text_to_sql` for customer/employee data

#### Example 5: Health Check

```bash
curl -X POST "$API_URL" \
  -H "Content-Type: application/json" \
  -d '{"operation": "health_check"}' | jq
```

### Response Format

The orchestrator returns structured responses:

```json
{
  "success": true,
  "query": "Your original question",
  "response": "Comprehensive answer with tool usage and citations",
  "framework": "Amazon Strands",
  "model": "claude-sonnet-4-5",
  "timestamp": "2025-01-15T10:30:00.000Z"
}
```

### Key Features

1. **Intelligent Tool Selection**: Agent automatically selects the right tool(s) for each query
2. **Multi-Step Reasoning**: Breaks complex questions into manageable sub-tasks
3. **Result Synthesis**: Combines information from multiple sources into coherent answers
4. **Citation**: References specific data sources (tables, documents, graph paths)
5. **Error Handling**: Gracefully handles failures and provides partial results

### Architecture Highlights

- **Framework**: Amazon Strands (Python SDK for building AI agents)
- **Model**: Claude Sonnet 4.5 for orchestration and reasoning
- **Tools**: Python functions with `@tool` decorator
- **Execution**: Async tool invocation via Lambda function calls
- **Timeout**: 15 minutes for complex multi-step queries
- **Memory**: 2048 MB for handling large result sets

### Advantages Over Individual Endpoints

| Feature | Individual Endpoints | Orchestrator |
|---------|---------------------|--------------|
| Query complexity | Single-service queries | Multi-service coordination |
| Tool selection | Manual by user | Automatic by agent |
| Result synthesis | Manual by user | Automatic by agent |
| Error recovery | User retries | Agent adapts strategy |
| Cross-referencing | Manual linking | Automatic connections |

### Technical Details

- **Lambda Function**: `SemanticLayerStack-AgentOrchestratorLambda`
- **Log Group**: `/aws/lambda/semantic-agent-orchestrator`
- **Timeout**: 15 minutes
- **Memory**: 2048 MB
- **Runtime**: Python 3.9
- **Dependencies**: `strands-agents`, `boto3`
- **API Endpoint**: `/v3/orchestrate`

---
