#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Script to populate OpenSearch indices with product and document embeddings
Uses Amazon Bedrock Titan Embed v2 for generating embeddings

Note: This script uses direct PostgreSQL connection (psycopg2) instead of RDS Data API
to avoid MD5/SCRAM-SHA-256 authentication issues. It should be run from within the VPC
(e.g., via the jump host) or from a location with network access to the RDS cluster.
"""
import boto3
import json
import logging
import sys
import os
import psycopg2
from typing import List, Dict, Any
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class OpenSearchPopulator:
    """Populate OpenSearch with product and document embeddings"""

    def __init__(self):
        self.cfn = boto3.client('cloudformation')
        self.secretsmanager = boto3.client('secretsmanager')
        self.s3 = boto3.client('s3')
        self.bedrock = boto3.client('bedrock-runtime')

        # Get stack outputs
        self.outputs = self._get_stack_outputs()

        # Initialize OpenSearch client
        self.os_client = self._init_opensearch_client()

        # Bedrock models
        self.embedding_model = 'amazon.titan-embed-text-v2:0'

    def _get_stack_outputs(self) -> Dict[str, str]:
        """Get outputs from SemanticLayer stack"""
        outputs = {}

        try:
            # Get unified stack outputs
            response = self.cfn.describe_stacks(StackName='SemanticLayer')
            for output in response['Stacks'][0]['Outputs']:
                outputs[output['OutputKey']] = output['OutputValue']

            logger.info(f"Retrieved {len(outputs)} stack outputs")
            return outputs

        except Exception as e:
            logger.error(f"Failed to get stack outputs: {e}")
            raise

    def _init_opensearch_client(self):
        """Initialize OpenSearch client with AWS auth"""
        try:
            endpoint = self.outputs.get('OpenSearchEndpoint', '').replace('https://', '')
            if not endpoint:
                raise ValueError("OpenSearch endpoint not found in stack outputs")

            # Use AWS_REGION if set, otherwise get from boto3 session
            session = boto3.Session()
            region = os.environ.get('AWS_REGION', session.region_name)
            credentials = session.get_credentials()
            awsauth = AWS4Auth(
                credentials.access_key,
                credentials.secret_key,
                region,
                'es',
                session_token=credentials.token
            )

            client = OpenSearch(
                hosts=[{'host': endpoint, 'port': 443}],
                http_auth=awsauth,
                use_ssl=True,
                verify_certs=True,
                connection_class=RequestsHttpConnection,
                timeout=30
            )

            logger.info(f"Connected to OpenSearch at {endpoint}")
            return client

        except Exception as e:
            logger.error(f"Failed to initialize OpenSearch client: {e}")
            raise

    def generate_embedding(self, text: str) -> List[float]:
        """Generate embedding vector using Bedrock Titan"""
        try:
            response = self.bedrock.invoke_model(
                modelId=self.embedding_model,
                body=json.dumps({"inputText": text})
            )

            response_body = json.loads(response['body'].read())
            return response_body['embedding']

        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            raise

    def create_products_index(self, index_name: str = 'products'):
        """Create OpenSearch index for products with k-NN support"""
        try:
            if self.os_client.indices.exists(index=index_name):
                logger.info(f"Index '{index_name}' already exists, deleting...")
                self.os_client.indices.delete(index=index_name)

            index_body = {
                "settings": {
                    "index.knn": True,
                    "number_of_shards": 1,
                    "number_of_replicas": 0
                },
                "mappings": {
                    "properties": {
                        "product_id": {"type": "integer"},
                        "product_name": {"type": "text"},
                        "category": {"type": "keyword"},
                        "supplier": {"type": "text"},
                        "unit_price": {"type": "float"},
                        "units_in_stock": {"type": "integer"},
                        "description": {"type": "text"},
                        "search_text": {"type": "text"},
                        "embedding": {
                            "type": "knn_vector",
                            "dimension": 1024,  # Titan v2 dimension
                            "method": {
                                "name": "hnsw",
                                "space_type": "cosinesimil",
                                "engine": "nmslib",
                                "parameters": {
                                    "ef_construction": 128,
                                    "m": 16
                                }
                            }
                        }
                    }
                }
            }

            self.os_client.indices.create(index=index_name, body=index_body)
            logger.info(f"Created index '{index_name}' with k-NN support")

        except Exception as e:
            logger.error(f"Error creating products index: {e}")
            raise

    def create_documents_index(self, index_name: str = 'documents'):
        """Create OpenSearch index for documents with k-NN support"""
        try:
            if self.os_client.indices.exists(index=index_name):
                logger.info(f"Index '{index_name}' already exists, deleting...")
                self.os_client.indices.delete(index=index_name)

            index_body = {
                "settings": {
                    "index.knn": True,
                    "number_of_shards": 1,
                    "number_of_replicas": 0
                },
                "mappings": {
                    "properties": {
                        "document_id": {"type": "keyword"},
                        "content": {"type": "text"},
                        "title": {"type": "text"},
                        "category": {"type": "keyword"},
                        "source_path": {"type": "keyword"},
                        "size_bytes": {"type": "integer"},
                        "last_modified": {"type": "date"},
                        "embedding": {
                            "type": "knn_vector",
                            "dimension": 1024,
                            "method": {
                                "name": "hnsw",
                                "space_type": "cosinesimil",
                                "engine": "nmslib",
                                "parameters": {
                                    "ef_construction": 128,
                                    "m": 16
                                }
                            }
                        }
                    }
                }
            }

            self.os_client.indices.create(index=index_name, body=index_body)
            logger.info(f"Created index '{index_name}' with k-NN support")

        except Exception as e:
            logger.error(f"Error creating documents index: {e}")
            raise

    def fetch_products(self) -> List[Dict[str, Any]]:
        """Fetch all products from RDS with related information using direct connection"""
        try:
            # Get RDS endpoint and secret
            rds_endpoint = self.outputs['RdsEndpoint']
            secret_arn = self.outputs['RdsSecretArn']

            # Retrieve database credentials from Secrets Manager
            secret_response = self.secretsmanager.get_secret_value(SecretId=secret_arn)
            secret = json.loads(secret_response['SecretString'])

            # Connect to database
            conn = psycopg2.connect(
                host=rds_endpoint,
                port=5432,
                database='northwind',
                user=secret['username'],
                password=secret['password']
            )

            cursor = conn.cursor()

            sql = """
            SELECT
                p.product_id,
                p.product_name,
                c.category_name,
                s.company_name as supplier_name,
                s.country as supplier_country,
                p.unit_price,
                p.units_in_stock,
                p.discontinued
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.category_id
            LEFT JOIN suppliers s ON p.supplier_id = s.supplier_id
            ORDER BY p.product_id
            """

            cursor.execute(sql)
            rows = cursor.fetchall()

            products = []
            for row in rows:
                product = {
                    'product_id': row[0],
                    'product_name': row[1] or '',
                    'category': row[2] or 'Unknown',
                    'supplier': row[3] or 'Unknown',
                    'supplier_country': row[4] or 'Unknown',
                    'unit_price': float(row[5]) if row[5] is not None else 0.0,
                    'units_in_stock': row[6] or 0,
                    'discontinued': row[7] or False
                }
                products.append(product)

            cursor.close()
            conn.close()

            logger.info(f"Fetched {len(products)} products from database")
            return products

        except Exception as e:
            logger.error(f"Error fetching products: {e}")
            raise

    def index_products(self, products: List[Dict[str, Any]], index_name: str = 'products'):
        """Generate embeddings and index products"""
        indexed_count = 0

        for product in products:
            try:
                # Create rich text representation for embedding
                search_text = f"{product['product_name']} - {product['category']} "
                search_text += f"from {product['supplier']} ({product['supplier_country']}). "
                search_text += f"Price: ${product['unit_price']:.2f}. "

                if product['discontinued']:
                    search_text += "DISCONTINUED. "
                elif product['units_in_stock'] == 0:
                    search_text += "Out of stock. "
                else:
                    search_text += f"In stock: {product['units_in_stock']} units. "

                # Generate embedding
                embedding = self.generate_embedding(search_text)

                # Prepare document
                doc = {
                    'product_id': product['product_id'],
                    'product_name': product['product_name'],
                    'category': product['category'],
                    'supplier': product['supplier'],
                    'unit_price': product['unit_price'],
                    'units_in_stock': product['units_in_stock'],
                    'description': search_text,
                    'search_text': search_text,
                    'embedding': embedding
                }

                # Index document
                self.os_client.index(
                    index=index_name,
                    id=str(product['product_id']),
                    body=doc
                )

                indexed_count += 1
                logger.info(f"Indexed product {indexed_count}/{len(products)}: {product['product_name']}")

            except Exception as e:
                logger.error(f"Error indexing product {product['product_id']}: {e}")

        logger.info(f"Successfully indexed {indexed_count} products")
        return indexed_count

    def fetch_documents(self) -> List[Dict[str, Any]]:
        """Fetch all documents from S3"""
        try:
            bucket_name = self.outputs['DataBucketName']
            prefix = 'unstructured/'

            documents = []

            # Check if prefix exists
            try:
                paginator = self.s3.get_paginator('list_objects_v2')
                pages = paginator.paginate(Bucket=bucket_name, Prefix=prefix)

                for page in pages:
                    for obj in page.get('Contents', []):
                        key = obj['Key']

                        # Skip directories and README
                        if key.endswith('/') or 'README' in key:
                            continue

                        # Get object content
                        try:
                            response = self.s3.get_object(Bucket=bucket_name, Key=key)
                            content = response['Body'].read().decode('utf-8', errors='ignore')

                            # Extract category from path
                            parts = key.split('/')
                            category = parts[1] if len(parts) > 2 else 'general'

                            # Extract title from content (first line) or filename
                            title = content.split('\n')[0].replace('#', '').strip() if content else key.split('/')[-1]

                            documents.append({
                                'document_id': key,
                                'content': content,
                                'title': title,
                                'category': category,
                                'source_path': key,
                                'size_bytes': obj['Size'],
                                'last_modified': obj['LastModified'].isoformat()
                            })
                        except Exception as e:
                            logger.warning(f"Skipping document {key}: {e}")
                            continue

            except self.s3.exceptions.NoSuchKey:
                logger.warning(f"No documents found in s3://{bucket_name}/{prefix}")

            if len(documents) == 0:
                logger.warning(f"No documents found in S3 bucket at {prefix}. Skipping document indexing.")
            else:
                logger.info(f"Fetched {len(documents)} documents from S3")

            return documents

        except Exception as e:
            logger.error(f"Error fetching documents: {e}")
            raise

    def index_documents(self, documents: List[Dict[str, Any]], index_name: str = 'documents'):
        """Generate embeddings and index documents"""
        indexed_count = 0

        for doc in documents:
            try:
                # Generate embedding from full content
                # Truncate very long documents for embedding
                text_for_embedding = doc['content'][:8000]  # Titan limit consideration
                embedding = self.generate_embedding(text_for_embedding)

                # Prepare document for indexing
                index_doc = {
                    'document_id': doc['document_id'],
                    'content': doc['content'],
                    'title': doc['title'],
                    'category': doc['category'],
                    'source_path': doc['source_path'],
                    'size_bytes': doc['size_bytes'],
                    'last_modified': doc['last_modified'],
                    'embedding': embedding
                }

                # Index document
                self.os_client.index(
                    index=index_name,
                    id=doc['document_id'],
                    body=index_doc
                )

                indexed_count += 1
                logger.info(f"Indexed document {indexed_count}/{len(documents)}: {doc['title']}")

            except Exception as e:
                logger.error(f"Error indexing document {doc['document_id']}: {e}")

        logger.info(f"Successfully indexed {indexed_count} documents")
        return indexed_count

    def verify_indices(self):
        """Verify that indices were created and populated correctly"""
        try:
            for index_name in ['products', 'documents']:
                if self.os_client.indices.exists(index=index_name):
                    count = self.os_client.count(index=index_name)['count']
                    logger.info(f"✓ Index '{index_name}' contains {count} documents")
                else:
                    logger.warning(f"✗ Index '{index_name}' does not exist")
        except Exception as e:
            logger.error(f"Error verifying indices: {e}")


def main():
    """Main execution function"""
    logger.info("Starting OpenSearch population script")
    logger.info("=" * 60)

    try:
        # Initialize populator
        populator = OpenSearchPopulator()

        # Create indices
        logger.info("\n[1/5] Creating OpenSearch indices...")
        populator.create_products_index()
        populator.create_documents_index()

        # Fetch and index products
        logger.info("\n[2/5] Fetching products from database...")
        products = populator.fetch_products()

        logger.info("\n[3/5] Generating embeddings and indexing products...")
        product_count = populator.index_products(products)

        # Fetch and index documents
        logger.info("\n[4/5] Fetching documents from S3...")
        documents = populator.fetch_documents()

        logger.info("\n[5/5] Generating embeddings and indexing documents...")
        if len(documents) > 0:
            doc_count = populator.index_documents(documents)
        else:
            logger.info("No documents to index. Skipping document indexing step.")
            doc_count = 0

        # Verify
        logger.info("\n" + "=" * 60)
        logger.info("Verification:")
        populator.verify_indices()

        logger.info("\n" + "=" * 60)
        logger.info("✅ OpenSearch population complete!")
        logger.info(f"   - Products indexed: {product_count}")
        logger.info(f"   - Documents indexed: {doc_count}")
        logger.info("\nYou can now use the /v3/embeddings endpoint for semantic search:")
        logger.info('  curl -X POST "<API_URL>/v3/embeddings" \\')
        logger.info('    -H "Content-Type: application/json" \\')
        logger.info('    -d \'{"action": "semantic_search", "query": "dairy products", "index_name": "products"}\'')

    except Exception as e:
        logger.error(f"❌ Failed to populate OpenSearch: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
