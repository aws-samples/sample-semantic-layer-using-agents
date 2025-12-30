# Schema Discovery Agent

An AI agent deployed on Amazon Bedrock AgentCore Runtime that automatically discovers and analyzes database schemas from AWS Glue Data Catalog.

## Features

- **Automatic Schema Discovery**: Queries Glue Catalog to retrieve all tables and their metadata
- **Relationship Inference**: Analyzes naming patterns to infer foreign key relationships
- **Semantic Descriptions**: Generates human-readable descriptions of tables and columns
- **SQL Prompt Generation**: Creates tailored SQL generation prompts for query generation

## Architecture

The agent uses the Strands framework and provides four specialized tools:

1. **get_database_tables**: Retrieves all tables from a Glue Catalog database
2. **analyze_table_relationships**: Infers relationships between tables
3. **generate_schema_description**: Creates semantic descriptions
4. **generate_sql_prompt**: Generates SQL generation prompts

## Deployment

### Prerequisites

- AWS Account with Bedrock AgentCore access
- AWS Glue Data Catalog with populated schema
- Docker installed (for local testing)

### Deploy to AgentCore Runtime

The agent is deployed via CDK as part of the semantic layer infrastructure:

```typescript
const schemaDiscoveryArtifact = agentcore.AgentRuntimeArtifact.fromAsset(
  path.join(__dirname, '../../src/agents/schema-discovery-agent')
);

const schemaDiscoveryRuntime = new agentcore.Runtime(this, 'SchemaDiscoveryRuntime', {
  runtimeName: `${deploymentName}-schema-discovery`,
  agentRuntimeArtifact: schemaDiscoveryArtifact,
  modelId: 'global.anthropic.claude-sonnet-4-5-20250929-v1:0',
});
```

### Local Testing

For local development and testing:

```bash
# Navigate to agent directory
cd src/agents/schema-discovery-agent

# Create virtual environment
uv venv
source .venv/bin/activate  # or `.venv\Scripts\activate` on Windows

# Install dependencies
uv pip install -r requirements.txt

# Set environment variables
export AWS_REGION=us-west-2
export MODEL_ID=global.anthropic.claude-sonnet-4-5-20250929-v1:0

# Run the agent locally
python agent.py
```

## Usage

### Payload Format

The agent accepts the following payload:

```json
{
  "database_name": "your-glue-catalog-database",
  "action": "full_analysis"
}
```

**Actions**:
- `discover`: Discover and describe the schema
- `generate_prompt`: Generate SQL generation prompt only
- `full_analysis`: Complete analysis (default)

### Example Invocation

```python
import boto3

agentcore = boto3.client('bedrock-agentcore-runtime')

response = agentcore.invoke_agent(
    agentId='schema-discovery-agent',
    agentAliasId='PROD',
    inputText=json.dumps({
        "database_name": "northwind-catalog",
        "action": "full_analysis"
    }),
    sessionId="schema-discovery-session"
)
```

### Response Format

```json
{
  "status": "success",
  "database": "northwind-catalog",
  "action": "full_analysis",
  "result": {
    "schema_summary": {
      "table_count": 10,
      "relationship_count": 15,
      "tables": [...],
      "relationships": [...]
    },
    "sql_prompt": "You are an expert SQL query generator..."
  }
}
```

## Integration with Semantic Layer

The Schema Discovery Agent is invoked by the **Schema Discovery Proxy Lambda**, which:

1. Caches results in DynamoDB for performance
2. Invalidates cache on schema changes
3. Provides results to query generation Lambda
4. Updates when schema change detector fires

## Tools

### get_database_tables

Retrieves all tables from a Glue Catalog database with columns, types, and metadata.

**Input**: `database_name` (string)
**Output**: Dictionary with tables list

### analyze_table_relationships

Analyzes relationships between tables based on naming patterns (e.g., `customer_id` → `customers.id`).

**Input**: `database_name` (string), `tables` (list)
**Output**: Dictionary with relationships list

### generate_schema_description

Generates semantic descriptions of tables and their purposes.

**Input**: `tables` (list), `relationships` (list)
**Output**: Dictionary with schema summary

### generate_sql_prompt

Creates a tailored SQL generation prompt based on the discovered schema.

**Input**: `schema_description` (dict)
**Output**: Dictionary with SQL prompt

## Environment Variables

- `AWS_REGION`: AWS region for Glue Catalog (default: `us-west-2`)
- `MODEL_ID`: Bedrock model ID (default: `global.anthropic.claude-sonnet-4-5-20250929-v1:0`)

## IAM Permissions Required

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "glue:GetDatabase",
        "glue:GetTables",
        "glue:GetTable"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "bedrock:InvokeModel"
      ],
      "Resource": "arn:aws:bedrock:*::foundation-model/*"
    }
  ]
}
```

## Error Handling

The agent includes comprehensive error handling:

- Returns error status in response
- Logs errors to AgentCore logs
- Gracefully handles missing databases or tables
- Provides descriptive error messages

## Performance Considerations

- Results are cached by the proxy Lambda in DynamoDB
- Cache is invalidated when schema changes are detected
- Agent uses pagination for large databases
- Concurrent tool execution for efficiency

## Future Enhancements

- Support for additional relationship types (1:many, many:many)
- Integration with AWS Lake Formation for column-level security
- Support for nested data types (JSON, arrays)
- Multi-database schema discovery
- Cross-database relationship inference
