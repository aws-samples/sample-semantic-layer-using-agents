#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Dynamic Neptune Populator

Populates Neptune knowledge graph with automatically discovered entities and relationships.
No hard-coded entity types - discovers everything from:
1. Schema Discovery Agent (structured entities)
2. Entity Discovery Agent (document entities)
"""
import boto3
import json
import logging
import sys
import os
import re
from typing import List, Dict, Any, Tuple, Optional
from gremlin_python.driver.driver_remote_connection import DriverRemoteConnection
from gremlin_python.process.anonymous_traversal import traversal
from gremlin_python.process.graph_traversal import __
from gremlin_python.process.traversal import T

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def validate_sql_identifier(identifier: str) -> str:
    """
    Validate SQL identifiers (table/column names) to prevent SQL injection.
    Only allows alphanumeric characters and underscores, starting with letter or underscore.
    """
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', identifier):
        raise ValueError(f"Invalid SQL identifier: {identifier}")
    return identifier


class DynamicNeptunePopulator:
    """Populate Neptune knowledge graph with dynamically discovered entities"""

    def __init__(self):
        # Get region from environment or default
        self.region = os.environ.get('AWS_REGION', os.environ.get('AWS_DEFAULT_REGION', 'us-west-2'))

        self.cfn = boto3.client('cloudformation', region_name=self.region)
        self.rds_data = boto3.client('rds-data', region_name=self.region)
        self.s3 = boto3.client('s3', region_name=self.region)
        self.bedrock = boto3.client('bedrock-runtime', region_name=self.region)
        self.lambda_client = boto3.client('lambda', region_name=self.region)

        # Get configuration
        self.outputs = self._get_stack_outputs()

        # Lambda function ARNs for discovery
        self.schema_discovery_function = os.environ.get('SCHEMA_DISCOVERY_FUNCTION', '')
        self.entity_discovery_function = os.environ.get('ENTITY_DISCOVERY_FUNCTION', '')

        # Initialize Neptune connection and traversal
        self.connection, self.g = self._init_neptune_client()

        # Bedrock models
        self.claude_model = 'global.anthropic.claude-sonnet-4-5-20250929-v1:0'

        # Track created vertices for relationship linking
        self.vertex_map = {}

        # Discovery results (cached)
        self.schema_info = None
        self.entity_info = None

    def _get_stack_outputs(self) -> Dict[str, str]:
        """Get outputs from environment variables or CloudFormation stacks"""
        outputs = {}

        # First, try to read from environment variables (Lambda deployment)
        if os.environ.get('NEPTUNE_ENDPOINT'):
            logger.info("Reading configuration from environment variables")
            outputs = {
                'NeptuneEndpoint': os.environ.get('NEPTUNE_ENDPOINT', ''),
                'RdsClusterArn': os.environ.get('RDS_CLUSTER_ARN', ''),
                'RdsSecretArn': os.environ.get('RDS_SECRET_ARN', ''),
                'DataBucketName': os.environ.get('DATA_BUCKET', ''),
                'DatabaseName': os.environ.get('DATABASE_NAME', 'northwind'),
                'GlueCatalogDatabase': os.environ.get('GLUE_CATALOG_DATABASE', ''),
            }
            logger.info(f"Loaded {len(outputs)} configuration values from environment")
            return outputs

        # Fall back to CloudFormation if environment variables not available
        try:
            logger.info("Reading configuration from CloudFormation stacks")
            # Phase 2 outputs
            response = self.cfn.describe_stacks(StackName='SemanticLayerStack')
            for output in response['Stacks'][0]['Outputs']:
                outputs[output['OutputKey']] = output['OutputValue']

            # Phase 3 outputs
            response = self.cfn.describe_stacks(StackName='SemanticLayerStack')
            for output in response['Stacks'][0]['Outputs']:
                outputs[output['OutputKey']] = output['OutputValue']

            logger.info(f"Retrieved {len(outputs)} stack outputs from CloudFormation")
            return outputs

        except Exception as e:
            logger.error(f"Failed to get configuration: {e}")
            raise

    def _init_neptune_client(self):
        """Initialize Neptune Gremlin connection using traversal API"""
        try:
            endpoint = self.outputs.get('NeptuneEndpoint', '')
            if not endpoint:
                raise ValueError("Neptune endpoint not found in stack outputs")

            # Format endpoint for Gremlin
            if ':' in endpoint:
                host = endpoint.split(':')[0]
            else:
                host = endpoint

            neptune_url = f"wss://{host}:8182/gremlin"

            # Use DriverRemoteConnection for bytecode API
            connection = DriverRemoteConnection(neptune_url, 'g')
            g = traversal().withRemote(connection)

            logger.info(f"Connected to Neptune at {neptune_url} using traversal API")
            return connection, g

        except Exception as e:
            logger.error(f"Failed to initialize Neptune connection: {e}")
            raise

    def discover_schema(self) -> Dict[str, Any]:
        """Discover database schema using Schema Discovery Agent"""
        if self.schema_info is not None:
            return self.schema_info

        try:
            logger.info("Discovering database schema...")

            payload = {
                'database_name': self.outputs.get('GlueCatalogDatabase', ''),
                'action': 'full_analysis'
            }

            response = self.lambda_client.invoke(
                FunctionName=self.schema_discovery_function,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            result = json.loads(response['Payload'].read())

            if result.get('statusCode') != 200:
                raise Exception(f"Schema discovery failed: {result}")

            body = json.loads(result['body'])
            self.schema_info = body.get('result', {})

            logger.info(f"Discovered {len(self.schema_info.get('tables', []))} tables")
            return self.schema_info

        except Exception as e:
            logger.error(f"Error discovering schema: {e}")
            raise

    def discover_entities(self) -> Dict[str, Any]:
        """Discover entities from unstructured documents using Entity Discovery Agent"""
        if self.entity_info is not None:
            return self.entity_info

        try:
            logger.info("Discovering entities from unstructured documents...")

            payload = {
                'database_name': self.outputs.get('GlueCatalogDatabase', ''),
                'data_bucket': self.outputs.get('DataBucketName', ''),
                'unstructured_prefix': 'unstructured/'
            }

            response = self.lambda_client.invoke(
                FunctionName=self.entity_discovery_function,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            result = json.loads(response['Payload'].read())

            if result.get('statusCode') != 200:
                logger.warning(f"Entity discovery failed: {result}")
                # Return empty result if discovery fails
                self.entity_info = {'entity_extractors': []}
                return self.entity_info

            body = json.loads(result['body'])
            self.entity_info = body.get('result', {})

            entity_count = len(self.entity_info.get('entity_extractors', []))
            logger.info(f"Discovered {entity_count} entity types from documents")
            return self.entity_info

        except Exception as e:
            logger.error(f"Error discovering entities: {e}")
            # Return empty result rather than failing
            self.entity_info = {'entity_extractors': []}
            return self.entity_info

    def execute_sql(self, sql: str, database_name: str = None) -> List[List[Any]]:
        """Execute SQL query and return results"""
        try:
            cluster_arn = self.outputs['RdsClusterArn']
            secret_arn = self.outputs['RdsSecretArn']
            db_name = database_name or self.outputs.get('DatabaseName', 'postgres')

            response = self.rds_data.execute_statement(
                resourceArn=cluster_arn,
                secretArn=secret_arn,
                database=db_name,
                sql=sql
            )

            # Convert response to simple list format
            results = []
            for record in response.get('records', []):
                row = []
                for field in record:
                    if 'longValue' in field:
                        row.append(field['longValue'])
                    elif 'stringValue' in field:
                        row.append(field['stringValue'])
                    elif 'doubleValue' in field:
                        row.append(field['doubleValue'])
                    elif 'booleanValue' in field:
                        row.append(field['booleanValue'])
                    elif 'isNull' in field:
                        row.append(None)
                    else:
                        row.append(str(field))
                results.append(row)

            return results

        except Exception as e:
            logger.error(f"Error executing SQL: {e}")
            raise

    def clear_graph(self):
        """Clear all existing data from Neptune graph"""
        try:
            logger.info("Clearing existing graph data...")
            self.g.V().drop().iterate()
            logger.info("Graph cleared")
        except Exception as e:
            logger.warning(f"Error clearing graph (may be empty): {e}")

    def create_vertices_for_table(self, table_info: Dict[str, Any]) -> int:
        """Create vertices for a database table dynamically"""
        try:
            table_name = table_info.get('table_name', '')
            columns = table_info.get('columns', [])
            primary_key = table_info.get('primary_key')

            logger.info(f"Creating vertices for table: {table_name}")

            # Build SQL to fetch all rows
            # Validate all identifiers to prevent SQL injection
            validated_table = validate_sql_identifier(table_name)
            column_names = [col['column_name'] for col in columns]
            validated_columns = [validate_sql_identifier(col) for col in column_names]

            sql = f"SELECT {', '.join(validated_columns)} FROM {validated_table}"  # nosec B608 - all identifiers validated with validate_sql_identifier()

            # Limit large tables
            sql += " LIMIT 1000"

            rows = self.execute_sql(sql)

            # Determine entity type (singular, capitalized)
            entity_type = self._singularize_and_capitalize(table_name)

            created_count = 0

            for row in rows:
                # Build vertex properties from row data
                vertex_props = {}
                vertex_id_value = None

                for i, col_name in enumerate(column_names):
                    value = row[i]
                    vertex_props[col_name] = value if value is not None else ''

                    # Use primary key as vertex ID
                    if col_name == primary_key:
                        vertex_id_value = value

                # Generate vertex ID
                if vertex_id_value:
                    vertex_id = f"{table_name}_{vertex_id_value}"
                else:
                    # Use first column if no PK
                    vertex_id = f"{table_name}_{row[0]}"

                # Create vertex
                traversal = self.g.addV(entity_type).property(T.id, vertex_id)

                # Add all properties
                for prop_name, prop_value in vertex_props.items():
                    if prop_value is not None:
                        traversal = traversal.property(prop_name, str(prop_value))

                # Add entity_type metadata
                traversal = traversal.property('entity_type', entity_type)
                traversal.iterate()

                # Store in vertex map (use name-like column if available)
                name_column = self._find_name_column(columns)
                if name_column and name_column in vertex_props:
                    self.vertex_map[vertex_id] = vertex_props[name_column]
                else:
                    self.vertex_map[vertex_id] = vertex_id

                created_count += 1

            logger.info(f"Created {created_count} {entity_type} vertices")
            return created_count

        except Exception as e:
            logger.error(f"Error creating vertices for table {table_name}: {e}")
            return 0

    def create_edges_for_relationships(self, schema_info: Dict[str, Any]) -> int:
        """Create edges based on discovered relationships"""
        try:
            logger.info("Creating edges for discovered relationships...")

            relationships = schema_info.get('relationships', [])
            edge_count = 0

            for rel in relationships:
                from_table = rel.get('from_table', '')
                to_table = rel.get('to_table', '')
                from_column = rel.get('from_column', '')
                to_column = rel.get('to_column', '')
                relationship_type = rel.get('relationship_type', 'related_to')

                logger.info(f"Creating {relationship_type} edges: {from_table}.{from_column} -> {to_table}.{to_column}")

                # Get all rows from from_table that have non-null foreign keys
                # Validate all identifiers to prevent SQL injection
                validated_from_table = validate_sql_identifier(from_table)
                validated_from_column = validate_sql_identifier(from_column)
                validated_to_column = validate_sql_identifier(to_column)

                sql = f"SELECT {validated_from_column}, {validated_to_column} FROM {validated_from_table} WHERE {validated_from_column} IS NOT NULL LIMIT 1000"  # nosec B608 - all identifiers validated with validate_sql_identifier()

                try:
                    rows = self.execute_sql(sql)

                    for row in rows:
                        from_id_value, to_id_value = row

                        if from_id_value and to_id_value:
                            from_vertex_id = f"{from_table}_{from_id_value}"
                            to_vertex_id = f"{to_table}_{to_id_value}"

                            # Create edge
                            try:
                                self.g.V(from_vertex_id).addE(relationship_type).to(__.V(to_vertex_id)).property('relationship_type', 'structured').iterate()
                                edge_count += 1
                            except Exception as e:
                                logger.warning(f"Failed to create edge {from_vertex_id} -> {to_vertex_id}: {e}")

                except Exception as e:
                    logger.warning(f"Error processing relationship {from_table}.{from_column} -> {to_table}.{to_column}: {e}")
                    continue

            logger.info(f"Created {edge_count} edges from discovered relationships")
            return edge_count

        except Exception as e:
            logger.error(f"Error creating edges: {e}")
            return 0

    def create_document_vertices(self, entity_info: Dict[str, Any]) -> Tuple[int, int]:
        """Create Document vertices and extract relationships"""
        logger.info("Creating Document vertices and extracting relationships...")

        bucket_name = self.outputs['DataBucketName']
        prefix = 'unstructured/'

        doc_count = 0
        rel_count = 0

        # Get entity extractors from discovery
        entity_extractors = entity_info.get('entity_extractors', [])

        paginator = self.s3.get_paginator('list_objects_v2')
        pages = paginator.paginate(Bucket=bucket_name, Prefix=prefix)

        for page in pages:
            for obj in page.get('Contents', []):
                key = obj['Key']

                # Skip directories and README
                if key.endswith('/') or 'README' in key:
                    continue

                try:
                    # Get document content
                    response = self.s3.get_object(Bucket=bucket_name, Key=key)
                    content = response['Body'].read().decode('utf-8')

                    # Extract category and title
                    parts = key.split('/')
                    category = parts[1] if len(parts) > 2 else 'general'
                    title = content.split('\n')[0].replace('#', '').strip() if content else key.split('/')[-1]

                    # Create Document vertex
                    doc_id = key.replace('/', '_').replace('.', '_')
                    doc_vertex_id = f'doc_{doc_id}'

                    self.g.addV('Document').property(T.id, doc_vertex_id).property('name', title).property('category', category).property('source_path', key).property('entity_type', 'Document').iterate()

                    doc_count += 1

                    # Extract entities using discovered entity types
                    if entity_extractors:
                        logger.info(f"  Extracting entities from: {title}")
                        extraction = self.extract_document_entities_dynamic(content, title, entity_extractors)

                        # Create relationships from document to entities
                        for entity in extraction.get('entities', []):
                            entity_type = entity.get('type', '')
                            entity_name = entity.get('name', '')
                            entity_id = entity.get('id', '')

                            # Find matching vertex in graph
                            target_id = self._find_entity_vertex_dynamic(entity_type, entity_name, entity_id)

                            if target_id:
                                # Create Document->entity edge
                                self.g.V(doc_vertex_id).addE('mentions').to(__.V(target_id)).property('entity_type', entity_type).property('relationship_type', 'unstructured').iterate()
                                rel_count += 1

                except Exception as e:
                    logger.error(f"Error processing document {key}: {e}")

        logger.info(f"Created {doc_count} Document vertices and {rel_count} relationships")
        return doc_count, rel_count

    def extract_document_entities_dynamic(self, content: str, title: str, entity_extractors: List[Dict]) -> Dict[str, Any]:
        """Extract entities from document using dynamically discovered entity types"""
        try:
            # Build entity type list from extractors
            entity_types = [e.get('entity_type', '') for e in entity_extractors if e.get('source') == 'structured_schema']

            system_prompt = f"""You are an expert at extracting structured information from business documents.
Extract all mentions of these entity types:
{chr(10).join(f'- {et}' for et in entity_types)}

Return JSON with:
{{
  "entities": [{{"type": "<entity_type>", "name": "...", "id": "..."}}],
  "relationships": [{{"from": "entity_name", "to": "entity_name", "type": "mentioned_with|related_to", "confidence": 0.0-1.0}}]
}}"""

            prompt = f"""
Document Title: {title}

Content:
{content[:4000]}

Extract all entities and relationships.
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
            analysis_text = response_body['content'][0]['text']

            # Parse JSON response
            if '```json' in analysis_text:
                analysis_text = analysis_text.split('```json')[1].split('```')[0]
            elif '```' in analysis_text:
                analysis_text = analysis_text.split('```')[1].split('```')[0]

            return json.loads(analysis_text.strip())

        except Exception as e:
            logger.error(f"Error extracting entities from document: {e}")
            return {"entities": [], "relationships": []}

    def _find_entity_vertex_dynamic(self, entity_type: str, name: str, entity_id: str) -> Optional[str]:
        """Find matching vertex ID for an entity dynamically"""
        # Try to find by ID first
        if entity_id:
            # Try different ID formats
            possible_keys = [
                f"{entity_type.lower()}_{entity_id}",
                f"{self._pluralize(entity_type.lower())}_{entity_id}"
            ]

            for key in possible_keys:
                if key in self.vertex_map:
                    return key

        # Try to find by name
        return self._find_entity_by_name(name)

    def _find_entity_by_name(self, name: str) -> Optional[str]:
        """Find vertex ID by entity name (fuzzy match)"""
        if not name:
            return None

        name_lower = name.lower()
        for vertex_id, vertex_name in self.vertex_map.items():
            if name_lower in vertex_name.lower() or vertex_name.lower() in name_lower:
                return vertex_id
        return None

    def _singularize_and_capitalize(self, table_name: str) -> str:
        """Convert table name to singular, capitalized entity type"""
        # Simple singularization (remove trailing 's')
        if table_name.endswith('ies'):
            singular = table_name[:-3] + 'y'
        elif table_name.endswith('s') and not table_name.endswith('ss'):
            singular = table_name[:-1]
        else:
            singular = table_name

        # Capitalize
        return singular.capitalize()

    def _pluralize(self, word: str) -> str:
        """Simple pluralization"""
        if word.endswith('y'):
            return word[:-1] + 'ies'
        elif word.endswith('s'):
            return word
        else:
            return word + 's'

    def _find_name_column(self, columns: List[Dict]) -> Optional[str]:
        """Find the most likely 'name' column"""
        col_names = [col['column_name'] for col in columns]

        # Priority order for name columns
        for pattern in ['name', 'title', 'company_name', 'full_name', 'first_name']:
            for col_name in col_names:
                if pattern in col_name.lower():
                    return col_name

        return None

    def get_graph_stats(self) -> Dict[str, int]:
        """Get statistics about the populated graph"""
        try:
            stats = {}

            # Total counts
            stats['total_vertices'] = self.g.V().count().next()
            stats['total_edges'] = self.g.E().count().next()

            # Count vertices by entity_type property
            vertex_types = self.g.V().values('entity_type').dedup().toList()
            for vtype in vertex_types:
                count = self.g.V().has('entity_type', vtype).count().next()
                stats[f'{vtype}_vertices'] = count

            return stats

        except Exception as e:
            logger.error(f"Error getting graph stats: {e}")
            return {}


def main():
    """Main execution function"""
    logger.info("Starting Dynamic Neptune Knowledge Graph Population")
    logger.info("=" * 60)

    try:
        # Initialize populator
        populator = DynamicNeptunePopulator()

        # Step 1: Discover schema
        logger.info("\n[1/5] Discovering database schema...")
        schema_info = populator.discover_schema()

        # Step 2: Discover entities from documents
        logger.info("\n[2/5] Discovering entities from unstructured documents...")
        entity_info = populator.discover_entities()

        # Step 3: Clear existing graph
        logger.info("\n[3/5] Clearing existing graph data...")
        populator.clear_graph()

        # Step 4: Create vertices for all discovered tables
        logger.info("\n[4/5] Creating vertices from structured data...")
        total_vertices = 0
        for table in schema_info.get('tables', []):
            count = populator.create_vertices_for_table(table)
            total_vertices += count

        # Create edges from discovered relationships
        logger.info("\nCreating edges from discovered relationships...")
        edge_count = populator.create_edges_for_relationships(schema_info)

        # Step 5: Create document vertices and relationships
        logger.info("\n[5/5] Creating document vertices and extracting relationships...")
        doc_count, doc_rel_count = populator.create_document_vertices(entity_info)

        # Get final statistics
        logger.info("\n" + "=" * 60)
        logger.info("Graph Population Summary:")
        stats = populator.get_graph_stats()
        for key, value in sorted(stats.items()):
            logger.info(f"  {key}: {value}")

        logger.info("\n" + "=" * 60)
        logger.info("✅ Neptune knowledge graph population complete!")
        logger.info("\nThe graph now contains entities and relationships automatically")
        logger.info("discovered from your data - no hard-coded schema required!")

    except Exception as e:
        logger.error(f"❌ Failed to populate Neptune: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
