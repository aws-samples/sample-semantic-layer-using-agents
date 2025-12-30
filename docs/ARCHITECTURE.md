# System Architecture

This document provides a comprehensive overview of the AI-Ready Semantic Layer architecture, including all components, data flows, and integration patterns.

## Table of Contents
- [Architecture Overview](#architecture-overview)
- [Core Components](#core-components)
- [Discovery System](#discovery-system)
- [Data Layer](#data-layer)
- [AI Layer](#ai-layer)
- [API Layer](#api-layer)
- [Data Flow Patterns](#data-flow-patterns)
- [Security Architecture](#security-architecture)
- [Scalability Considerations](#scalability-considerations)

## Architecture Overview

The AI-Ready Semantic Layer is a multi-tier system that makes diverse data sources accessible to GenAI systems and agents through automatic discovery, integration, and intelligent query processing.

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                          API Gateway (IAM Auth)                      │
│                     /v2/*  |  /v3/*  |  /v3/discover/*               │
└────────────────────────────────┬────────────────────────────────────┘
                                 │
                 ┌───────────────┴────────────────┐
                 │                                │
         ┌───────▼──────────┐          ┌────────▼─────────┐
         │ Discovery System  │          │  Query System     │
         │  (AgentCore)     │          │  (AgentCore)     │
         └───────┬───────────┘          └────────┬─────────┘
                 │                                │
    ┌────────────┴──────────────┐    ┌───────────┴──────────┐
    │                           │    │                       │
┌───▼────┐  ┌────▼─────┐  ┌───▼────▼────┐  ┌────▼─────┐  ┌────▼────┐
│  Glue  │  │    S3    │  │  RDS Aurora │  │  Neptune │  │OpenSearch│
│Catalog │  │Documents │  │(PostgreSQL) │  │  Graph   │  │ Vector   │
└────────┘  └──────────┘  └─────────────┘  └──────────┘  └─────────┘
```

### Key Principles

1. **Data-Agnostic**: No hard-coded schemas or business logic
2. **Automatic Discovery**: System learns from data, not configuration
3. **Modular**: Each component can be updated independently
4. **AI-Native**: Built for LLM consumption from the ground up
5. **Secure**: IAM-based auth, private VPC, encrypted storage

## Core Components

### 1. Data Sources

#### RDS Aurora PostgreSQL Serverless v2
- **Purpose**: Primary structured data storage
- **Configuration**: 0.5-2 ACU auto-scaling
- **Access**: Private subnet only, Data API enabled
- **Backup**: Automated daily snapshots, 7-day retention

#### Amazon Neptune
- **Purpose**: Knowledge graph for entity relationships
- **Instance**: db.r5.large
- **Access**: Private subnet, Gremlin endpoint
- **Backup**: Continuous backup, point-in-time recovery

#### Amazon OpenSearch Service
- **Purpose**: Vector search for documents and embeddings
- **Instance**: t3.small.search (dev), m5.large.search (prod)
- **Access**: Private subnet, VPC endpoint
- **Indexes**: Separate indexes for products, documents, entities

#### Amazon S3
- **Purpose**: Unstructured document storage
- **Buckets**:
  - `semantic-layer-data-*`: Source documents
  - `semantic-layer-vector-*`: Cached embeddings
  - `semantic-layer-schema-*`: Schema snapshots
- **Access**: VPC endpoint, IAM policies

#### AWS Glue Data Catalog
- **Purpose**: Metadata and schema repository
- **Components**:
  - Database: Stores table definitions
  - Connection: JDBC connection to RDS
  - Crawler: Automatic schema discovery
- **Updates**: Triggered by schema changes, manual, or scheduled

### 2. Discovery Agents (Amazon Bedrock AgentCore)

All discovery agents run on Amazon Bedrock AgentCore Runtime, providing:
- Serverless deployment and auto-scaling
- Built-in observability and tracing
- Managed lifecycle and versioning
- Integration with AWS services

#### Schema Discovery Agent
```
Location: src/agents/schema-discovery-agent/
Runtime: Amazon Bedrock AgentCore Runtime
Model: Claude Sonnet 4.5
Framework: Strands
```

**Responsibilities**:
- Query AWS Glue Catalog for table definitions
- Analyze column data types and constraints
- Infer relationships from foreign keys and naming patterns
- Generate semantic descriptions for tables and columns
- Create SQL generation prompts for LLMs

**Tools**:
1. `get_database_tables`: Retrieve all tables from Glue Catalog
2. `analyze_relationships`: Infer FK relationships
3. `generate_descriptions`: Create semantic metadata
4. `generate_sql_prompt`: Build LLM-ready prompts

**Output**: Structured schema with relationships and SQL generation guidance

#### Entity Discovery Agent
```
Location: src/agents/entity-discovery-agent/
Runtime: Amazon Bedrock AgentCore Runtime
Model: Claude Sonnet 4.5
Framework: Strands
```

**Responsibilities**:
- Identify entity types from database schema
- Sample and analyze unstructured documents
- Extract entity patterns from documents
- Generate custom extraction prompts for each entity type
- Unify structured and unstructured entity catalogs

**Tools**:
1. `get_structured_entity_types`: Get entities from schema
2. `sample_unstructured_documents`: Sample docs from S3
3. `extract_entity_patterns`: Identify entity mentions
4. `generate_extraction_prompts`: Create extraction templates

**Output**: Unified entity catalog with extraction specifications

#### Entity Resolution Agent
```
Location: src/agents/entity-resolution-agent/
Runtime: Amazon Bedrock AgentCore Runtime
Model: Claude Sonnet 4.5
Framework: Strands
```

**Responsibilities**:
- Resolve entity mentions from documents to database records
- Multi-signal matching (exact, partial, similarity)
- Confidence scoring for all matches
- Flag low-confidence matches for human review

**Tools**:
1. `get_entity_catalog`: Retrieve discovered entity types
2. `search_structured_entities`: Query database for candidates
3. `calculate_similarity`: Score matches with multiple signals
4. `resolve_entities_batch`: Batch resolution with confidence

**Output**: Resolved entities with confidence scores and unresolved list

### 3. Proxy Lambda Functions

Proxy Lambdas provide caching, error handling, and API integration for AgentCore agents.

#### Schema Discovery Proxy
```
Location: src/lambda/schema-discovery-proxy/
Trigger: API Gateway POST /v3/discover/schema
Cache: DynamoDB (24hr TTL)
```

**Flow**:
1. Receive schema discovery request
2. Generate cache key (database_name hash)
3. Check DynamoDB cache → return if hit
4. Invoke Schema Discovery AgentCore Runtime
5. Cache result in DynamoDB
6. Return structured response

#### Entity Discovery Proxy
```
Location: src/lambda/entity-discovery-proxy/
Trigger: API Gateway POST /v3/discover/entities
Cache: DynamoDB (24hr TTL)
```

**Flow**:
1. Receive entity discovery request
2. Generate cache key (database_name + bucket + prefix hash)
3. Check DynamoDB cache → return if hit
4. Invoke Entity Discovery AgentCore Runtime
5. Cache result in DynamoDB
6. Return entity catalog

#### Entity Resolution Proxy
```
Location: src/lambda/entity-resolution-proxy/
Trigger: API Gateway POST /v3/discover/resolve
Cache: DynamoDB (24hr TTL)
```

**Flow**:
1. Receive entity resolution request
2. Generate cache key (sorted mentions + threshold hash)
3. Check DynamoDB cache → return if hit
4. Invoke Entity Resolution AgentCore Runtime
5. Cache result in DynamoDB
6. Return resolutions and unresolved list

### 4. Query Processing Agents (AgentCore)

#### Bedrock Integration Agent
```
Location: src/agentcore/bedrock-integration/
Purpose: SQL generation and query execution
```

**Capabilities**:
- Generate SQL from natural language using discovered schema
- Execute SQL via RDS Data API
- Format results for LLM consumption
- Handle query errors and retries

#### Multi-Hop Reasoning Agent
```
Location: src/agentcore/multi-hop-reasoning/
Purpose: Graph traversal and reasoning
```

**Capabilities**:
- Navigate Neptune knowledge graph
- Multi-hop entity relationship traversal
- Path finding between entities
- Reasoning over graph structure

#### Vector Embeddings Agent
```
Location: src/agentcore/vector-embeddings/
Purpose: Semantic search and document retrieval
```

**Capabilities**:
- Generate embeddings via Bedrock Titan Embeddings
- Index documents in OpenSearch
- Semantic similarity search
- Hybrid search (keyword + vector)

#### Orchestrator Agent
```
Location: src/agentcore/agent-orchestrator/
Purpose: Coordinate multi-agent workflows
```

**Capabilities**:
- Decompose complex queries
- Route to appropriate agents
- Aggregate results from multiple sources
- Synthesize final answers

## Discovery System

The discovery system automatically learns about your data without configuration.

### Discovery Pipeline

```
┌──────────────────────────────────────────────────────────────┐
│ Step 1: Schema Discovery                                     │
│ ┌─────────────┐    ┌──────────────┐    ┌─────────────────┐ │
│ │ Glue Crawler│ →  │Schema         │ →  │ Schema         │ │
│ │ Runs        │    │Discovery      │    │ Cache          │ │
│ │             │    │Agent          │    │ (24hr)         │ │
│ └─────────────┘    └──────────────┘    └─────────────────┘ │
└──────────────────────────────────────────────────────────────┘
                             ↓
┌──────────────────────────────────────────────────────────────┐
│ Step 2: Entity Discovery                                     │
│ ┌─────────────┐    ┌──────────────┐    ┌─────────────────┐ │
│ │ Schema +    │ →  │Entity         │ →  │ Entity         │ │
│ │ S3 Documents│    │Discovery      │    │ Catalog        │ │
│ │             │    │Agent          │    │ Cache          │ │
│ └─────────────┘    └──────────────┘    └─────────────────┘ │
└──────────────────────────────────────────────────────────────┘
                             ↓
┌──────────────────────────────────────────────────────────────┐
│ Step 3: Neptune Population                                   │
│ ┌─────────────┐    ┌──────────────┐    ┌─────────────────┐ │
│ │ Entity      │ →  │Dynamic        │ →  │ Neptune        │ │
│ │ Catalog     │    │Neptune        │    │ Knowledge      │ │
│ │             │    │Populator      │    │ Graph          │ │
│ └─────────────┘    └──────────────┘    └─────────────────┘ │
└──────────────────────────────────────────────────────────────┘
                             ↓
┌──────────────────────────────────────────────────────────────┐
│ Step 4: Entity Resolution                                    │
│ ┌─────────────┐    ┌──────────────┐    ┌─────────────────┐ │
│ │ Document    │ →  │Entity         │ →  │ Resolved       │ │
│ │ Entities    │    │Resolution     │    │ Links          │ │
│ │             │    │Agent          │    │ (Documents→DB) │ │
│ └─────────────┘    └──────────────┘    └─────────────────┘ │
└──────────────────────────────────────────────────────────────┘
```

### Discovery Trigger Events

1. **Manual**: API call to discovery endpoints
2. **Scheduled**: EventBridge rule (daily/weekly)
3. **Schema Change**: Glue crawler completion event
4. **Data Upload**: S3 event on unstructured/ prefix
5. **Cache Invalidation**: Explicit invalidation request

## Data Layer

### Data Storage Strategy

#### Hot Data (Frequent Access)
- **RDS Aurora**: Operational data, frequent queries
- **Neptune**: Active entity relationships
- **OpenSearch**: Recent documents, active indexes
- **Redis**: Session data, temporary state

#### Warm Data (Periodic Access)
- **S3 Standard**: Unstructured documents
- **DynamoDB**: Discovery cache, metadata

#### Cold Data (Archival)
- **S3 Intelligent-Tiering**: Old documents
- **RDS Snapshots**: Historical backups
- **Neptune Backups**: Graph snapshots

### Data Synchronization

```
RDS (Source of Truth)
  ↓
  ├─→ AWS Glue Catalog (Schema)
  ├─→ Neptune (Entity Graph)
  └─→ OpenSearch (Searchable Entities)

S3 Documents (Source of Truth)
  ↓
  ├─→ OpenSearch (Vector Embeddings)
  └─→ Neptune (Entity Links)
```

**Consistency Model**: Eventual consistency with 24hr cache TTL

## AI Layer

### Model Selection Strategy

| Use Case | Model | Reasoning |
|----------|-------|-----------|
| Schema Discovery | Claude Sonnet 4.5 | Complex reasoning, schema understanding |
| Entity Discovery | Claude Sonnet 4.5 | Pattern recognition, NLP |
| Entity Resolution | Claude Sonnet 4.5 | Similarity judgment, ambiguity resolution |
| SQL Generation | Claude Sonnet 4.5 | Code generation, SQL expertise |
| Orchestration | Claude Sonnet 4.5 | Multi-step planning, coordination |
| Embeddings | Titan Embeddings G1 | Cost-effective, good quality |

### Agent Coordination

```
User Query
    ↓
Orchestrator Agent
    ├─→ Schema Discovery Agent (if needed)
    ├─→ Entity Discovery Agent (if needed)
    ├─→ SQL Generation Agent
    ├─→ Vector Search Agent
    └─→ Graph Reasoning Agent
         ↓
Orchestrator synthesizes results
         ↓
    Final Answer
```

## API Layer

### API Gateway Configuration

```
REST API with IAM Authorization
├── /v2 (Legacy endpoints)
│   ├── /discover (POST) - Schema discovery
│   ├── /ontology (GET/POST) - Ontology retrieval
│   ├── /ingest (POST) - Data ingestion
│   └── /documents (GET/POST) - Document operations
│
└── /v3 (Current endpoints)
    ├── /query (POST) - SQL generation & execution
    ├── /embeddings (POST) - Vector operations
    ├── /reasoning (POST) - Graph reasoning
    ├── /agents (POST) - MCP agent operations
    ├── /orchestrate (POST) - Direct orchestration
    │   ├── /start (POST) - Async orchestration
    │   ├── /status/{id} (GET) - Check status
    │   └── /result/{id} (GET) - Get result
    ├── /discover (Discovery system)
    │   ├── /schema (POST) - Schema discovery
    │   ├── /entities (POST) - Entity discovery
    │   └── /resolve (POST) - Entity resolution
    └── /schema (Schema management)
        ├── /proposals (GET) - Change proposals
        ├── /versions (GET) - Schema versions
        └── /rollback/{version} (POST) - Rollback
```

### Authentication Flow

```
Client Request
    ↓
AWS SigV4 Signature
    ↓
API Gateway IAM Authorizer
    ↓
Validates IAM credentials
    ↓
Checks IAM policy
    ↓
Invokes Lambda/AgentCore
```

## Data Flow Patterns

### Pattern 1: Schema Discovery Flow

```
1. User triggers discovery
        ↓
2. API Gateway → Schema Discovery Proxy Lambda
        ↓
3. Check DynamoDB cache (cache key: database_name hash)
        ├─→ Cache HIT → Return cached schema
        └─→ Cache MISS ↓
4. Invoke Schema Discovery AgentCore Runtime
        ↓
5. Agent queries AWS Glue Catalog
        ↓
6. Agent analyzes schema, infers relationships
        ↓
7. Agent generates SQL prompts
        ↓
8. Result cached in DynamoDB (24hr TTL)
        ↓
9. Return to user
```

### Pattern 2: Entity Resolution Flow

```
1. Document processed, entities extracted
        ↓
2. API Gateway → Entity Resolution Proxy Lambda
        ↓
3. Check DynamoDB cache (cache key: mentions hash)
        ├─→ Cache HIT → Return cached resolutions
        └─→ Cache MISS ↓
4. Invoke Entity Resolution AgentCore Runtime
        ↓
5. Agent gets entity catalog (calls Entity Discovery)
        ↓
6. Agent searches RDS for candidate entities
        ↓
7. Agent calculates similarity scores
        ├─→ High confidence (>0.7) → Auto-resolve
        └─→ Low confidence (<0.7) → Flag for review
        ↓
8. Result cached in DynamoDB
        ↓
9. Return resolutions + unresolved list
```

### Pattern 3: Complex Query Flow

```
1. User asks natural language query
        ↓
2. API Gateway → Orchestrator Agent
        ↓
3. Orchestrator decomposes query
        ├─→ Need schema? → Schema Discovery Agent
        ├─→ Need SQL? → Bedrock Integration Agent
        ├─→ Need entities? → Entity Discovery Agent
        ├─→ Need graph? → Reasoning Agent
        └─→ Need documents? → Vector Agent
        ↓
4. Agents execute in parallel (where possible)
        ↓
5. Results aggregated by Orchestrator
        ↓
6. Orchestrator synthesizes final answer
        ↓
7. Return to user
```

## Security Architecture

### Network Security

```
┌─────────────────────────────────────────────────────────┐
│                      Internet                            │
└───────────────────────────┬─────────────────────────────┘
                            │
                    ┌───────▼───────┐
                    │  API Gateway  │ (Public)
                    └───────┬───────┘
                            │
┌───────────────────────────▼──────────────────────────────┐
│                        VPC                                │
│  ┌─────────────────────────────────────────────────┐    │
│  │            Public Subnets (3 AZs)               │    │
│  │              ┌──────────────┐                   │    │
│  │              │ NAT Gateway  │                   │    │
│  │              └──────┬───────┘                   │    │
│  └─────────────────────┼─────────────────────────────┘  │
│  ┌─────────────────────▼─────────────────────────────┐  │
│  │       Private Subnets with Egress (3 AZs)        │  │
│  │                                                   │  │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐       │  │
│  │  │ Lambda   │  │ Lambda   │  │ AgentCore│       │  │
│  │  │Functions │  │Proxies   │  │ Runtimes │       │  │
│  │  └──────────┘  └──────────┘  └──────────┘       │  │
│  │                                                   │  │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐       │  │
│  │  │   RDS    │  │ Neptune  │  │OpenSearch│       │  │
│  │  │  Aurora  │  │  Graph   │  │  Domain  │       │  │
│  │  └──────────┘  └──────────┘  └──────────┘       │  │
│  └───────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────┘
```

### IAM Security

**Principle of Least Privilege**:
- Each Lambda/Agent has its own IAM role
- Permissions scoped to minimum required actions
- Resource-level permissions where possible

**Key IAM Roles**:
- `Lambda-SchemaDiscoveryProxy-Role`: Glue, AgentCore, DynamoDB
- `Lambda-EntityDiscoveryProxy-Role`: S3, AgentCore, DynamoDB
- `Lambda-EntityResolutionProxy-Role`: RDS Data API, AgentCore, DynamoDB
- `AgentCore-Runtime-Role`: Bedrock, CloudWatch Logs
- `Glue-Crawler-Role`: RDS, S3, Secrets Manager

### Data Encryption

- **At Rest**:
  - S3: SSE-S3 encryption
  - RDS: AES-256 encryption
  - Neptune: Encryption enabled
  - OpenSearch: Encryption at rest
  - DynamoDB: Server-side encryption

- **In Transit**:
  - All API calls: HTTPS/TLS 1.2+
  - RDS connections: SSL/TLS
  - Neptune connections: TLS
  - Inter-service: AWS PrivateLink where available

### Secrets Management

- **RDS Credentials**: AWS Secrets Manager
- **API Keys**: Secrets Manager
- **Rotation**: Automatic rotation supported
- **Access**: IAM role-based, no hardcoded credentials

## Scalability Considerations

### Compute Scaling

| Component | Scaling Strategy | Limits |
|-----------|------------------|--------|
| Lambda Proxies | Auto-scale (1000 concurrent) | Account quota |
| AgentCore Runtimes | Managed auto-scaling | Service quota |
| RDS Aurora | Vertical (ACU 0.5-2) | Increase ACU as needed |
| Neptune | Vertical (instance type) | Manual scaling |
| OpenSearch | Horizontal (add data nodes) | Manual scaling |

### Storage Scaling

| Storage | Strategy | Considerations |
|---------|----------|----------------|
| S3 | Unlimited | Cost scales with data |
| RDS | 10GB-128TB | Auto-expands |
| Neptune | 10GB-64TB | Auto-expands |
| OpenSearch | Add nodes | EBS volume size |

### Performance Optimization

**Caching Strategy**:
1. **L1 Cache**: DynamoDB (24hr TTL) for discovery results
2. **L2 Cache**: Redis (1hr TTL) for query results
3. **L3 Cache**: OpenSearch result cache

**Query Optimization**:
1. Use discovered indexes for RDS queries
2. Batch operations where possible
3. Parallel agent invocations
4. Streaming responses for large results

**Cost Optimization**:
1. S3 Intelligent-Tiering for documents
2. RDS auto-pause when idle (dev environments)
3. OpenSearch UltraWarm for old indexes
4. DynamoDB on-demand billing

## Monitoring & Observability

### CloudWatch Metrics

**Key Metrics to Monitor**:
- Lambda invocation count and errors
- AgentCore Runtime invocations and latency
- RDS CPU, connections, storage
- Neptune CPU, queries, storage
- OpenSearch cluster status, JVM memory
- DynamoDB read/write capacity
- API Gateway 4xx/5xx errors

### Distributed Tracing

**AWS X-Ray Integration**:
- Trace requests through all components
- Visualize agent coordination
- Identify bottlenecks
- Monitor end-to-end latency

### Logging Strategy

**Log Aggregation**:
- All logs → CloudWatch Logs
- Retention: 2 weeks (adjustable)
- Log groups per component
- Structured JSON logging

**Log Levels**:
- ERROR: Critical failures
- WARN: Recoverable issues
- INFO: Normal operations
- DEBUG: Detailed troubleshooting

## Disaster Recovery

### Backup Strategy

**RDS Aurora**:
- Automated daily snapshots (7-day retention)
- Continuous backup to S3
- Point-in-time recovery (PITR)

**Neptune**:
- Automated continuous backup
- Manual snapshots before major changes
- Cross-region replication (optional)

**S3 Data**:
- Versioning enabled
- Lifecycle policies for cost optimization
- Cross-region replication (optional)

### Recovery Procedures

**RTO (Recovery Time Objective)**: ~2 hours
**RPO (Recovery Point Objective)**: ~5 minutes

**Recovery Steps**:
1. Deploy CDK stack in recovery region
2. Restore RDS from snapshot
3. Restore Neptune from backup
4. Sync S3 data from backup/replica
5. Run Glue crawler
6. Trigger discovery agents
7. Validate all endpoints

## Next Steps

For deployment and operations, see:
- `DEPLOYMENT.md` - Deployment instructions
- `COST_ESTIMATION.md` - Cost breakdown
- `BYOD_GUIDE.md` - Using your own data
- `PREREQUISITES.md` - Setup requirements
