# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import json
import os
import boto3
import logging
from typing import Dict, List, Any, Optional
from botocore.exceptions import ClientError

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
secrets_client = boto3.client('secretsmanager')
glue_client = boto3.client('glue')
rds_data_client = boto3.client('rds-data')

class DatabaseConnectionError(Exception):
    pass

class SemanticDiscoveryService:
    def __init__(self):
        self.rds_cluster_arn = os.environ.get('RDS_CLUSTER_ARN')
        self.rds_secret_arn = os.environ.get('RDS_SECRET_ARN')
        self.neptune_endpoint = os.environ.get('NEPTUNE_ENDPOINT')
        self.glue_database = os.environ.get('GLUE_DATABASE')
        self.database_name = os.environ.get('DATABASE_NAME', 'northwind')

    def execute_sql(self, sql: str) -> List[Dict[str, Any]]:
        """Execute SQL using RDS Data API and return results as list of dicts"""
        try:
            response = rds_data_client.execute_statement(
                resourceArn=self.rds_cluster_arn,
                secretArn=self.rds_secret_arn,
                database=self.database_name,
                sql=sql,
                includeResultMetadata=True
            )

            # Convert RDS Data API response to dict format
            results = []
            column_metadata = response.get('columnMetadata', [])

            for record in response.get('records', []):
                row = {}
                for i, field in enumerate(record):
                    column_name = column_metadata[i]['name'] if i < len(column_metadata) else f'col_{i}'
                    # Extract value from field (handle different data types)
                    if 'stringValue' in field:
                        row[column_name] = field['stringValue']
                    elif 'longValue' in field:
                        row[column_name] = field['longValue']
                    elif 'booleanValue' in field:
                        row[column_name] = field['booleanValue']
                    elif 'isNull' in field and field['isNull']:
                        row[column_name] = None
                    else:
                        row[column_name] = str(field)
                results.append(row)

            return results
        except Exception as e:
            logger.error(f"Failed to execute SQL: {e}")
            raise DatabaseConnectionError(f"Cannot execute query: {e}")

    def discover_schema_from_rds(self) -> List[Dict[str, Any]]:
        """Discover schema information from RDS using Data API"""
        try:
            # Simplified queries for Data API
            tables_query = """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            AND table_type = 'BASE TABLE'
            ORDER BY table_name
            """

            columns_query = """
            SELECT
                table_name,
                column_name,
                data_type,
                is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public'
            ORDER BY table_name, ordinal_position
            """

            fk_query = """
            SELECT
                tc.table_name,
                kcu.column_name,
                ccu.table_name as referenced_table,
                ccu.column_name as referenced_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
            JOIN information_schema.constraint_column_usage ccu
                ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY'
            AND tc.table_schema = 'public'
            """

            # Execute queries
            tables = self.execute_sql(tables_query)
            columns = self.execute_sql(columns_query)
            foreign_keys = self.execute_sql(fk_query)

            # Organize data
            table_info = {}
            for table in tables:
                table_name = table['table_name']
                table_info[table_name] = {
                    'name': table_name,
                    'comment': None,
                    'estimated_rows': 0,
                    'columns': [],
                    'foreign_keys': [],
                    'type': 'table'
                }

            # Add columns
            for column in columns:
                table_name = column['table_name']
                if table_name in table_info:
                    table_info[table_name]['columns'].append({
                        'name': column['column_name'],
                        'type': column['data_type'],
                        'nullable': column['is_nullable'] == 'YES',
                        'default': None,
                        'comment': None,
                        'is_key': False
                    })

            # Add foreign keys
            for fk in foreign_keys:
                table_name = fk['table_name']
                if table_name in table_info:
                    table_info[table_name]['foreign_keys'].append({
                        'column': fk['column_name'],
                        'references_table': fk['referenced_table'],
                        'references_column': fk['referenced_column']
                    })

            return list(table_info.values())

        except Exception as e:
            logger.error(f"Failed to discover schema from RDS: {e}")
            logger.exception(e)
            return []

    def get_glue_catalog_tables(self) -> List[Dict[str, Any]]:
        """Get table information from Glue Data Catalog"""
        try:
            response = glue_client.get_tables(DatabaseName=self.glue_database)

            catalog_tables = []
            for table in response.get('TableList', []):
                table_info = {
                    'name': table['Name'],
                    'database': table['DatabaseName'],
                    'owner': table.get('Owner', ''),
                    'creation_time': table.get('CreateTime', '').isoformat() if table.get('CreateTime') else '',
                    'update_time': table.get('UpdateTime', '').isoformat() if table.get('UpdateTime') else '',
                    'columns': [],
                    'type': 'catalog_table'
                }

                # Add column information
                for column in table.get('StorageDescriptor', {}).get('Columns', []):
                    table_info['columns'].append({
                        'name': column['Name'],
                        'type': column['Type'],
                        'comment': column.get('Comment', '')
                    })

                catalog_tables.append(table_info)

            return catalog_tables

        except Exception as e:
            logger.error(f"Failed to get tables from Glue catalog: {e}")
            return []

    def semantic_search(self, query: str, table_data: List[Dict]) -> List[Dict[str, Any]]:
        """Perform semantic search across discovered data sources"""
        query_lower = query.lower()

        # Keywords for different business domains
        business_keywords = {
            'customer': ['customer', 'client', 'buyer', 'account', 'contact'],
            'product': ['product', 'item', 'goods', 'merchandise', 'catalog'],
            'order': ['order', 'purchase', 'sale', 'transaction', 'invoice'],
            'employee': ['employee', 'staff', 'worker', 'personnel', 'user'],
            'inventory': ['inventory', 'stock', 'warehouse', 'supply'],
            'shipping': ['shipping', 'delivery', 'transport', 'logistics'],
            'finance': ['price', 'cost', 'payment', 'revenue', 'discount'],
            'geography': ['city', 'country', 'region', 'territory', 'address']
        }

        relevant_tables = []

        for table in table_data:
            relevance_score = 0
            matched_keywords = []

            # Check table name
            for domain, keywords in business_keywords.items():
                for keyword in keywords:
                    if keyword in table['name'].lower():
                        relevance_score += 10
                        matched_keywords.append(f"table:{keyword}")

            # Check column names
            for column in table.get('columns', []):
                for domain, keywords in business_keywords.items():
                    for keyword in keywords:
                        if keyword in column['name'].lower():
                            relevance_score += 5
                            matched_keywords.append(f"column:{keyword}")

            # Check if query terms match
            for domain, keywords in business_keywords.items():
                for keyword in keywords:
                    if keyword in query_lower:
                        for match_keyword in matched_keywords:
                            if keyword in match_keyword:
                                relevance_score += 15

            if relevance_score > 0:
                relevant_tables.append({
                    'table': table,
                    'relevance_score': relevance_score,
                    'matched_keywords': list(set(matched_keywords))
                })

        # Sort by relevance score
        relevant_tables.sort(key=lambda x: x['relevance_score'], reverse=True)

        return relevant_tables[:10]  # Return top 10 most relevant

def lambda_handler(event, context):
    """Lambda handler for enhanced discovery service"""
    # Handle OPTIONS request for CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': ''
        }
    
    logger.info(f"Received event: {json.dumps(event)}")

    try:
        discovery_service = SemanticDiscoveryService()

        # Parse request
        http_method = event.get('httpMethod', 'GET')
        path = event.get('path', '')

        # Parse body for POST requests
        query_params = event.get('queryStringParameters') or {}
        body = {}
        if event.get('body'):
            try:
                body = json.loads(event['body'])
            except json.JSONDecodeError:
                pass

        # Determine the operation
        if '/ontology' in path:
            return handle_ontology_request(discovery_service, query_params, body)
        else:
            return handle_discovery_request(discovery_service, query_params, body, context)

    except Exception as e:
        logger.error(f"Error processing request: {e}")
        logger.exception(e)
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

def handle_discovery_request(discovery_service, query_params, body, context=None):
    """Handle data discovery requests"""
    query = body.get('query') or query_params.get('query', 'default')

    # Discover data from multiple sources
    rds_tables = discovery_service.discover_schema_from_rds()
    catalog_tables = discovery_service.get_glue_catalog_tables()

    all_tables = rds_tables + catalog_tables

    # Perform semantic search
    relevant_tables = discovery_service.semantic_search(query, all_tables)

    # Format response for MCP
    data_sources = []
    for item in relevant_tables:
        table = item['table']
        data_sources.append({
            'id': f"{table['type']}_{table['name']}",
            'name': table['name'],
            'type': 'structured',
            'source_type': table['type'],
            'metadata': {
                'columns': [col['name'] for col in table.get('columns', [])],
                'column_details': table.get('columns', []),
                'foreign_keys': table.get('foreign_keys', []),
                'estimated_rows': table.get('estimated_rows'),
                'relevance_score': item['relevance_score'],
                'matched_keywords': item['matched_keywords']
            }
        })

    response = {
        'dataSources': data_sources,
        'totalSources': len(all_tables),
        'relevantSources': len(relevant_tables),
        'query': query,
        'timestamp': context.aws_request_id if context else 'unknown'
    }

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps(response)
    }

def handle_ontology_request(discovery_service, query_params, body):
    """Handle ontology query requests"""
    entity_type = body.get('entity_type') or query_params.get('entity_type')

    # For Phase 2, return schema-based ontology
    rds_tables = discovery_service.discover_schema_from_rds()

    ontology = {
        'entities': [],
        'relationships': []
    }

    # Convert schema to ontology format
    for table in rds_tables:
        entity = {
            'type': table['name'],
            'properties': [col['name'] for col in table.get('columns', [])],
            'key_properties': [col['name'] for col in table.get('columns', []) if col.get('is_key')]
        }
        ontology['entities'].append(entity)

        # Add relationships from foreign keys
        for fk in table.get('foreign_keys', []):
            relationship = {
                'from_entity': table['name'],
                'to_entity': fk['references_table'],
                'relationship_type': 'references',
                'via_property': fk['column']
            }
            ontology['relationships'].append(relationship)

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps(ontology)
    }
