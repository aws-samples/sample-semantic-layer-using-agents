# Entity Type Discovery Agent

## Overview

The Entity Type Discovery Agent automatically identifies what types of entities exist in unstructured documents. It bridges structured and unstructured data by:

1. Understanding what entities exist in the structured database schema
2. Sampling unstructured documents to identify entity mentions and patterns
3. Discovering both entities that match structured schema AND new entity types unique to unstructured content
4. Generating custom extraction prompts for each discovered entity type

## Architecture

- **Deployment**: Amazon Bedrock AgentCore Runtime
- **Framework**: Strands
- **Model**: Claude Sonnet 4.5 (`global.anthropic.claude-sonnet-4-5-20250929-v1:0`)

## Agent Tools

### 1. `get_structured_entity_types`
Retrieves entity types from the structured database schema via the Schema Discovery Proxy.

**Purpose**: Provides context about what entities already exist in structured data.

**Returns**:
- List of entity types (table names)
- Key attributes for each entity type
- Relationships between entities

### 2. `sample_unstructured_documents`
Samples documents from S3 to understand what content exists.

**Purpose**: Gets a representative view of unstructured content.

**Parameters**:
- `bucket`: S3 bucket name
- `prefix`: S3 prefix/folder path
- `sample_size`: Number of documents to sample (default: 10)

**Returns**:
- Document metadata and content snippets
- File types discovered
- Total document count

### 3. `extract_entity_patterns`
Analyzes document samples to identify entity patterns.

**Purpose**: Identifies what entity types appear in unstructured content and how they relate to structured entities.

**Parameters**:
- `document_samples`: List of document samples with content
- `structured_entities`: Entity types from structured database

**Returns**:
- Discovered entity types
- Entity mention frequency
- Cross-references between document and structured entities
- Potential new entity types

### 4. `generate_extraction_prompts`
Generates custom entity extraction prompts for each discovered entity type.

**Purpose**: Creates specialized prompts that can be used to extract entities from documents.

**Parameters**:
- `entity_patterns`: Discovered entity patterns
- `structured_entities`: Entity types from structured database

**Returns**:
- Extraction prompts for each entity type
- Expected attributes/schema for each entity
- Validation rules

## Usage

The agent is deployed on AgentCore Runtime and invoked via the Entity Discovery Proxy Lambda.

### Input Format

```json
{
  "database_name": "catalog-database-name",
  "data_bucket": "your-data-bucket",
  "unstructured_prefix": "unstructured/",
  "action": "discover_entities"
}
```

### Output Format

```json
{
  "success": true,
  "result": {
    "structured_entities": ["customers", "products", "orders"],
    "discovered_document_entities": ["customer", "product", "supplier", "quality_report"],
    "entity_extractors": [
      {
        "entity_type": "customers",
        "source": "structured_schema",
        "attributes": ["customer_id", "company_name", "contact_name"],
        "extraction_prompt": "Extract all customers entities...",
        "validation_rules": {
          "required_attributes": ["customer_id"],
          "unique_key": "customer_id"
        }
      }
    ],
    "total_entity_types": 15
  }
}
```

## Agent Reasoning Flow

1. **Context Gathering**: Agent first calls `get_structured_entity_types` to understand what entities exist in structured data
2. **Document Sampling**: Calls `sample_unstructured_documents` to get representative content
3. **Pattern Analysis**: Uses `extract_entity_patterns` to identify entity types and patterns in documents
4. **Prompt Generation**: Calls `generate_extraction_prompts` to create extraction specifications

## Environment Variables

- `BEDROCK_REGION`: AWS region for Bedrock (default: AWS_REGION)
- `AWS_REGION`: AWS region
- `DATA_BUCKET`: S3 bucket containing unstructured data
- `UNSTRUCTURED_PREFIX`: S3 prefix for unstructured documents (default: `unstructured/`)
- `SCHEMA_DISCOVERY_FUNCTION`: ARN of Schema Discovery Proxy Lambda
- `GLUE_CATALOG_DATABASE`: Name of Glue Catalog database

## Building and Deploying

### Build Docker Image

```bash
cd src/agents/entity-discovery-agent
docker build -t entity-discovery-agent .
```

### Deploy to AgentCore Runtime

Deployment is handled via CDK stack (see infrastructure code).

The agent is automatically deployed when you run:

```bash
npx cdk deploy --all
```

## Integration with System

The Entity Discovery Agent is part of the automatic discovery pipeline:

```
┌─────────────────────────────────────────────────────────┐
│              AWS Glue Data Catalog                       │
│           (Structured Schema)                            │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
┌─────────────────────────────────────────────────────────┐
│         Schema Discovery Agent                           │
│         (Provides entity type context)                   │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
┌─────────────────────────────────────────────────────────┐
│         Entity Discovery Agent (THIS AGENT)              │
│                                                          │
│  1. Get structured entity types                         │
│  2. Sample unstructured documents                       │
│  3. Extract entity patterns                             │
│  4. Generate extraction prompts                         │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
┌─────────────────────────────────────────────────────────┐
│         Entity Discovery Proxy Lambda                    │
│         (Caches results, manages invocations)            │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
        Document Processing Lambda
        Neptune Populator Lambda
```

## Model and Performance

- **Model**: Claude Sonnet 4.5 (highly capable for complex analysis)
- **Typical invocation time**: 30-60 seconds (samples and analyzes multiple documents)
- **Caching**: Results cached by proxy Lambda (24-hour TTL)
- **Cost**: ~$0.03-0.10 per discovery run (depending on document volume)

## Future Enhancements

1. **NER Integration**: Use advanced NLP/NER models for entity recognition
2. **Active Learning**: Learn from user corrections to improve entity detection
3. **Relationship Discovery**: Identify relationships between entities in documents
4. **Multi-language Support**: Support documents in multiple languages
5. **Schema Evolution**: Track how entity types change over time
