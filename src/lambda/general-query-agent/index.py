# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
General-Purpose Query Agent using Amazon Strands
Handles all types of queries across structured, unstructured, and graph data
"""
import json
import boto3
import os
import logging
from typing import Dict, Any, List
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Strands imports
try:
    from strands import Agent, tool
    from strands.models.bedrock import BedrockModel
except ImportError:
    logger.warning("Strands not available, using mock implementation")
    Agent = None
    tool = None
    BedrockModel = None


class GeneralQueryAgent:
    """General-purpose agent that orchestrates across all semantic layer capabilities"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.s3 = boto3.client('s3')
        self.lambda_client = boto3.client('lambda')
        self.secretsmanager = boto3.client('secretsmanager')

        # Service endpoints
        self.opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT', '')
        self.neptune_endpoint = os.environ.get('NEPTUNE_ENDPOINT', '')
        self.rds_endpoint = os.environ.get('RDS_ENDPOINT', '')
        self.rds_secret_arn = os.environ.get('RDS_SECRET_ARN', '')
        self.data_bucket = os.environ.get('DATA_BUCKET', '')

        # Lambda function ARNs for delegating specialized tasks
        self.bedrock_lambda_arn = os.environ.get('BEDROCK_LAMBDA_ARN', '')
        self.vector_lambda_arn = os.environ.get('VECTOR_LAMBDA_ARN', '')
        self.reasoning_lambda_arn = os.environ.get('REASONING_LAMBDA_ARN', '')

        # Initialize Strands agent if available
        if Agent and BedrockModel:
            self.model = BedrockModel(
                model_id="us.anthropic.claude-sonnet-4-5-20250929-v1:0",
                client=self.bedrock
            )
            self.agent = Agent(
                model=self.model,
                tools=[
                    self.discover_data_sources,
                    self.query_structured_data,
                    self.search_documents,
                    self.query_knowledge_graph,
                    self.multi_hop_reasoning
                ],
                system_prompt=self._get_system_prompt()
            )
        else:
            self.agent = None

    def _get_system_prompt(self) -> str:
        return """You are an intelligent data query agent with access to a comprehensive semantic layer.

Your capabilities:
1. Query structured data in RDS (Northwind database with customers, orders, products, etc.)
2. Search unstructured documents using semantic search
3. Query knowledge graphs in Neptune for entity relationships
4. Perform multi-hop reasoning across data sources
5. Synthesize information from multiple sources

When handling queries:
- Analyze what data sources are needed
- Use appropriate tools to gather information
- Combine results intelligently
- Provide clear, evidence-based answers
- Explain your reasoning process

Always consider:
- Which data sources contain relevant information?
- Do I need to combine structured and unstructured data?
- Are there relationships in the knowledge graph I should explore?
- What's the most efficient query strategy?"""

    @tool
    def discover_data_sources(self, query: str, domain: str = None) -> Dict[str, Any]:
        """
        Discover available data sources relevant to a query.

        Args:
            query: Natural language description of needed data
            domain: Optional domain filter (e.g., 'ecommerce', 'finance')

        Returns:
            List of relevant data sources with metadata
        """
        try:
            # Query Glue catalog and metadata stores
            glue = boto3.client('glue')

            # Get databases and tables
            databases = glue.get_databases()
            relevant_sources = []

            for db in databases.get('DatabaseList', []):
                db_name = db['Name']
                tables_response = glue.get_tables(DatabaseName=db_name)

                for table in tables_response.get('TableList', []):
                    source_info = {
                        'name': f"{db_name}.{table['Name']}",
                        'type': 'structured',
                        'database': db_name,
                        'table': table['Name'],
                        'columns': [col['Name'] for col in table.get('StorageDescriptor', {}).get('Columns', [])],
                        'description': table.get('Description', ''),
                        'relevance_score': 0.8  # Would use embeddings for real scoring
                    }
                    relevant_sources.append(source_info)

            # Check for unstructured documents
            try:
                s3_response = self.s3.list_objects_v2(
                    Bucket=self.data_bucket,
                    Prefix='documents/',
                    MaxKeys=10
                )

                for obj in s3_response.get('Contents', []):
                    relevant_sources.append({
                        'name': obj['Key'],
                        'type': 'unstructured',
                        'bucket': self.data_bucket,
                        'size': obj['Size'],
                        'last_modified': obj['LastModified'].isoformat(),
                        'relevance_score': 0.7
                    })
            except Exception as e:
                logger.warning(f"Could not list S3 documents: {e}")

            return {
                'success': True,
                'sources': relevant_sources,
                'total_sources': len(relevant_sources)
            }

        except Exception as e:
            logger.error(f"Error discovering data sources: {e}")
            return {
                'success': False,
                'error': str(e),
                'sources': []
            }

    @tool
    def query_structured_data(self, natural_language_query: str) -> Dict[str, Any]:
        """
        Query structured data in RDS using natural language.
        Converts natural language to SQL and executes it.

        Args:
            natural_language_query: Question in natural language

        Returns:
            Query results from the database
        """
        try:
            # Use Bedrock to convert natural language to SQL
            prompt = f"""Given the Northwind database schema with tables:
- customers (customer_id, company_name, contact_name, city, country, phone)
- orders (order_id, customer_id, employee_id, order_date, ship_city, ship_country)
- order_details (order_id, product_id, unit_price, quantity, discount)
- products (product_id, product_name, supplier_id, category_id, unit_price, units_in_stock, discontinued)
- categories (category_id, category_name, description)
- suppliers (supplier_id, company_name, contact_name, city, country)
- employees (employee_id, last_name, first_name, title, city, country)

Generate a SQL query to answer: {natural_language_query}

Return ONLY the SQL query, no explanation."""

            response = self.bedrock.invoke_model(
                modelId='us.anthropic.claude-sonnet-4-5-20250929-v1:0',
                body=json.dumps({
                    "anthropic_version": "bedrock-2023-05-31",
                    "max_tokens": 1000,
                    "messages": [{"role": "user", "content": prompt}]
                })
            )

            response_body = json.loads(response['body'].read())
            sql_query = response_body['content'][0]['text'].strip()

            # Clean SQL query
            sql_query = sql_query.replace('```sql', '').replace('```', '').strip()

            # Execute query via Lambda function (bedrock-integration has DB connection)
            if self.bedrock_lambda_arn:
                lambda_response = self.lambda_client.invoke(
                    FunctionName=self.bedrock_lambda_arn,
                    InvocationType='RequestResponse',
                    Payload=json.dumps({
                        'action': 'execute_sql',
                        'sql_query': sql_query
                    })
                )

                result = json.loads(lambda_response['Payload'].read())
                return result
            else:
                return {
                    'success': True,
                    'sql_query': sql_query,
                    'note': 'Query generated but not executed (no Lambda ARN configured)'
                }

        except Exception as e:
            logger.error(f"Error querying structured data: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    @tool
    def search_documents(self, query: str, limit: int = 5, similarity_threshold: float = 0.7) -> Dict[str, Any]:
        """
        Search unstructured documents using semantic search.

        Args:
            query: Search query in natural language
            limit: Maximum number of results
            similarity_threshold: Minimum similarity score (0-1)

        Returns:
            Semantically similar documents
        """
        try:
            if self.vector_lambda_arn:
                lambda_response = self.lambda_client.invoke(
                    FunctionName=self.vector_lambda_arn,
                    InvocationType='RequestResponse',
                    Payload=json.dumps({
                        'action': 'semantic_search',
                        'query': query,
                        'limit': limit,
                        'similarity_threshold': similarity_threshold
                    })
                )

                result = json.loads(lambda_response['Payload'].read())
                return result
            else:
                return {
                    'success': False,
                    'error': 'Vector search Lambda not configured'
                }

        except Exception as e:
            logger.error(f"Error searching documents: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    @tool
    def query_knowledge_graph(self, entity: str, relationship_type: str = None, depth: int = 2) -> Dict[str, Any]:
        """
        Query the knowledge graph for entity relationships.

        Args:
            entity: Entity to explore (e.g., 'Customer', 'Product')
            relationship_type: Type of relationship to find
            depth: How many hops to traverse

        Returns:
            Related entities and relationships
        """
        try:
            if self.reasoning_lambda_arn:
                lambda_response = self.lambda_client.invoke(
                    FunctionName=self.reasoning_lambda_arn,
                    InvocationType='RequestResponse',
                    Payload=json.dumps({
                        'action': 'query_graph',
                        'entity': entity,
                        'relationship_type': relationship_type,
                        'depth': depth
                    })
                )

                result = json.loads(lambda_response['Payload'].read())
                return result
            else:
                return {
                    'success': False,
                    'error': 'Graph query Lambda not configured'
                }

        except Exception as e:
            logger.error(f"Error querying knowledge graph: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    @tool
    def multi_hop_reasoning(self, reasoning_query: str, max_hops: int = 4) -> Dict[str, Any]:
        """
        Perform multi-hop reasoning across data relationships.

        Args:
            reasoning_query: Complex question requiring multi-step reasoning
            max_hops: Maximum reasoning steps

        Returns:
            Reasoning paths and explanations
        """
        try:
            if self.reasoning_lambda_arn:
                lambda_response = self.lambda_client.invoke(
                    FunctionName=self.reasoning_lambda_arn,
                    InvocationType='RequestResponse',
                    Payload=json.dumps({
                        'action': 'multi_hop_reasoning',
                        'query': reasoning_query,
                        'max_hops': max_hops
                    })
                )

                result = json.loads(lambda_response['Payload'].read())
                return result
            else:
                return {
                    'success': False,
                    'error': 'Reasoning Lambda not configured'
                }

        except Exception as e:
            logger.error(f"Error in multi-hop reasoning: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def process_query(self, query: str) -> Dict[str, Any]:
        """Process a user query using the Strands agent"""
        try:
            if self.agent:
                # Use Strands agent for orchestration
                response = self.agent.run(query)

                return {
                    'success': True,
                    'query': query,
                    'answer': response.get('output', ''),
                    'reasoning': response.get('reasoning', []),
                    'sources_used': response.get('sources', []),
                    'timestamp': datetime.utcnow().isoformat()
                }
            else:
                # Fallback to direct Bedrock invocation without Strands
                return self._process_query_fallback(query)

        except Exception as e:
            logger.error(f"Error processing query: {e}")
            return {
                'success': False,
                'error': str(e),
                'query': query
            }

    def _process_query_fallback(self, query: str) -> Dict[str, Any]:
        """Fallback query processing without Strands"""
        prompt = f"""You are a data query assistant. Analyze this query and determine what data sources are needed:

Query: {query}

Available data sources:
1. Structured data in RDS (Northwind database)
2. Unstructured documents in S3
3. Knowledge graph in Neptune

Provide a brief plan for answering this query."""

        response = self.bedrock.invoke_model(
            modelId='us.anthropic.claude-sonnet-4-5-20250929-v1:0',
            body=json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 2000,
                "messages": [{"role": "user", "content": prompt}]
            })
        )

        response_body = json.loads(response['body'].read())
        answer = response_body['content'][0]['text']

        return {
            'success': True,
            'query': query,
            'answer': answer,
            'note': 'Processed without Strands framework (fallback mode)',
            'timestamp': datetime.utcnow().isoformat()
        }


def lambda_handler(event, context):
    """Lambda handler for general query agent"""
    agent = GeneralQueryAgent()

    try:
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        query = body.get('query', '')

        if not query:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'success': False,
                    'error': 'No query provided'
                })
            }

        result = agent.process_query(query)

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps(result)
        }

    except Exception as e:
        logger.error(f"Error in lambda handler: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({
                'success': False,
                'error': str(e)
            })
        }
