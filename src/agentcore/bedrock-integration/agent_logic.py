# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Bedrock Integration Agent Logic
Provides text-to-SQL, relationship extraction, and semantic processing using Bedrock
"""
import json
import boto3
import os
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
import psycopg2
from psycopg2.extras import RealDictCursor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class BedrockSemanticProcessor:
    """Agent for Bedrock-powered semantic processing and database operations"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION', 'us-west-2'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.secretsmanager = boto3.client('secretsmanager', region_name=region)
        self.s3 = boto3.client('s3', region_name=region)

        # Configuration
        self.vector_bucket = os.environ.get('VECTOR_BUCKET', '')
        self.opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT', '')
        self.redis_endpoint = os.environ.get('REDIS_ENDPOINT', '')
        self.rds_secret_arn = os.environ.get('RDS_SECRET_ARN', '')
        self.database_name = os.environ.get('DATABASE_NAME', 'northwind')

        # Model configurations
        self.claude_model = 'global.anthropic.claude-sonnet-4-5-20250929-v1:0'
        self.titan_embedding_model = 'amazon.titan-embed-text-v1'

        # Database connection info (lazy loaded)
        self._db_credentials = None
        self._db_connection = None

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

    def text_to_sql(self, natural_language_query: str) -> Dict[str, Any]:
        """Convert natural language to SQL using Bedrock"""
        try:
            system_prompt = """You are an expert SQL query generator for the Northwind database.

Database Schema:
- customers (customer_id VARCHAR(5), company_name VARCHAR(40), contact_name VARCHAR(30), city VARCHAR(15), country VARCHAR(15), phone VARCHAR(24))
- orders (order_id INT, customer_id VARCHAR(5), employee_id INT, order_date DATE, ship_city VARCHAR(15), ship_country VARCHAR(15))
- order_details (order_id INT, product_id INT, unit_price DECIMAL(10,2), quantity SMALLINT, discount FLOAT)
- products (product_id INT, product_name VARCHAR(40), supplier_id INT, category_id INT, unit_price DECIMAL(10,2), units_in_stock SMALLINT, discontinued TINYINT)
- categories (category_id INT, category_name VARCHAR(15), description TEXT)
- suppliers (supplier_id INT, company_name VARCHAR(40), contact_name VARCHAR(30), city VARCHAR(15), country VARCHAR(15))
- employees (employee_id INT, last_name VARCHAR(20), first_name VARCHAR(10), title VARCHAR(30), city VARCHAR(15), country VARCHAR(15))

Generate ONLY the SQL query, no explanation or markdown formatting."""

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

    def health_check(self) -> Dict[str, Any]:
        """Service health status"""
        db_status = 'disconnected'
        try:
            if self.rds_secret_arn:
                conn = self._get_db_connection()
                if conn and not conn.closed:
                    db_status = 'connected'
        except:
            db_status = 'error'

        return {
            'success': True,
            'service': 'Bedrock Integration Agent',
            'status': 'healthy',
            'runtime': 'Bedrock AgentCore',
            'database_configured': bool(self.rds_secret_arn),
            'database_status': db_status,
            'models': {
                'text_generation': self.claude_model,
                'embeddings': self.titan_embedding_model
            },
            'available_actions': [
                'text_to_sql',
                'execute_sql',
                'query_structured_data',
                'extract_relationships',
                'generate_embeddings',
                'understand_query'
            ],
            'timestamp': datetime.utcnow().isoformat()
        }
