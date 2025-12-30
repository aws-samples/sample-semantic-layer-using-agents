# API Reference

## Overview

The AI-Ready Semantic Layer provides RESTful APIs for discovering and querying structured and unstructured data through a unified semantic interface.

## Authentication

All API endpoints require AWS IAM authentication using AWS Signature Version 4 (SigV4).

**Using curl with SigV4:**
```bash
curl -X POST "${API_URL}v3/query" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
  -d '{"query": "your query here"}'
```

**IAM Requirements:**
- `execute-api:Invoke` permission on the API Gateway resource
- Appropriate IAM role or user credentials configured in AWS CLI

## Base URL

Get your API Gateway base URL from CloudFormation stack outputs:

```bash
export API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text)
```

The base URL follows the format: `https://<api-id>.execute-api.<region>.amazonaws.com/prod/`

---

## Discovery Endpoints (v3)

The discovery system uses AgentCore-powered agents to automatically analyze your data sources and build the semantic layer.

### POST /v3/discover/schema

Discovers database schema, relationships, and generates SQL prompts for natural language queries.

**Request Body:**
```json
{
  "database_name": "northwind-catalog"
}
```

**Parameters:**
- `database_name` (string, required): Name of the database in AWS Glue Data Catalog

**Response:**
```json
{
  "status": "success",
  "schema": {
    "tables": [...],
    "relationships": [...],
    "sql_prompts": [...]
  },
  "cached": false,
  "execution_time_ms": 1250
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/discover/schema" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{"database_name": "northwind-catalog"}'
```

---

### POST /v3/discover/entities

Discovers entity types from both structured database tables and unstructured documents.

**Request Body:**
```json
{
  "database_name": "northwind-catalog",
  "data_bucket": "your-data-bucket",
  "prefix": "unstructured/"
}
```

**Parameters:**
- `database_name` (string, required): Database name in Glue Data Catalog
- `data_bucket` (string, required): S3 bucket containing documents
- `prefix` (string, optional): S3 prefix for documents (default: "unstructured/")

**Response:**
```json
{
  "status": "success",
  "entities": [
    {
      "type": "Product",
      "sources": ["database", "documents"],
      "confidence": 0.95,
      "attributes": [...]
    }
  ],
  "cached": false,
  "execution_time_ms": 2340
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/discover/entities" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "database_name": "northwind-catalog",
    "data_bucket": "YOUR-DATA-BUCKET",
    "prefix": "unstructured/"
  }'
```

---

### POST /v3/discover/resolve

Resolves entity mentions in documents to specific database records using semantic matching.

**Request Body:**
```json
{
  "database_name": "northwind-catalog",
  "data_bucket": "your-data-bucket",
  "entity_mentions": [
    {
      "type": "Product",
      "text": "Chai",
      "source": "doc_001"
    }
  ],
  "confidence_threshold": 0.7
}
```

**Parameters:**
- `database_name` (string, required): Database name in Glue Data Catalog
- `data_bucket` (string, required): S3 bucket containing documents
- `entity_mentions` (array, required): List of entity mentions to resolve
  - `type` (string): Entity type (e.g., "Product", "Customer")
  - `text` (string): Mention text from document
  - `source` (string): Document identifier
- `confidence_threshold` (number, optional): Minimum confidence score (0-1, default: 0.7)

**Response:**
```json
{
  "status": "success",
  "resolutions": [
    {
      "mention": "Chai",
      "resolved_id": "1",
      "confidence": 0.92,
      "entity_type": "Product",
      "matched_field": "product_name"
    }
  ],
  "cached": false,
  "execution_time_ms": 890
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/discover/resolve" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "database_name": "northwind-catalog",
    "data_bucket": "YOUR-DATA-BUCKET",
    "entity_mentions": [
      {"type": "Product", "text": "Chai", "source": "doc_001"}
    ],
    "confidence_threshold": 0.7
  }'
```

---

## Query Endpoints (v3)

These endpoints provide natural language querying, semantic search, graph reasoning, and agent orchestration.

### POST /v3/query

Converts natural language questions to SQL and executes them against the database.

**Request Body:**
```json
{
  "query": "Show top 5 customers by order value"
}
```

**Parameters:**
- `query` (string, required): Natural language question

**Response:**
```json
{
  "status": "success",
  "sql": "SELECT customer_id, SUM(total) FROM orders GROUP BY customer_id ORDER BY SUM(total) DESC LIMIT 5",
  "results": [...],
  "row_count": 5,
  "execution_time_ms": 450
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/query" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{"query": "Show top 5 customers by order value"}'
```

---

### POST /v3/embeddings

Performs semantic search using vector embeddings to find documents or entities by meaning.

**Request Body:**
```json
{
  "action": "semantic_search",
  "query": "dairy products from Europe",
  "index_name": "products",
  "limit": 5,
  "similarity_threshold": 0.6
}
```

**Parameters:**
- `action` (string, required): Must be "semantic_search"
- `query` (string, required): Search query
- `index_name` (string, required): OpenSearch index to search ("products", "documents", etc.)
- `limit` (number, optional): Maximum results to return (default: 10)
- `similarity_threshold` (number, optional): Minimum similarity score 0-1 (default: 0.6)

**Response:**
```json
{
  "status": "success",
  "results": [
    {
      "id": "11",
      "score": 0.89,
      "content": {
        "product_name": "Queso Cabrales",
        "category": "Dairy Products",
        "supplier": "Cooperativa de Quesos"
      }
    }
  ],
  "total_results": 5,
  "execution_time_ms": 120
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/embeddings" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "action": "semantic_search",
    "query": "dairy products from Europe",
    "index_name": "products",
    "limit": 5
  }'
```

---

### POST /v3/reasoning

Performs graph-based reasoning and multi-hop relationship traversal in Neptune.

**Request Body:**
```json
{
  "action": "query_graph",
  "entity": "Chai",
  "depth": 2,
  "relationship_types": ["supplied_by", "ordered_by"],
  "include_documents": true
}
```

**Parameters:**
- `action` (string, required): Must be "query_graph"
- `entity` (string, required): Entity name to start traversal from
- `depth` (number, optional): Maximum traversal depth (default: 2)
- `relationship_types` (array, optional): Filter by specific relationship types
- `include_documents` (boolean, optional): Include documents that mention entities (default: false)

**Response:**
```json
{
  "status": "success",
  "graph": {
    "nodes": [
      {"id": "Product:1", "label": "Chai", "type": "Product"},
      {"id": "Supplier:1", "label": "Exotic Liquids", "type": "Supplier"}
    ],
    "edges": [
      {"from": "Product:1", "to": "Supplier:1", "type": "supplied_by"}
    ]
  },
  "documents": [...],
  "execution_time_ms": 280
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/reasoning" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "action": "query_graph",
    "entity": "Chai",
    "depth": 2
  }'
```

---

### POST /v3/orchestrate/start

Starts an agent orchestration that coordinates multiple services to answer complex queries.

**Request Body:**
```json
{
  "query": "Which European suppliers have products with complaints?",
  "include_semantic_search": true,
  "include_graph_traversal": true,
  "include_structured_data": true
}
```

**Parameters:**
- `query` (string, required): Complex natural language question
- `include_semantic_search` (boolean, optional): Enable semantic document search (default: true)
- `include_graph_traversal` (boolean, optional): Enable graph reasoning (default: true)
- `include_structured_data` (boolean, optional): Enable SQL queries (default: true)

**Response:**
```json
{
  "status": "success",
  "answer": "Based on analysis, the following European suppliers...",
  "sources": [
    {"type": "document", "id": "complaint_doc_123", "relevance": 0.92},
    {"type": "graph", "path": "Product->Supplier", "confidence": 0.88}
  ],
  "execution_time_ms": 3450
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/orchestrate/start" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{
    "query": "Which European suppliers have products with complaints?"
  }'
```

**Note:** Agent orchestration may take 5-30 seconds for complex queries. The API Gateway has a 30-second timeout limit. For longer-running queries, consider implementing an async pattern with request IDs and status polling.

---

## Health Check Endpoint

### POST /v3/query (Health Check)

Checks if the query service is operational.

**Request Body:**
```json
{
  "action": "health_check"
}
```

**Response:**
```json
{
  "status": "healthy",
  "services": {
    "rds": "available",
    "neptune": "available",
    "opensearch": "available",
    "bedrock": "available"
  },
  "timestamp": "2025-12-30T10:00:00Z"
}
```

**Example:**
```bash
curl -X POST "${API_URL}v3/query" \
  -H "Content-Type: application/json" \
  --aws-sigv4 "aws:amz:us-west-2:execute-api" \
  -d '{"action": "health_check"}'
```

---

## Error Responses

All endpoints return errors in a consistent format:

```json
{
  "status": "error",
  "error": {
    "code": "InvalidParameter",
    "message": "The database_name parameter is required",
    "details": {}
  },
  "timestamp": "2025-12-30T10:00:00Z"
}
```

**Common Error Codes:**
- `InvalidParameter`: Missing or invalid request parameter
- `AuthenticationFailed`: AWS IAM authentication failed
- `ServiceUnavailable`: Backend service (RDS, Neptune, OpenSearch) is unavailable
- `Timeout`: Request exceeded 30-second API Gateway limit
- `RateLimitExceeded`: Too many requests from this identity

**HTTP Status Codes:**
- `200`: Success
- `400`: Bad request (invalid parameters)
- `401`: Authentication failed
- `403`: Authorization failed (insufficient IAM permissions)
- `429`: Rate limit exceeded
- `500`: Internal server error
- `503`: Service unavailable
- `504`: Gateway timeout (>30 seconds)

---

## Rate Limits

Default rate limits per AWS account:
- **Discovery endpoints**: 10 requests/minute per endpoint
- **Query endpoints**: 100 requests/minute per endpoint
- **Health check**: Unlimited

Rate limits can be adjusted in the API Gateway configuration.

---

## Caching

The semantic layer uses multi-tier caching:

1. **DynamoDB Cache**: Discovery results cached for 1 hour
2. **ElastiCache Redis**: Query results cached for 15 minutes
3. **Client-side**: Include `Cache-Control` headers in responses

**Cache Headers:**
```
Cache-Control: max-age=900, private
X-Cache-Status: HIT | MISS
```

To force a cache refresh, add query parameter:
```bash
curl -X POST "${API_URL}v3/query?cache=false" ...
```

---

## Pagination

For endpoints that return large result sets, use pagination parameters:

**Request Parameters:**
```json
{
  "query": "...",
  "page": 1,
  "page_size": 50
}
```

**Response includes pagination metadata:**
```json
{
  "results": [...],
  "pagination": {
    "page": 1,
    "page_size": 50,
    "total_results": 250,
    "total_pages": 5
  }
}
```

---

## Testing with Postman

Import this cURL command into Postman and configure AWS Signature authentication:

1. Import → Raw text → Paste cURL command
2. Authorization → AWS Signature
3. Configure:
   - Access Key: Your AWS access key
   - Secret Key: Your AWS secret key
   - AWS Region: Your deployment region
   - Service Name: `execute-api`

---

## SDK Examples

### Python (boto3)

```python
import boto3
import json
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
import requests

def call_semantic_layer_api(url, payload):
    session = boto3.Session()
    credentials = session.get_credentials()

    request = AWSRequest(
        method='POST',
        url=url,
        data=json.dumps(payload),
        headers={'Content-Type': 'application/json'}
    )

    SigV4Auth(credentials, 'execute-api', session.region_name).add_auth(request)

    response = requests.post(
        url,
        headers=dict(request.headers),
        data=request.body
    )

    return response.json()

# Example usage
api_url = "https://<api-id>.execute-api.us-west-2.amazonaws.com/prod/v3/query"
result = call_semantic_layer_api(api_url, {"query": "Show top customers"})
print(result)
```

### Node.js (AWS SDK v3)

```javascript
import { SignatureV4 } from '@aws-sdk/signature-v4';
import { HttpRequest } from '@aws-sdk/protocol-http';
import { defaultProvider } from '@aws-sdk/credential-provider-node';
import { Sha256 } from '@aws-crypto/sha256-js';
import fetch from 'node-fetch';

async function callSemanticLayerAPI(url, payload) {
    const request = new HttpRequest({
        method: 'POST',
        protocol: 'https:',
        path: new URL(url).pathname,
        hostname: new URL(url).hostname,
        headers: {
            'Content-Type': 'application/json',
            'host': new URL(url).hostname
        },
        body: JSON.stringify(payload)
    });

    const signer = new SignatureV4({
        credentials: defaultProvider(),
        region: 'us-west-2',
        service: 'execute-api',
        sha256: Sha256
    });

    const signedRequest = await signer.sign(request);

    const response = await fetch(url, {
        method: 'POST',
        headers: signedRequest.headers,
        body: signedRequest.body
    });

    return response.json();
}

// Example usage
const apiUrl = 'https://<api-id>.execute-api.us-west-2.amazonaws.com/prod/v3/query';
const result = await callSemanticLayerAPI(apiUrl, { query: 'Show top customers' });
console.log(result);
```

---

## Additional Resources

- **[Architecture Documentation](ARCHITECTURE.md)**: Understanding the system design
- **[Deployment Guide](DEPLOYMENT.md)**: Setting up the infrastructure
- **[Demo Guide](DEMO_GUIDE.md)**: Example queries and use cases
- **[Troubleshooting](DEPLOYMENT.md#troubleshooting)**: Common issues and solutions

---

## Support

For issues or questions about the API:
1. Check the [Troubleshooting section](DEPLOYMENT.md#troubleshooting) in the deployment guide
2. Review CloudWatch logs for your Lambda functions
3. Create an issue in the repository with:
   - API endpoint being called
   - Full request body (redact sensitive data)
   - Error message or unexpected response
   - CloudWatch logs snippet
