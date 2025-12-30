# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import json
import os
import boto3
import logging
import re
from typing import Dict, List, Any
from botocore.exceptions import ClientError

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)


def validate_sql_identifier(identifier: str) -> str:
    """
    Validate SQL identifiers (table/column names) to prevent SQL injection.
    Only allows alphanumeric characters and underscores, starting with letter or underscore.
    """
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', identifier):
        raise ValueError(f"Invalid SQL identifier: {identifier}")
    return identifier

# Initialize AWS clients
rds_data_client = boto3.client('rds-data')
glue_client = boto3.client('glue')
s3_client = boto3.client('s3')

class DataIngestionService:
    def __init__(self):
        self.rds_cluster_arn = os.environ.get('RDS_CLUSTER_ARN')
        self.rds_secret_arn = os.environ.get('RDS_SECRET_ARN')
        self.neptune_endpoint = os.environ.get('NEPTUNE_ENDPOINT')
        self.glue_database = os.environ.get('GLUE_DATABASE')
        self.data_bucket = os.environ.get('DATA_BUCKET')
        self.database_name = os.environ.get('DATABASE_NAME', 'northwind')

    def execute_sql(self, sql: str, parameters: list = None) -> Dict[str, Any]:
        """Execute SQL using RDS Data API"""
        try:
            params = {
                'resourceArn': self.rds_cluster_arn,
                'secretArn': self.rds_secret_arn,
                'database': self.database_name,
                'sql': sql
            }

            if parameters:
                params['parameters'] = parameters

            response = rds_data_client.execute_statement(**params)
            return response

        except Exception as e:
            logger.error(f"Failed to execute SQL: {e}")
            raise Exception(f"SQL execution failed: {e}")

    def batch_execute_sql(self, sql: str, parameter_sets: List[List[Dict]] = None) -> Dict[str, Any]:
        """Execute SQL batch using RDS Data API"""
        try:
            params = {
                'resourceArn': self.rds_cluster_arn,
                'secretArn': self.rds_secret_arn,
                'database': self.database_name,
                'sql': sql
            }

            if parameter_sets:
                params['parameterSets'] = parameter_sets

            response = rds_data_client.batch_execute_statement(**params)
            return response

        except Exception as e:
            logger.error(f"Failed to execute batch SQL: {e}")
            raise Exception(f"Batch SQL execution failed: {e}")

    def create_database_schema(self, schema_sql: str) -> bool:
        """Create database schema from SQL"""
        try:
            # Split SQL into individual statements
            statements = [stmt.strip() for stmt in schema_sql.split(';') if stmt.strip()]

            for statement in statements:
                if statement.upper().startswith(('CREATE', 'ALTER', 'DROP')):
                    logger.info(f"Executing: {statement[:100]}...")
                    self.execute_sql(statement)

            logger.info("Schema creation completed successfully")
            return True

        except Exception as e:
            logger.error(f"Failed to create schema: {e}")
            return False

    def run_glue_crawler(self) -> Dict[str, Any]:
        """Run Glue crawler to discover schema"""
        try:
            # Get crawler name from environment or construct it
            crawler_name = os.environ.get('GLUE_CRAWLER_NAME', f"{self.database_name}-schema-crawler")

            # Start the crawler
            response = glue_client.start_crawler(Name=crawler_name)
            logger.info(f"Started Glue crawler: {crawler_name}")

            return {
                'success': True,
                'crawler_name': crawler_name,
                'message': 'Crawler started successfully'
            }

        except Exception as e:
            logger.error(f"Failed to run Glue crawler: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def extract_sample_data(self, table_name: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Extract sample data from a specific table"""
        try:
            # Validate table name to prevent SQL injection
            validated_table = validate_sql_identifier(table_name)
            # Ensure limit is an integer to prevent SQL injection
            validated_limit = int(limit)

            query = f"SELECT * FROM {validated_table} LIMIT {validated_limit}"  # nosec B608 - validated with validate_sql_identifier() and int()
            response = self.execute_sql(query)

            # Parse response
            rows = []
            if 'records' in response:
                column_names = response.get('columnMetadata', [])
                for record in response['records']:
                    row = {}
                    for i, field in enumerate(record):
                        col_name = column_names[i]['name'] if i < len(column_names) else f'col_{i}'
                        # Extract value from field (handles different types)
                        if 'stringValue' in field:
                            row[col_name] = field['stringValue']
                        elif 'longValue' in field:
                            row[col_name] = field['longValue']
                        elif 'doubleValue' in field:
                            row[col_name] = field['doubleValue']
                        elif 'booleanValue' in field:
                            row[col_name] = field['booleanValue']
                        elif 'isNull' in field and field['isNull']:
                            row[col_name] = None
                    rows.append(row)

            logger.info(f"Extracted {len(rows)} sample rows from {table_name}")
            return rows

        except Exception as e:
            logger.error(f"Failed to extract sample data from {table_name}: {e}")
            return []

    def generate_entity_relationships(self) -> List[Dict[str, Any]]:
        """Generate entity relationships for Neptune from PostgreSQL schema"""
        try:
            # Get foreign key relationships from PostgreSQL information_schema
            fk_query = """
            SELECT
                tc.constraint_name,
                tc.table_name,
                kcu.column_name,
                ccu.table_name AS referenced_table,
                ccu.column_name AS referenced_column
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage AS ccu
                ON ccu.constraint_name = tc.constraint_name
                AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
                AND tc.table_schema = 'public'
            """

            response = self.execute_sql(fk_query)

            # Parse response
            foreign_keys = []
            if 'records' in response:
                for record in response['records']:
                    foreign_keys.append({
                        'constraint_name': record[0].get('stringValue', ''),
                        'table_name': record[1].get('stringValue', ''),
                        'column_name': record[2].get('stringValue', ''),
                        'referenced_table': record[3].get('stringValue', ''),
                        'referenced_column': record[4].get('stringValue', '')
                    })

            # Convert to graph format
            relationships = []
            for fk in foreign_keys:
                relationships.append({
                    'from_vertex': fk['table_name'],
                    'to_vertex': fk['referenced_table'],
                    'edge_type': 'REFERENCES',
                    'properties': {
                        'via_column': fk['column_name'],
                        'to_column': fk['referenced_column'],
                        'constraint': fk['constraint_name']
                    }
                })

            return relationships

        except Exception as e:
            logger.error(f"Failed to generate entity relationships: {e}")
            return []

def handler(event, context):
    """Lambda handler for data ingestion"""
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

    logger.info(f"Received ingestion request: {json.dumps(event)}")

    try:
        ingestion_service = DataIngestionService()

        # Parse request body
        body = {}
        if event.get('body'):
            try:
                body = json.loads(event['body'])
            except json.JSONDecodeError:
                pass

        operation = body.get('operation', 'status')

        if operation == 'create_schema':
            return handle_schema_creation(ingestion_service, body)
        elif operation == 'run_crawler':
            return handle_crawler_execution(ingestion_service)
        elif operation == 'extract_sample':
            return handle_sample_extraction(ingestion_service, body)
        elif operation == 'generate_ontology':
            return handle_ontology_generation(ingestion_service)
        else:
            return handle_status_request(ingestion_service)

    except Exception as e:
        logger.error(f"Error in ingestion handler: {e}")
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'error': 'Internal server error',
                'message': str(e)
            })
        }

def handle_schema_creation(ingestion_service, body):
    """Handle schema creation from uploaded SQL"""
    try:
        # Get schema SQL from request or S3
        schema_sql = body.get('schema_sql')
        s3_key = body.get('s3_key')

        if s3_key:
            # Download from S3
            response = s3_client.get_object(
                Bucket=ingestion_service.data_bucket,
                Key=s3_key
            )
            schema_sql = response['Body'].read().decode('utf-8')

        if not schema_sql:
            return {
                'statusCode': 400,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({'error': 'No schema SQL provided'})
            }

        # Create schema (assumes PostgreSQL DDL)
        success = ingestion_service.create_database_schema(schema_sql)

        return {
            'statusCode': 200 if success else 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': success,
                'operation': 'create_schema',
                'message': 'Schema created successfully' if success else 'Schema creation failed'
            })
        }

    except Exception as e:
        logger.error(f"Schema creation error: {e}")
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': str(e)})
        }

def handle_crawler_execution(ingestion_service):
    """Handle Glue crawler execution"""
    result = ingestion_service.run_glue_crawler()

    return {
        'statusCode': 200 if result['success'] else 500,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps(result)
    }

def handle_sample_extraction(ingestion_service, body):
    """Handle sample data extraction"""
    table_name = body.get('table_name', 'customers')
    limit = body.get('limit', 10)

    sample_data = ingestion_service.extract_sample_data(table_name, limit)

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'table_name': table_name,
            'sample_count': len(sample_data),
            'sample_data': sample_data[:5],  # Return only first 5 for response size
            'operation': 'extract_sample'
        })
    }

def handle_ontology_generation(ingestion_service):
    """Handle ontology generation for Neptune"""
    relationships = ingestion_service.generate_entity_relationships()

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'relationships': relationships,
            'relationship_count': len(relationships),
            'operation': 'generate_ontology'
        })
    }

def handle_status_request(ingestion_service):
    """Handle status request"""
    try:
        # Test RDS Data API connection
        test_query = "SELECT 1 as test"
        response = ingestion_service.execute_sql(test_query)
        db_status = "connected" if response else "disconnected"

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'status': 'operational',
                'database_status': db_status,
                'database_type': 'PostgreSQL (Aurora Serverless v2)',
                'services': {
                    'rds_cluster': ingestion_service.rds_cluster_arn.split(':')[-1] if ingestion_service.rds_cluster_arn else None,
                    'neptune': ingestion_service.neptune_endpoint,
                    'glue_database': ingestion_service.glue_database
                },
                'operation': 'status'
            })
        }

    except Exception as e:
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'status': 'error', 'error': str(e)})
        }
