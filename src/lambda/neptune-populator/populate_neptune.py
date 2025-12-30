#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Script to populate Neptune knowledge graph with Northwind relationships
Extracts both structured (database FK) and unstructured (document) relationships
"""
import boto3
import json
import logging
import sys
import os
from typing import List, Dict, Any, Tuple
from gremlin_python.driver.driver_remote_connection import DriverRemoteConnection
from gremlin_python.process.anonymous_traversal import traversal
from gremlin_python.process.graph_traversal import __
from gremlin_python.process.traversal import T

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class NeptunePopulator:
    """Populate Neptune knowledge graph with semantic relationships"""

    def __init__(self):
        # Get region from environment or default
        self.region = os.environ.get('AWS_REGION', os.environ.get('AWS_DEFAULT_REGION', 'us-west-2'))

        self.cfn = boto3.client('cloudformation', region_name=self.region)
        self.rds_data = boto3.client('rds-data', region_name=self.region)
        self.s3 = boto3.client('s3', region_name=self.region)
        self.bedrock = boto3.client('bedrock-runtime', region_name=self.region)

        # Get stack outputs
        self.outputs = self._get_stack_outputs()

        # Initialize Neptune connection and traversal
        self.connection, self.g = self._init_neptune_client()

        # Bedrock models
        self.claude_model = 'us.anthropic.claude-sonnet-4-5-20250929-v1:0'

        # Track created vertices for relationship linking
        self.vertex_map = {}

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

    def execute_sql(self, sql: str) -> List[List[Any]]:
        """Execute SQL query and return results"""
        try:
            cluster_arn = self.outputs['RdsClusterArn']
            secret_arn = self.outputs['RdsSecretArn']

            response = self.rds_data.execute_statement(
                resourceArn=cluster_arn,
                secretArn=secret_arn,
                database=self.outputs.get('DatabaseName', 'northwind'),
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

    def create_categories(self) -> int:
        """Create Category vertices"""
        logger.info("Creating Category vertices...")
        sql = "SELECT category_id, category_name, description FROM categories"
        categories = self.execute_sql(sql)

        for cat in categories:
            cat_id, name, description = cat
            vertex_id = f'category_{cat_id}'

            self.g.addV('Category').property(T.id, vertex_id).property('category_id', cat_id).property('name', name).property('description', description or '').property('entity_type', 'Category').iterate()

            self.vertex_map[vertex_id] = name

        logger.info(f"Created {len(categories)} Category vertices")
        return len(categories)

    def create_suppliers(self) -> int:
        """Create Supplier vertices"""
        logger.info("Creating Supplier vertices...")
        sql = "SELECT supplier_id, company_name, contact_name, city, country FROM suppliers"
        suppliers = self.execute_sql(sql)

        for sup in suppliers:
            sup_id, company, contact, city, country = sup
            vertex_id = f'supplier_{sup_id}'

            self.g.addV('Supplier').property(T.id, vertex_id).property('supplier_id', sup_id).property('name', company).property('contact_name', contact or '').property('city', city or '').property('country', country or '').property('entity_type', 'Supplier').iterate()

            self.vertex_map[vertex_id] = company

        logger.info(f"Created {len(suppliers)} Supplier vertices")
        return len(suppliers)

    def create_products(self) -> int:
        """Create Product vertices and relationships"""
        logger.info("Creating Product vertices...")
        sql = """
        SELECT product_id, product_name, supplier_id, category_id,
               unit_price, units_in_stock, discontinued
        FROM products
        """
        products = self.execute_sql(sql)

        for prod in products:
            prod_id, name, sup_id, cat_id, price, stock, discontinued = prod
            product_vertex_id = f'product_{prod_id}'

            # Create Product vertex using traversal API
            self.g.addV('Product').property(T.id, product_vertex_id).property('product_id', prod_id).property('name', name).property('unit_price', price or 0).property('units_in_stock', stock or 0).property('discontinued', discontinued).property('entity_type', 'Product').iterate()

            self.vertex_map[product_vertex_id] = name

            # Create Product -> Supplier edge using traversal API
            if sup_id:
                supplier_vertex_id = f'supplier_{sup_id}'
                try:
                    self.g.V(product_vertex_id).addE('supplied_by').to(__.V(supplier_vertex_id)).property('relationship_type', 'structured').iterate()
                    logger.info(f"Created supplied_by edge: {product_vertex_id} -> {supplier_vertex_id}")
                except Exception as e:
                    logger.warning(f"Failed to create supplier edge: {e}")

            # Create Product -> Category edge using traversal API
            if cat_id:
                category_vertex_id = f'category_{cat_id}'
                try:
                    self.g.V(product_vertex_id).addE('belongs_to').to(__.V(category_vertex_id)).property('relationship_type', 'structured').iterate()
                    logger.info(f"Created belongs_to edge: {product_vertex_id} -> {category_vertex_id}")
                except Exception as e:
                    logger.warning(f"Failed to create category edge: {e}")

        logger.info(f"Created {len(products)} Product vertices with relationships")
        return len(products)

    def create_customers(self) -> int:
        """Create Customer vertices"""
        logger.info("Creating Customer vertices...")
        sql = "SELECT customer_id, company_name, contact_name, city, country FROM customers"
        customers = self.execute_sql(sql)

        for cust in customers:
            cust_id, company, contact, city, country = cust
            vertex_id = f'customer_{cust_id}'

            self.g.addV('Customer').property(T.id, vertex_id).property('customer_id', cust_id).property('name', company).property('contact_name', contact or '').property('city', city or '').property('country', country or '').property('entity_type', 'Customer').iterate()

            self.vertex_map[vertex_id] = company

        logger.info(f"Created {len(customers)} Customer vertices")
        return len(customers)

    def create_employees(self) -> int:
        """Create Employee vertices"""
        logger.info("Creating Employee vertices...")
        sql = "SELECT employee_id, first_name, last_name, title, city, country FROM employees"
        employees = self.execute_sql(sql)

        for emp in employees:
            emp_id, first_name, last_name, title, city, country = emp
            full_name = f"{first_name} {last_name}"
            vertex_id = f'employee_{emp_id}'

            self.g.addV('Employee').property(T.id, vertex_id).property('employee_id', emp_id).property('name', full_name).property('title', title or '').property('city', city or '').property('country', country or '').property('entity_type', 'Employee').iterate()

            self.vertex_map[vertex_id] = full_name

        logger.info(f"Created {len(employees)} Employee vertices")
        return len(employees)

    def create_orders(self) -> int:
        """Create Order vertices and relationships"""
        logger.info("Creating Order vertices (limited to 100 for demo)...")
        sql = """
        SELECT order_id, customer_id, employee_id, order_date
        FROM orders
        ORDER BY order_id
        LIMIT 100
        """
        orders = self.execute_sql(sql)

        for order in orders:
            order_id, cust_id, emp_id, order_date = order
            order_vertex_id = f'order_{order_id}'

            # Create Order vertex using traversal API
            self.g.addV('Order').property(T.id, order_vertex_id).property('order_id', order_id).property('order_date', str(order_date) if order_date else '').property('entity_type', 'Order').iterate()

            # Create Customer -> Order edge using traversal API
            if cust_id:
                customer_vertex_id = f'customer_{cust_id}'
                self.g.V(customer_vertex_id).addE('placed').to(__.V(order_vertex_id)).property('relationship_type', 'structured').iterate()

            # Create Employee -> Order edge using traversal API
            if emp_id:
                employee_vertex_id = f'employee_{emp_id}'
                self.g.V(employee_vertex_id).addE('processed').to(__.V(order_vertex_id)).property('relationship_type', 'structured').iterate()

        logger.info(f"Created {len(orders)} Order vertices with relationships")
        return len(orders)

    def create_order_details(self) -> int:
        """Create Order -> Product relationships"""
        logger.info("Creating Order-Product relationships (limited to orders created)...")
        sql = """
        SELECT order_id, product_id, unit_price, quantity
        FROM order_details
        WHERE order_id IN (SELECT order_id FROM orders ORDER BY order_id LIMIT 100)
        """
        order_details = self.execute_sql(sql)

        for detail in order_details:
            order_id, product_id, price, quantity = detail
            order_vertex_id = f'order_{order_id}'
            product_vertex_id = f'product_{product_id}'

            # Create Order -> Product edge using traversal API
            self.g.V(order_vertex_id).addE('contains').to(__.V(product_vertex_id)).property('unit_price', price or 0).property('quantity', quantity or 0).property('relationship_type', 'structured').iterate()

        logger.info(f"Created {len(order_details)} Order-Product relationships")
        return len(order_details)

    def extract_document_entities(self, content: str, title: str) -> Dict[str, Any]:
        """Use Bedrock to extract entities and relationships from document"""
        try:
            system_prompt = """You are an expert at extracting structured information from business documents.
Extract all mentions of:
1. Products (names and IDs if mentioned)
2. Customers (names and IDs if mentioned)
3. Suppliers (names and companies)
4. Employees (names)
5. Relationships between these entities

Return JSON with:
{
  "entities": [{"type": "Product|Customer|Supplier|Employee", "name": "...", "id": "..."}],
  "relationships": [{"from": "entity_name", "to": "entity_name", "type": "mentioned_with|caused_by|resolved_by|etc", "confidence": 0.0-1.0}]
}"""

            prompt = f"""
Document Title: {title}

Content:
{content[:4000]}

Extract all entities and relationships relevant to the Northwind business domain.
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
            # Extract JSON from markdown code blocks if present
            if '```json' in analysis_text:
                analysis_text = analysis_text.split('```json')[1].split('```')[0]
            elif '```' in analysis_text:
                analysis_text = analysis_text.split('```')[1].split('```')[0]

            return json.loads(analysis_text.strip())

        except Exception as e:
            logger.error(f"Error extracting entities from document: {e}")
            return {"entities": [], "relationships": []}

    def create_documents(self) -> Tuple[int, int]:
        """Create Document vertices and extract relationships"""
        logger.info("Creating Document vertices and extracting relationships...")

        bucket_name = self.outputs['DataBucketName']
        prefix = 'unstructured/'

        doc_count = 0
        rel_count = 0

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

                    # Create Document vertex using traversal API
                    doc_id = key.replace('/', '_').replace('.', '_')
                    doc_vertex_id = f'doc_{doc_id}'

                    self.g.addV('Document').property(T.id, doc_vertex_id).property('name', title).property('category', category).property('source_path', key).property('entity_type', 'Document').iterate()

                    doc_count += 1

                    # Extract entities and relationships using Bedrock
                    logger.info(f"  Extracting entities from: {title}")
                    extraction = self.extract_document_entities(content, title)

                    # Create relationships from document to entities
                    for entity in extraction.get('entities', []):
                        entity_type = entity.get('type', '')
                        entity_name = entity.get('name', '')
                        entity_id = entity.get('id', '')

                        # Find matching vertex in graph
                        target_id = self._find_entity_vertex(entity_type, entity_name, entity_id)

                        if target_id:
                            # Create Document->entity edge using traversal API
                            self.g.V(doc_vertex_id).addE('mentions').to(__.V(target_id)).property('entity_type', entity_type).property('relationship_type', 'unstructured').iterate()
                            rel_count += 1

                    # Create inter-entity relationships from document
                    for rel in extraction.get('relationships', []):
                        from_vertex = self._find_entity_by_name(rel.get('from', ''))
                        to_vertex = self._find_entity_by_name(rel.get('to', ''))

                        if from_vertex and to_vertex:
                            rel_type = rel.get('type', 'related_to')
                            confidence = rel.get('confidence', 0.8)

                            # Create inter-entity edge using traversal API
                            self.g.V(from_vertex).addE(rel_type).to(__.V(to_vertex)).property('confidence', confidence).property('source', doc_vertex_id).property('relationship_type', 'inferred').iterate()
                            rel_count += 1

                except Exception as e:
                    logger.error(f"Error processing document {key}: {e}")

        logger.info(f"Created {doc_count} Document vertices and {rel_count} relationships")
        return doc_count, rel_count

    def _find_entity_vertex(self, entity_type: str, name: str, entity_id: str) -> str:
        """Find matching vertex ID for an entity"""
        # Try to find by ID first
        if entity_id:
            if entity_type == 'Product':
                key = f'product_{entity_id}'
            elif entity_type == 'Customer':
                key = f'customer_{entity_id}'
            elif entity_type == 'Supplier':
                key = f'supplier_{entity_id}'
            elif entity_type == 'Employee':
                key = f'employee_{entity_id}'
            else:
                return None

            if key in self.vertex_map:
                return key

        # Try to find by name
        return self._find_entity_by_name(name)

    def _find_entity_by_name(self, name: str) -> str:
        """Find vertex ID by entity name (fuzzy match)"""
        name_lower = name.lower()
        for vertex_id, vertex_name in self.vertex_map.items():
            if name_lower in vertex_name.lower() or vertex_name.lower() in name_lower:
                return vertex_id
        return None

    def _escape(self, text: str) -> str:
        """Escape special characters for Gremlin queries"""
        if not text:
            return ""
        return str(text).replace("'", "\\'").replace('"', '\\"').replace('\n', ' ')

    def get_graph_stats(self) -> Dict[str, int]:
        """Get statistics about the populated graph"""
        try:
            stats = {}

            # Count vertices by type
            for vertex_type in ['Product', 'Category', 'Supplier', 'Customer', 'Employee', 'Order', 'Document']:
                count = self.g.V().hasLabel(vertex_type).count().next()
                stats[f'{vertex_type}_vertices'] = count

            # Count edges by type
            for edge_type in ['supplied_by', 'belongs_to', 'placed', 'processed', 'contains', 'mentions']:
                count = self.g.E().hasLabel(edge_type).count().next()
                stats[f'{edge_type}_edges'] = count

            # Total counts
            stats['total_vertices'] = self.g.V().count().next()
            stats['total_edges'] = self.g.E().count().next()

            return stats

        except Exception as e:
            logger.error(f"Error getting graph stats: {e}")
            return {}


def main():
    """Main execution function"""
    logger.info("Starting Neptune knowledge graph population")
    logger.info("=" * 60)

    try:
        # Initialize populator
        populator = NeptunePopulator()

        # Clear existing data
        logger.info("\n[1/9] Clearing existing graph data...")
        populator.clear_graph()

        # Create structured entities
        logger.info("\n[2/9] Creating Category vertices...")
        cat_count = populator.create_categories()

        logger.info("\n[3/9] Creating Supplier vertices...")
        sup_count = populator.create_suppliers()

        logger.info("\n[4/9] Creating Product vertices with relationships...")
        prod_count = populator.create_products()

        logger.info("\n[5/9] Creating Customer vertices...")
        cust_count = populator.create_customers()

        logger.info("\n[6/9] Creating Employee vertices...")
        emp_count = populator.create_employees()

        logger.info("\n[7/9] Creating Order vertices with relationships...")
        order_count = populator.create_orders()

        logger.info("\n[8/9] Creating Order-Product relationships...")
        detail_count = populator.create_order_details()

        # Create document entities and extract relationships
        logger.info("\n[9/9] Creating Document vertices and extracting relationships...")
        doc_count, doc_rel_count = populator.create_documents()

        # Get final statistics
        logger.info("\n" + "=" * 60)
        logger.info("Graph Population Summary:")
        stats = populator.get_graph_stats()
        for key, value in sorted(stats.items()):
            logger.info(f"  {key}: {value}")

        logger.info("\n" + "=" * 60)
        logger.info("✅ Neptune knowledge graph population complete!")
        logger.info("\nYou can now use the /v3/reasoning endpoint for multi-hop queries:")
        logger.info('  curl -X POST "<API_URL>/v3/reasoning" \\')
        logger.info('    -H "Content-Type: application/json" \\')
        logger.info('    -d \'{"action": "query_graph", "entity": "Queso Cabrales", "depth": 3}\'')

    except Exception as e:
        logger.error(f"❌ Failed to populate Neptune: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
