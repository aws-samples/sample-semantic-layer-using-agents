# AI-Ready Semantic Layer

A **fully data-agnostic** semantic layer architecture that makes diverse data sources accessible to GenAI systems and agents. This system automatically discovers your database schema and unstructured documents, constructs dynamic graphs and relationships, and provides AI-friendly interfaces.

## AI disclaimer

A large portion of this project was created using AI coding assistants.

## Key Features

✨ **Zero Configuration Required**: No hard-coded schemas or business logic - the system learns from your data

🔍 **Automatic Discovery**: Discovers database schemas, entity types, relationships, and document patterns automatically

🤖 **AI-Native Design**: Built with Amazon Bedrock AgentCore for production-ready AI agent deployment

🔗 **Multi-Source Integration**: Unifies structured data (PostgreSQL), unstructured documents (S3), and knowledge graphs (Neptune)

📊 **Production Ready**: Includes monitoring, caching, cost optimization, and security best practices

🎯 **Bring Your Own Data**: Works with any PostgreSQL database and documents - see [BYOD Guide](docs/BYOD_GUIDE.md)

## What Makes This Different?

**Traditional Approach**: Hard-code database schemas → Write custom SQL generators → Manually link documents to entities → Maintain complex integration code

**This System**: Deploy infrastructure → Load your data → System automatically discovers everything → Start querying

The system includes three specialized **Discovery Agents** that run on Amazon Bedrock AgentCore:
- **Schema Discovery Agent**: Analyzes database structure, infers relationships, generates SQL prompts
- **Entity Discovery Agent**: Identifies entity types from both structured and unstructured data
- **Entity Resolution Agent**: Automatically links entity mentions in documents to database records

## Scope

This is a demo project. It is not to be used in production settings without additional work.

This project shows conceptually how to build a semantic layer, but it has open areas for improvement. These include:

* Using more advanced techniques to populate the ontology.
* Adding more business rules to the ontology metadata, and using them in the agents
* Dealing with other types of data like NoSQL databases

## Getting Started

### Prerequisites

- AWS account with admin access
- AWS CLI configured with named profile (not default)
- Node.js 18+, Python 3.12+, AWS CDK
- Bedrock access to Claude Sonnet 4.5 enabled
- Review [Cost Estimation Guide](docs/COST_ESTIMATION.md) (~$200-500/month for dev/test)

**See the comprehensive [Prerequisites Guide](docs/PREREQUISITES.md)** for AWS account requirements, regional availability, and software dependencies.

### Deployment

**For complete deployment instructions, see [Deployment Guide](docs/DEPLOYMENT.md)**

**Quick commands:**
```bash
git clone <your-repo-url>
cd semantic-layer/infrastructure
npm install
export AWS_PROFILE=your-profile-name
cdk bootstrap  # First time only
cdk deploy --all
```

Deployment takes ~30-45 minutes and creates ~150 AWS resources (VPC, RDS, Neptune, OpenSearch, AgentCore, Lambda, API Gateway, DynamoDB, S3).

### Load Data

**Option 1 - Northwind sample data**: Run `./scripts/load-data-via-jumphost.sh`

**Option 2 - Your own data**: See [BYOD Guide](docs/BYOD_GUIDE.md) for using your PostgreSQL database and documents.

The system automatically discovers all tables, relationships, entity types, and semantic connections.

## Architecture

### High-Level Overview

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

**For detailed architecture**: See [Architecture Documentation](docs/ARCHITECTURE.md)

### Visual Diagrams

Detailed architecture diagrams are available in the [`demo-diagrams/`](demo-diagrams/) directory:

- **Architecture Diagram** ([PNG](demo-diagrams/1-architecture-diagram.png)) - High-level system architecture
- **Before/After** ([Combined PNG](demo-diagrams/5-before-after.png)) - Traditional vs. semantic layer approach
- **Timeline Story** ([Source](demo-diagrams/3-timeline-incident.mmd)) - Real-world use case
- **Demo Flow** ([Source](demo-diagrams/4-demo-flow.mmd)) - Progressive complexity demonstration

See the [Diagram Usage Guide](demo-diagrams/DIAGRAM-USAGE-GUIDE.md) for presentation tips.

## API Overview

The semantic layer provides RESTful APIs with AWS IAM authentication:

**Discovery APIs** - Automatically analyze your data sources:
- `/v3/discover/schema` - Database schema and relationships
- `/v3/discover/entities` - Entity types from databases and documents
- `/v3/discover/resolve` - Link document mentions to database records

**Query APIs** - Natural language access to all data:
- `/v3/query` - Text-to-SQL conversion
- `/v3/embeddings` - Semantic search with vector embeddings
- `/v3/reasoning` - Multi-hop graph traversal
- `/v3/orchestrate` - Agent coordination for complex queries

**For complete API documentation, examples, and SDKs, see [API Reference](docs/API_REFERENCE.md)**

## Use Cases

The semantic layer solves complex business problems that are impossible with traditional systems:

**Cross-Domain Analysis**: "Which products mentioned in customer complaints are supplied by European suppliers?"
- Combines: Document search → Entity extraction → Graph traversal → Database queries
- Traditional approach: Hours of manual work
- Semantic layer: Seconds with full context

**Relationship Discovery**: "Show the complete supply chain for this product, including any quality issues"
- Traces: Supplier → Product → Orders → Customers → Related documents
- Reveals connections invisible to traditional SQL

**Semantic Search**: "Find products similar to 'creamy European cheese for entertaining'"
- Understands meaning, not keywords
- Returns relevant products even without exact text matches

**For detailed scenarios, testing commands, and demos, see [Demo Guide](docs/DEMO_GUIDE.md)**

## Documentation

### Core Guides

- **[Prerequisites Guide](docs/PREREQUISITES.md)** - AWS account requirements and setup
- **[Deployment Guide](docs/DEPLOYMENT.md)** - Complete deployment instructions
- **[API Reference](docs/API_REFERENCE.md)** - API endpoints, examples, and SDKs
- **[Demo Guide](docs/DEMO_GUIDE.md)** - Testing, scenarios, and presentations
- **[Architecture Documentation](docs/ARCHITECTURE.md)** - System design and technical details

### Additional Resources

- **[BYOD Guide](docs/BYOD_GUIDE.md)** - Using your own database and documents
- **[Cost Estimation Guide](docs/COST_ESTIMATION.md)** - Cost breakdown and optimization
- **[Event-Driven Architecture](docs/EVENT_DRIVEN_ARCHITECTURE.md)** - S3 events and automation
- **[Testing Guide](docs/TESTING.md)** - Testing procedures
- **[UI Guide](docs/UI_GUIDE.md)** - UI deployment and usage

## Cost Estimation

**Development/Testing**: ~$200-250/month (optimized)
**Production Light**: ~$675/month (100 queries/day)
**Production Moderate**: ~$815/month (1,000 queries/day)
**Production Heavy**: ~$2,177/month (10,000+ queries/day)

**Major cost drivers**:
- Amazon Neptune: ~$250/month (always-on graph database)
- Amazon Bedrock: ~$5-500/month (varies by usage)
- RDS Aurora Serverless v2: ~$45-200/month (ACU-based)
- OpenSearch: ~$30-250/month (instance-based)

**See [Cost Estimation Guide](docs/COST_ESTIMATION.md)** for:
- Detailed service-by-service breakdown
- 4 usage scenarios with cost tables
- Cost optimization strategies
- Monitoring and budget setup

## Project Structure

```
semantic-layer/
├── infrastructure/              # AWS CDK infrastructure code
│   ├── bin/
│   │   └── semantic-layer.ts   # CDK app entry point
│   ├── lib/
│   │   └── semantic-layer-stack.ts  # Complete stack (~1,500 lines)
│   ├── cdk.context.json        # Configuration (database name, etc.)
│   └── package.json
├── src/
│   ├── agents/                 # AgentCore discovery agents (Strands)
│   │   ├── schema-discovery-agent/
│   │   ├── entity-discovery-agent/
│   │   └── entity-resolution-agent/
│   ├── agentcore/              # AgentCore query agents
│   │   ├── bedrock-integration/
│   │   ├── multi-hop-reasoning/
│   │   ├── vector-embeddings/
│   │   └── agent-orchestrator/
│   └── lambda/                 # Lambda functions
│       ├── schema-discovery-proxy/
│       ├── entity-discovery-proxy/
│       ├── entity-resolution-proxy/
│       └── ...
├── scripts/
│   ├── deploy.sh              # Deployment script
│   ├── load-data-via-jumphost.sh
│   ├── populate-neptune-via-jumphost.sh
│   └── populate-opensearch-via-jumphost.sh
├── data/
│   ├── northwind_ddl.sql      # Sample database schema
│   ├── northwind_data.sql     # Sample structured data
│   └── unstructured/          # Sample documents
├── docs/                      # Comprehensive documentation
│   ├── PREREQUISITES.md
│   ├── DEPLOYMENT.md
│   ├── BYOD_GUIDE.md
│   ├── ARCHITECTURE.md
│   ├── COST_ESTIMATION.md
│   └── ...
└── README.md                  # This file
```

## Technology Stack

**Infrastructure**: AWS CDK (TypeScript)
**AI Framework**: Amazon Strands
**AI Model**: Claude Sonnet 4.5 (`global.anthropic.claude-sonnet-4-5-20250929-v1:0`)
**Runtime**: Amazon Bedrock AgentCore Runtime
**Languages**: Python 3.12 (Lambda/Agents), TypeScript (CDK)

**AWS Services**:
- **Compute**: Lambda, AgentCore, EC2 (jump host)
- **Storage**: S3, RDS Aurora PostgreSQL, Neptune, OpenSearch, DynamoDB, ElastiCache Redis
- **AI/ML**: Amazon Bedrock (Claude, Titan Embeddings), Amazon Comprehend, Amazon Textract
- **Integration**: API Gateway (IAM auth), Step Functions, EventBridge, AWS Glue
- **Security**: Secrets Manager, IAM, VPC, Security Groups

## Event-Driven Processing

### Automatic Document Processing

Upload a file to S3 → Automatic workflow executes:

```bash
aws s3 cp my-document.pdf s3://$BUCKET/unstructured/documents/my-document.pdf
```

**What happens automatically**:
1. ✅ S3 event triggers Step Functions workflow
2. ✅ Text extracted (Textract for PDFs/images)
3. ✅ Entities identified (Amazon Comprehend)
4. ✅ Vector embeddings generated (Bedrock Titan)
5. ✅ Indexed in OpenSearch
6. ✅ Metadata tracked in DynamoDB

**Processing time**: 2-10 seconds per document
**Supported formats**: PDF, PNG, JPG, TXT, MD, DOCX, DOC

See [Event-Driven Architecture](docs/EVENT_DRIVEN_ARCHITECTURE.md) for details.

## Cleanup

To delete all resources and avoid ongoing charges:

```bash
export AWS_PROFILE=your-profile-name

# Empty S3 buckets first
BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)
aws s3 rm s3://$BUCKET --recursive

VECTOR_BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`VectorBucketName`].OutputValue' \
  --output text)
aws s3 rm s3://$VECTOR_BUCKET --recursive

SNAPSHOTS_BUCKET=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`SchemaSnapshotsBucketName`].OutputValue' \
  --output text)
aws s3 rm s3://$SNAPSHOTS_BUCKET --recursive

# Delete stack
cd infrastructure
npx cdk destroy SemanticLayerStack --force
```

**Note**: Some resources may require manual deletion (Neptune snapshots, etc.)

## Key Features

### Agent Orchestration

The system uses Amazon Strands framework and AgentCore to coordinate complex queries across multiple services automatically. Complex questions that require data from Neptune, OpenSearch, RDS, and Bedrock are handled seamlessly.

### Schema Evolution

The system automatically detects database schema changes via AWS Glue, analyzes impact, and proposes updates. Safe changes are auto-applied; destructive changes require approval. Full rollback capability included.

## UI Access

The system includes a web UI for testing and demonstration. Since it's in a private subnet, use SSM port forwarding:

```bash
# Get UI instance ID
INSTANCE_ID=$(aws cloudformation describe-stacks --stack-name SemanticLayerStack \
  --query 'Stacks[0].Outputs[?OutputKey==`UIInstanceId`].OutputValue' \
  --output text)

# Start port forwarding (local 8080 → instance 80)
aws ssm start-session \
  --target $INSTANCE_ID \
  --document-name AWS-StartPortForwardingSession \
  --parameters "portNumber=80,localPortNumber=8080"
```

**Access**: Open browser to `http://localhost:8080`

See [UI Guide](docs/UI_GUIDE.md) for details.

## Security

**Network Security**:
- All databases in private subnets (no internet access)
- VPC endpoints for S3 (no NAT Gateway charges)
- Security groups with least-privilege rules

**Data Protection**:
- Encryption at rest (S3, RDS, Neptune, OpenSearch)
- Encryption in transit (TLS 1.2+)
- Secrets Manager for database credentials
- No plaintext credentials in code

**Access Control**:
- API Gateway with IAM authorization
- IAM roles with minimum required permissions
- Fine-grained resource-level permissions

See [Architecture Documentation](docs/ARCHITECTURE.md) for security details.

## Contributing

This is a reference implementation for learning and demonstration purposes. Feel free to fork and adapt for your own use cases.

**To contribute**:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## Support

For issues or questions:
- **Documentation**: See `docs/` directory for comprehensive guides
- **Troubleshooting**: Check [Deployment Guide](docs/DEPLOYMENT.md) and [BYOD Guide](docs/BYOD_GUIDE.md)
- **Issues**: Create an issue in the repository

## Acknowledgments

This system leverages:
- **Amazon Bedrock AgentCore** for production-ready AI agent deployment
- **Amazon Strands** framework for agent development
- **Claude Sonnet 4.5** for advanced reasoning and discovery
- **AWS CDK** for infrastructure as code
- **Northwind Database** for sample data

## Next Steps

After deploying the sample system:

1. **Try the demos**: Run `./scripts/test_semantic_integration.sh` and see [Demo Guide](docs/DEMO_GUIDE.md)
2. **Load your data**: Follow [BYOD Guide](docs/BYOD_GUIDE.md) to replace Northwind with your data
3. **Explore the architecture**: Review [Architecture Documentation](docs/ARCHITECTURE.md)
4. **Optimize for production**: See [Cost Estimation Guide](docs/COST_ESTIMATION.md) and [Deployment Guide](docs/DEPLOYMENT.md)

## Cautionary notes

This is a demonstration system. Do not use it in production without further review, and do not use production data. Review this project to ensure it follows your own security policies.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.

