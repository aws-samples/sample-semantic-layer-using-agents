# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import json
import boto3
import os
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
import traceback
import psycopg2
from psycopg2.extras import RealDictCursor

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class BedrockSemanticProcessor:
    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.secretsmanager = boto3.client('secretsmanager', region_name=region)
        self.s3 = boto3.client('s3')
        self.lambda_client = boto3.client('lambda', region_name=region)

        self.vector_bucket = os.environ.get('VECTOR_BUCKET', '')
        self.opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT', '')
        self.redis_endpoint = os.environ.get('REDIS_ENDPOINT', '')
        self.rds_secret_arn = os.environ.get('RDS_SECRET_ARN', '')
        self.database_name = os.environ.get('DATABASE_NAME', 'northwind')
        self.schema_discovery_function = os.environ.get('SCHEMA_DISCOVERY_FUNCTION', '')
        self.glue_catalog_database = os.environ.get('GLUE_CATALOG_DATABASE', f'{self.database_name}-catalog')

        # Model configurations - Use global Sonnet 4.5 endpoint
        self.claude_model = 'global.anthropic.claude-sonnet-4-5-20250929-v1:0'
        self.titan_embedding_model = 'amazon.titan-embed-text-v1'

        # Database connection info (lazy loaded)
        self._db_credentials = None
        self._db_connection = None
        self._schema_prompt = None  # Cache for schema prompt

    def _get_db_credentials(self) -> Dict[str, str]:
        """Retrieve database credentials from Secrets Manager"""
        if self._db_credentials is None:
            try:
                response = self.secretsmanager.get_secret_value(SecretId=self.rds_secret_arn)
                self._db_credentials = json.loads(response['SecretString'])
                logger.info(f"Retrieved database credentials for host: {self._db_credentials.get('host')}")
            except Exception as e:
                logger.error(f"Error retrieving database credentials: {str(e)}")
                raise
        return self._db_credentials

    def _get_db_connection(self):
        """Get or create a database connection"""
        if self._db_connection is None or self._db_connection.closed:
            try:
                creds = self._get_db_credentials()
                self._db_connection = psycopg2.connect(
                    host=creds['host'],
                    port=creds.get('port', 5432),
                    database=creds.get('dbname', self.database_name),
                    user=creds['username'],
                    password=creds['password'],
                    connect_timeout=10
                )
                logger.info("Database connection established")
            except Exception as e:
                logger.error(f"Error connecting to database: {str(e)}")
                raise
        return self._db_connection

    def _get_schema_prompt(self) -> str:
        """
        Get SQL generation prompt from Schema Discovery Proxy.
        Caches the result in memory for the duration of the Lambda execution.
        """
        if self._schema_prompt is not None:
            logger.info("Using cached schema prompt")
            return self._schema_prompt

        try:
            logger.info(f"Fetching schema from Schema Discovery Proxy for database: {self.glue_catalog_database}")

            # Invoke Schema Discovery Proxy Lambda
            payload = {
                'database_name': self.glue_catalog_database,
                'action': 'generate_prompt'
            }

            response = self.lambda_client.invoke(
                FunctionName=self.schema_discovery_function,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            response_payload = json.loads(response['Payload'].read())
            logger.info(f"Schema Discovery Proxy response status: {response_payload.get('statusCode')}")

            if response_payload.get('statusCode') != 200:
                raise Exception(f"Schema Discovery Proxy failed: {response_payload}")

            body = json.loads(response_payload['body'])

            if body.get('status') != 'success':
                raise Exception(f"Schema discovery failed: {body.get('message', 'Unknown error')}")

            # Extract SQL prompt from result
            result = body.get('result', {})
            sql_prompt = result.get('result', {}).get('sql_prompt')

            if not sql_prompt:
                logger.warning("No SQL prompt in response, falling back to generic prompt")
                sql_prompt = f"""You are an expert SQL query generator for the {self.database_name} database.

Generate SQL queries based on the user's natural language request.
Use standard PostgreSQL syntax.
Always return ONLY the SQL query without explanations."""

            # Cache the prompt
            self._schema_prompt = sql_prompt
            logger.info("Schema prompt cached successfully")

            return self._schema_prompt

        except Exception as e:
            logger.error(f"Error fetching schema from proxy: {str(e)}")
            # Fallback to generic prompt
            fallback_prompt = f"""You are an expert SQL query generator for the {self.database_name} database.

Generate SQL queries based on the user's natural language request.
Use standard PostgreSQL syntax.
Always return ONLY the SQL query without explanations."""
            self._schema_prompt = fallback_prompt
            return self._schema_prompt

    def text_to_sql(self, natural_language_query: str) -> Dict[str, Any]:
        """Convert natural language to SQL using Bedrock with dynamically discovered schema"""
        try:
            # Get dynamic schema prompt from Schema Discovery Proxy
            system_prompt = self._get_schema_prompt()

            prompt = f"Generate SQL for: {natural_language_query}"

            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 1000,
                "system": system_prompt,
                "messages": [{"role": "user", "content": prompt}]
            }

            response = self.bedrock.invoke_model(
                modelId=self.claude_model,
                body=json.dumps(body)
            )

            response_body = json.loads(response['body'].read())
            sql_query = response_body['content'][0]['text'].strip()

            # Clean up SQL
            sql_query = sql_query.replace('```sql', '').replace('```', '').strip()

            return {
                'success': True,
                'sql_query': sql_query,
                'natural_language_query': natural_language_query,
                'model_used': self.claude_model,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in text_to_sql: {str(e)}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def execute_sql(self, sql_query: str, max_rows: int = 100) -> Dict[str, Any]:
        """Execute SQL query against RDS using direct connection"""
        connection = None
        cursor = None
        try:
            # Add LIMIT if not present for safety
            if 'LIMIT' not in sql_query.upper() and 'SELECT' in sql_query.upper():
                sql_query = f"{sql_query.rstrip(';')} LIMIT {max_rows}"

            connection = self._get_db_connection()
            cursor = connection.cursor(cursor_factory=RealDictCursor)

            cursor.execute(sql_query)

            # Fetch results for SELECT queries
            if sql_query.strip().upper().startswith('SELECT'):
                rows = cursor.fetchall()
                results = [dict(row) for row in rows]
            else:
                connection.commit()
                results = []

            return {
                'success': True,
                'sql_query': sql_query,
                'results': results,
                'row_count': len(results),
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error executing SQL: {str(e)}")
            if connection:
                connection.rollback()
            return {
                'success': False,
                'error': str(e),
                'sql_query': sql_query,
                'timestamp': datetime.utcnow().isoformat()
            }
        finally:
            if cursor:
                cursor.close()

    def query_structured_data(self, natural_language_query: str, execute: bool = True) -> Dict[str, Any]:
        """Convert natural language to SQL and optionally execute"""
        try:
            # Generate SQL
            sql_result = self.text_to_sql(natural_language_query)

            if not sql_result['success']:
                return sql_result

            if not execute:
                return sql_result

            # Execute SQL
            sql_query = sql_result['sql_query']
            exec_result = self.execute_sql(sql_query)

            return {
                'success': exec_result['success'],
                'natural_language_query': natural_language_query,
                'sql_query': sql_query,
                'results': exec_result.get('results', []),
                'row_count': exec_result.get('row_count', 0),
                'error': exec_result.get('error'),
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in query_structured_data: {str(e)}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def extract_complex_relationships(self, text: str, context: Dict = None) -> Dict[str, Any]:
        """Use Bedrock Claude to extract complex semantic relationships from text"""
        try:
            system_prompt = """You are an expert semantic analyzer. Extract structured relationships, concepts, and entities from text.

Return a JSON response with:
1. entities: List of entities with type, confidence, and attributes
2. relationships: List of relationship triplets (subject, predicate, object)
3. concepts: High-level concepts and themes
4. temporal_info: Time-based information and sequences
5. causal_chains: Cause-effect relationships
6. semantic_clusters: Groups of related concepts

Focus on business domain knowledge, process flows, and semantic meaning."""

            prompt = f"""
Analyze this text and extract semantic information:

Text: {text}

Context: {json.dumps(context) if context else 'None'}

Provide detailed semantic analysis in JSON format.
"""

            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 4000,
                "system": system_prompt,
                "messages": [{"role": "user", "content": prompt}]
            }

            response = self.bedrock.invoke_model(
                modelId=self.claude_model,
                body=json.dumps(body)
            )

            response_body = json.loads(response['body'].read())
            content = response_body['content'][0]['text']

            # Parse the JSON response from Claude
            try:
                semantic_data = json.loads(content)
                return {
                    'success': True,
                    'semantic_analysis': semantic_data,
                    'model_used': self.claude_model,
                    'timestamp': datetime.utcnow().isoformat()
                }
            except json.JSONDecodeError:
                return {
                    'success': True,
                    'semantic_analysis': {
                        'raw_analysis': content,
                        'entities': [],
                        'relationships': [],
                        'concepts': []
                    },
                    'model_used': self.claude_model,
                    'timestamp': datetime.utcnow().isoformat()
                }

        except Exception as e:
            logger.error(f"Error in relationship extraction: {str(e)}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def generate_embeddings(self, text: str) -> Dict[str, Any]:
        """Generate embeddings using Bedrock Titan"""
        try:
            body = {"inputText": text}

            response = self.bedrock.invoke_model(
                modelId=self.titan_embedding_model,
                body=json.dumps(body)
            )

            response_body = json.loads(response['body'].read())
            embeddings = response_body['embedding']

            return {
                'success': True,
                'embeddings': embeddings,
                'dimensions': len(embeddings),
                'model_used': self.titan_embedding_model,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error generating embeddings: {str(e)}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def semantic_query_understanding(self, query: str, domain_context: Dict = None) -> Dict[str, Any]:
        """Use Claude to understand and expand natural language queries"""
        try:
            system_prompt = """You are a semantic query interpreter for a business intelligence system.
Convert natural language queries into structured semantic queries.

Return JSON with:
1. intent: Query intent (search, analyze, compare, etc.)
2. entities: Key entities mentioned
3. relationships: Relationships to explore
4. data_sources: Suggested data sources
5. filters: Temporal, categorical, or numerical filters
6. semantic_expansion: Related concepts and synonyms
7. query_complexity: Simple, moderate, or complex
"""

            prompt = f"""
Query: {query}

Domain Context: {json.dumps(domain_context) if domain_context else 'Business/E-commerce'}

Provide structured semantic query interpretation.
"""

            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 2000,
                "system": system_prompt,
                "messages": [{"role": "user", "content": prompt}]
            }

            response = self.bedrock.invoke_model(
                modelId=self.claude_model,
                body=json.dumps(body)
            )

            response_body = json.loads(response['body'].read())
            content = response_body['content'][0]['text']

            try:
                query_analysis = json.loads(content)
                return {
                    'success': True,
                    'query_analysis': query_analysis,
                    'original_query': query,
                    'timestamp': datetime.utcnow().isoformat()
                }
            except json.JSONDecodeError:
                return {
                    'success': True,
                    'query_analysis': {
                        'raw_analysis': content,
                        'intent': 'search',
                        'entities': [],
                        'query_complexity': 'moderate'
                    },
                    'original_query': query,
                    'timestamp': datetime.utcnow().isoformat()
                }

        except Exception as e:
            logger.error(f"Error in query understanding: {str(e)}")
            return {
                'success': False,
                'error': str(e),
                'original_query': query,
                'timestamp': datetime.utcnow().isoformat()
            }

def lambda_handler(event, context):
    """Main Lambda handler for Bedrock integration"""
    # Handle OPTIONS request for CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,PUT,DELETE,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': ''
        }
    
    processor = BedrockSemanticProcessor()

    try:
        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        action = body.get('action') or body.get('operation', 'extract_relationships')

        logger.info(f"Processing action: {action}")

        # Route to appropriate operation
        if action == 'text_to_sql':
            query = body.get('query', '')
            result = processor.text_to_sql(query)

        elif action == 'execute_sql':
            sql_query = body.get('sql_query', '')
            max_rows = body.get('max_rows', 100)
            result = processor.execute_sql(sql_query, max_rows)

        elif action == 'query_structured_data':
            query = body.get('query', '')
            execute = body.get('execute', True)
            result = processor.query_structured_data(query, execute)

        elif action == 'extract_relationships':
            text = body.get('text', '')
            context = body.get('context', {})
            result = processor.extract_complex_relationships(text, context)

        elif action == 'generate_embeddings':
            text = body.get('text', '')
            result = processor.generate_embeddings(text)

        elif action == 'understand_query':
            query = body.get('query', '')
            domain_context = body.get('domain_context', {})
            result = processor.semantic_query_understanding(query, domain_context)

        elif action == 'health_check':
            result = {
                'success': True,
                'service': 'Bedrock Integration',
                'status': 'healthy',
                'available_actions': [
                    'text_to_sql',
                    'execute_sql',
                    'query_structured_data',
                    'extract_relationships',
                    'generate_embeddings',
                    'understand_query'
                ],
                'model': 'global.anthropic.claude-sonnet-4-5-20250929-v1:0',
                'timestamp': datetime.utcnow().isoformat()
            }

        else:
            result = {
                'success': False,
                'error': f'Unknown action: {action}',
                'available_actions': [
                    'text_to_sql',
                    'execute_sql',
                    'query_structured_data',
                    'extract_relationships',
                    'generate_embeddings',
                    'understand_query',
                    'health_check'
                ]
            }

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps(result)
        }

    except Exception as e:
        logger.error(f"Error in Bedrock integration: {str(e)}")
        logger.error(traceback.format_exc())

        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            })
        }
