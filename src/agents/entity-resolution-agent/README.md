# Entity Resolution Agent

## Overview

The Entity Resolution Agent resolves entity mentions from unstructured documents to canonical entities in the structured database. It uses multiple matching signals to identify the correct entity and provides confidence scores for all resolutions.

## Architecture

- **Deployment**: Amazon Bedrock AgentCore Runtime
- **Framework**: Strands
- **Model**: Claude Sonnet 4.5 (`global.anthropic.claude-sonnet-4-5-20250929-v1:0`)

## Agent Tools

### 1. `get_entity_catalog`
Retrieves the entity catalog from the Entity Discovery Agent.

**Purpose**: Understand what entity types exist and their extraction specifications.

**Returns**:
- List of entity extractors
- Structured entity types
- Total type count

### 2. `search_structured_entities`
Searches the structured database for entities matching a search text.

**Purpose**: Find candidate entities for resolution.

**Parameters**:
- `entity_type`: Type of entity (table name)
- `search_text`: Text to search for
- `limit`: Maximum results (default 10)

**Returns**:
- List of matching entities with all attributes
- Match count

### 3. `calculate_similarity`
Calculates similarity scores between an entity mention and candidate entities.

**Purpose**: Score candidates using multiple matching signals.

**Matching Signals**:
- Exact match (score: 100)
- Partial match - mention in candidate (score: 80)
- Partial match - candidate in mention (score: 70)
- Word overlap (score: up to 50)
- Character/prefix similarity (score: up to 30)

**Parameters**:
- `mention`: Entity mention text
- `candidates`: List of candidate entities

**Returns**:
- Scored candidates (top 5)
- Best match with confidence
- Total candidates evaluated

### 4. `resolve_entities_batch`
Resolves a batch of entity mentions to canonical entities.

**Purpose**: Perform end-to-end resolution for multiple mentions.

**Parameters**:
- `entity_mentions`: List of mentions with type, text, and source
- `confidence_threshold`: Minimum confidence for automatic resolution (default 0.7)

**Returns**:
- Resolved entities with confidence scores
- Unresolved mentions (for human review)
- Resolution statistics

## Usage

The agent is deployed on AgentCore Runtime and invoked via the Entity Resolution Proxy Lambda.

### Input Format

```json
{
  "database_name": "catalog-database-name",
  "data_bucket": "your-data-bucket",
  "entity_mentions": [
    {
      "type": "Product",
      "text": "Chai",
      "source": "doc_quality_report_001"
    },
    {
      "type": "Customer",
      "text": "Alfred's Futterkiste",
      "source": "doc_email_complaint_005"
    }
  ],
  "confidence_threshold": 0.7
}
```

### Output Format

```json
{
  "success": true,
  "result": {
    "resolutions": [
      {
        "mention": {
          "type": "Product",
          "text": "Chai",
          "source": "doc_quality_report_001"
        },
        "resolved_entity": {
          "product_id": 1,
          "product_name": "Chai",
          "unit_price": 18.00
        },
        "resolved_entity_name": "Chai",
        "confidence": 1.0,
        "score": 100.0,
        "matching_signals": ["exact_match"]
      }
    ],
    "unresolved": [
      {
        "mention": {
          "type": "Customer",
          "text": "Alfred's Shop",
          "source": "doc_email_complaint_005"
        },
        "reason": "low_confidence",
        "confidence": 0.65,
        "best_candidate": {
          "candidate_name": "Alfred's Futterkiste",
          "score": 65.0
        }
      }
    ],
    "stats": {
      "total_mentions": 2,
      "resolved_count": 1,
      "unresolved_count": 1,
      "resolution_rate": 0.5
    }
  }
}
```

## Agent Reasoning Flow

1. **Get Entity Catalog**: Agent calls `get_entity_catalog` to understand entity types
2. **Search Candidates**: For each mention, calls `search_structured_entities` to find potential matches
3. **Score Candidates**: Uses `calculate_similarity` to score all candidates
4. **Batch Resolution**: Calls `resolve_entities_batch` to make final decisions

## Confidence Scoring

Confidence scores are calculated based on:
- **0.95**: Exact match or very high similarity (score > 90)
- **0.85**: Strong match with clear winner (score > 70, gap > 20)
- **0.70**: Good match (score > 50)
- **0.50**: Weak match (score < 50)

## Resolution Decision Rules

- **Auto-resolve**: Confidence >= threshold (default 0.7)
- **Human review**: Confidence < threshold
- **No match**: No candidates found or search failed

## Environment Variables

- `BEDROCK_REGION`: AWS region for Bedrock (default: AWS_REGION)
- `AWS_REGION`: AWS region
- `ENTITY_DISCOVERY_FUNCTION`: ARN of Entity Discovery Proxy Lambda
- `GLUE_CATALOG_DATABASE`: Name of Glue Catalog database
- `DATA_BUCKET`: S3 bucket containing unstructured data
- `RDS_CLUSTER_ARN`: RDS Aurora cluster ARN
- `RDS_SECRET_ARN`: Secrets Manager ARN for RDS credentials
- `DATABASE_NAME`: Database name (default: postgres)

## Building and Deploying

### Build Docker Image

```bash
cd src/agents/entity-resolution-agent
docker build -t entity-resolution-agent .
```

### Deploy to AgentCore Runtime

Deployment is handled via CDK stack (see infrastructure code).

```bash
npx cdk deploy --all
```

## Integration with System

The Entity Resolution Agent is part of the automatic discovery and integration pipeline:

```
┌─────────────────────────────────────────────────────────┐
│          Entity Discovery Agent                          │
│          (Discovers entity types)                        │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
┌─────────────────────────────────────────────────────────┐
│          Entity Resolution Agent (THIS AGENT)            │
│                                                          │
│  1. Get entity catalog                                  │
│  2. Search structured database for candidates          │
│  3. Calculate similarity scores                         │
│  4. Resolve entities with confidence scores            │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
┌─────────────────────────────────────────────────────────┐
│          Entity Resolution Proxy Lambda                  │
│          (Caches results, manages invocations)           │
└────────────────┬────────────────────────────────────────┘
                 │
                 ↓
        Neptune Knowledge Graph
        (Creates resolved entity links)
```

## Model and Performance

- **Model**: Claude Sonnet 4.5 (excellent for nuanced matching decisions)
- **Typical invocation time**: 10-30 seconds (depends on batch size)
- **Caching**: Results cached by proxy Lambda (24-hour TTL)
- **Cost**: ~$0.01-0.05 per batch resolution (depends on batch size)

## Use Cases

1. **Document Processing**: Resolve entity mentions when processing new documents
2. **Knowledge Graph Enhancement**: Link unstructured mentions to structured entities
3. **Data Integration**: Connect information across structured and unstructured sources
4. **Quality Assurance**: Identify potential entity inconsistencies
5. **Search Enhancement**: Enable cross-source entity search

## Future Enhancements

1. **Machine Learning**: Train custom entity matching models
2. **Context-Aware Matching**: Use document context for disambiguation
3. **Relationship-Based Resolution**: Use entity relationships to improve matching
4. **Feedback Loop**: Learn from user corrections
5. **Multi-Language Support**: Support entity resolution across languages
