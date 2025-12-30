# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Vector Embeddings Agent using Amazon Bedrock and OpenSearch
Handles semantic search, hybrid RAG, and vector operations
"""
import json
import boto3
import os
import logging
from typing import Dict, Any, List
from datetime import datetime
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class VectorEmbeddingsAgent:
    """Agent for vector embeddings and semantic search"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
        self.region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=self.region)
        self.s3 = boto3.client('s3')

        # OpenSearch setup
        self.opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT', '').replace('https://', '')

        # Data sources
        self.data_bucket = os.environ.get('DATA_BUCKET', '')
        self.vector_bucket = os.environ.get('VECTOR_BUCKET', '')

        # Models - Use Nova Pro for simpler embedding tasks
        self.embedding_model = 'amazon.titan-embed-text-v2:0'
        self.nova_model = 'us.amazon.nova-pro-v1:0'

        # Initialize OpenSearch client
        self.os_client = self._init_opensearch_client()

    def _init_opensearch_client(self):
        """Initialize OpenSearch client with AWS auth"""
        if not self.opensearch_endpoint:
            logger.warning("OpenSearch endpoint not configured")
            return None

        try:
            credentials = boto3.Session().get_credentials()
            awsauth = AWS4Auth(
                credentials.access_key,
                credentials.secret_key,
                self.region,
                'es',
                session_token=credentials.token
            )

            client = OpenSearch(
                hosts=[{'host': self.opensearch_endpoint, 'port': 443}],
                http_auth=awsauth,
                use_ssl=True,
                verify_certs=True,
                connection_class=RequestsHttpConnection,
                timeout=30
            )

            return client
        except Exception as e:
            logger.error(f"Error initializing OpenSearch client: {e}")
            return None

    def generate_embedding(self, text: str) -> List[float]:
        """Generate embedding vector for text"""
        try:
            response = self.bedrock.invoke_model(
                modelId=self.embedding_model,
                body=json.dumps({"inputText": text})
            )

            response_body = json.loads(response['body'].read())
            return response_body['embedding']

        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            return []

    def setup_index(self, index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Create OpenSearch index with vector support"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            # Check if index exists
            if self.os_client.indices.exists(index=index_name):
                return {
                    'success': True,
                    'message': f'Index {index_name} already exists',
                    'index_name': index_name
                }

            # Create index with k-NN settings
            index_body = {
                "settings": {
                    "index.knn": True,
                    "number_of_shards": 1,
                    "number_of_replicas": 0
                },
                "mappings": {
                    "properties": {
                        "text": {"type": "text"},
                        "embedding": {
                            "type": "knn_vector",
                            "dimension": 1024,  # Titan v2 embedding dimension
                            "method": {
                                "name": "hnsw",
                                "space_type": "cosinesimil",
                                "engine": "nmslib",
                                "parameters": {
                                    "ef_construction": 128,
                                    "m": 16
                                }
                            }
                        },
                        "metadata": {
                            "properties": {
                                "source": {"type": "keyword"},
                                "category": {"type": "keyword"},
                                "timestamp": {"type": "date"},
                                "document_id": {"type": "keyword"}
                            }
                        }
                    }
                }
            }

            self.os_client.indices.create(index=index_name, body=index_body)

            return {
                'success': True,
                'message': f'Created index {index_name}',
                'index_name': index_name
            }

        except Exception as e:
            logger.error(f"Error setting up index: {e}")
            return {'success': False, 'error': str(e)}

    def index_document(self, text: str, metadata: Dict = None, index_name: str = 'semantic-documents', doc_id: str = None) -> Dict[str, Any]:
        """Generate embedding and index document"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            # Generate embedding
            embedding = self.generate_embedding(text)
            if not embedding:
                return {'success': False, 'error': 'Failed to generate embedding'}

            # Prepare document
            # Store metadata fields at both nested and top level for easier querying
            document = {
                'text': text,
                'embedding': embedding,
                'metadata': metadata or {},
                'indexed_at': datetime.utcnow().isoformat()
            }

            # For products, also store metadata fields at top level
            if metadata and index_name == 'products':
                document.update({
                    'product_id': metadata.get('product_id'),
                    'product_name': metadata.get('product_name'),
                    'category': metadata.get('category'),
                    'supplier': metadata.get('supplier'),
                    'unit_price': metadata.get('unit_price'),
                    'units_in_stock': metadata.get('units_in_stock'),
                    'description': text,
                    'search_text': text
                })
            # For documents, store common fields at top level
            elif metadata and index_name == 'documents':
                document.update({
                    'document_id': doc_id,
                    'title': metadata.get('title', ''),
                    'category': metadata.get('category', ''),
                    'source_path': metadata.get('source_path', ''),
                    'content': text
                })

            # Index document
            if doc_id:
                response = self.os_client.index(
                    index=index_name,
                    id=doc_id,
                    body=document
                )
            else:
                response = self.os_client.index(
                    index=index_name,
                    body=document
                )

            return {
                'success': True,
                'document_id': response['_id'],
                'index_name': index_name,
                'embedding_dimension': len(embedding)
            }

        except Exception as e:
            logger.error(f"Error indexing document: {e}")
            return {'success': False, 'error': str(e)}

    def semantic_search(self, query: str, limit: int = 5, similarity_threshold: float = 0.7, index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Perform semantic search using vector similarity"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            # Generate query embedding
            query_embedding = self.generate_embedding(query)
            if not query_embedding:
                return {'success': False, 'error': 'Failed to generate query embedding'}

            # Determine which fields to return based on index
            if index_name == 'products':
                source_fields = ["product_id", "product_name", "category", "supplier", "unit_price", "units_in_stock", "description", "search_text"]
            else:
                source_fields = ["document_id", "content", "title", "category", "source_path"]

            # k-NN search
            search_body = {
                "size": limit,
                "query": {
                    "knn": {
                        "embedding": {
                            "vector": query_embedding,
                            "k": limit
                        }
                    }
                },
                "_source": source_fields
            }

            response = self.os_client.search(index=index_name, body=search_body)

            # Filter by similarity threshold and format results
            results = []
            for hit in response['hits']['hits']:
                score = hit['_score']
                if score >= similarity_threshold:
                    source = hit['_source']

                    if index_name == 'products':
                        # Format product results
                        results.append({
                            'document_id': hit['_id'],
                            'text': source.get('description', source.get('search_text', '')),
                            'metadata': {
                                'product_name': source.get('product_name', ''),
                                'category': source.get('category', ''),
                                'supplier': source.get('supplier', ''),
                                'unit_price': source.get('unit_price', 0),
                                'units_in_stock': source.get('units_in_stock', 0)
                            },
                            'similarity_score': score
                        })
                    else:
                        # Format document results
                        results.append({
                            'document_id': hit['_id'],
                            'text': source.get('content', ''),
                            'metadata': {
                                'title': source.get('title', ''),
                                'category': source.get('category', ''),
                                'source_path': source.get('source_path', '')
                            },
                            'similarity_score': score
                        })

            return {
                'success': True,
                'query': query,
                'results': results,
                'total_results': len(results),
                'similarity_threshold': similarity_threshold
            }

        except Exception as e:
            logger.error(f"Error in semantic search: {e}")
            return {'success': False, 'error': str(e)}

    def hybrid_search(self, query: str, filters: Dict = None, limit: int = 10, index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Hybrid search combining semantic and metadata filters"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            # Generate query embedding
            query_embedding = self.generate_embedding(query)
            if not query_embedding:
                return {'success': False, 'error': 'Failed to generate query embedding'}

            # Build hybrid query
            must_clauses = [
                {
                    "knn": {
                        "embedding": {
                            "vector": query_embedding,
                            "k": limit * 2  # Get more candidates for filtering
                        }
                    }
                }
            ]

            # Add metadata filters
            if filters:
                for key, value in filters.items():
                    must_clauses.append({
                        "term": {
                            f"metadata.{key}": value
                        }
                    })

            search_body = {
                "size": limit,
                "query": {
                    "bool": {
                        "must": must_clauses
                    }
                },
                "_source": ["text", "metadata"]
            }

            response = self.os_client.search(index=index_name, body=search_body)

            # Format results
            results = []
            for hit in response['hits']['hits']:
                results.append({
                    'document_id': hit['_id'],
                    'text': hit['_source'].get('text', ''),
                    'metadata': hit['_source'].get('metadata', {}),
                    'score': hit['_score']
                })

            return {
                'success': True,
                'query': query,
                'filters': filters or {},
                'results': results,
                'total_results': len(results)
            }

        except Exception as e:
            logger.error(f"Error in hybrid search: {e}")
            return {'success': False, 'error': str(e)}

    def batch_index_documents(self, documents: List[Dict], index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Batch index multiple documents"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            success_count = 0
            failed_count = 0
            errors = []

            for doc in documents:
                text = doc.get('text', '')
                metadata = doc.get('metadata', {})
                doc_id = doc.get('doc_id')

                result = self.index_document(text, metadata, index_name, doc_id)

                if result['success']:
                    success_count += 1
                else:
                    failed_count += 1
                    errors.append({
                        'doc_id': doc_id,
                        'error': result.get('error')
                    })

            return {
                'success': True,
                'total_documents': len(documents),
                'successful': success_count,
                'failed': failed_count,
                'errors': errors if errors else None
            }

        except Exception as e:
            logger.error(f"Error in batch indexing: {e}")
            return {'success': False, 'error': str(e)}

    def index_s3_documents(self, prefix: str = 'documents/', index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Index all documents from S3 bucket"""
        try:
            if not self.data_bucket:
                return {'success': False, 'error': 'Data bucket not configured'}

            # List objects
            paginator = self.s3.get_paginator('list_objects_v2')
            pages = paginator.paginate(Bucket=self.data_bucket, Prefix=prefix)

            indexed_count = 0
            errors = []

            for page in pages:
                for obj in page.get('Contents', []):
                    key = obj['Key']

                    # Skip directories
                    if key.endswith('/'):
                        continue

                    try:
                        # Get object
                        response = self.s3.get_object(Bucket=self.data_bucket, Key=key)
                        content = response['Body'].read().decode('utf-8')

                        # Index document
                        metadata = {
                            'source': 's3',
                            'bucket': self.data_bucket,
                            'key': key,
                            'size': obj['Size'],
                            'last_modified': obj['LastModified'].isoformat()
                        }

                        result = self.index_document(content, metadata, index_name, doc_id=key)

                        if result['success']:
                            indexed_count += 1
                        else:
                            errors.append({'key': key, 'error': result.get('error')})

                    except Exception as e:
                        logger.error(f"Error indexing {key}: {e}")
                        errors.append({'key': key, 'error': str(e)})

            return {
                'success': True,
                'indexed_count': indexed_count,
                'errors_count': len(errors),
                'errors': errors if errors else None
            }

        except Exception as e:
            logger.error(f"Error indexing S3 documents: {e}")
            return {'success': False, 'error': str(e)}


def lambda_handler(event, context):
    """Lambda handler for vector embeddings operations"""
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
    
    agent = VectorEmbeddingsAgent()

    try:
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        action = body.get('action', 'semantic_search')

        logger.info(f"Processing action: {action}")

        # Route to appropriate action
        if action == 'setup_index':
            index_name = body.get('index_name', 'semantic-documents')
            result = agent.setup_index(index_name)

        elif action == 'index_document':
            text = body.get('text', '')
            metadata = body.get('metadata', {})
            index_name = body.get('index_name', 'semantic-documents')
            doc_id = body.get('doc_id')
            result = agent.index_document(text, metadata, index_name, doc_id)

        elif action == 'semantic_search':
            query = body.get('query', '')
            limit = body.get('limit', 5)
            similarity_threshold = body.get('similarity_threshold', 0.7)
            index_name = body.get('index_name', 'semantic-documents')
            result = agent.semantic_search(query, limit, similarity_threshold, index_name)

        elif action == 'hybrid_search':
            query = body.get('query', '')
            filters = body.get('filters', {})
            limit = body.get('limit', 10)
            index_name = body.get('index_name', 'semantic-documents')
            result = agent.hybrid_search(query, filters, limit, index_name)

        elif action == 'batch_index':
            documents = body.get('documents', [])
            index_name = body.get('index_name', 'semantic-documents')
            result = agent.batch_index_documents(documents, index_name)

        elif action == 'index_s3_documents':
            prefix = body.get('prefix', 'documents/')
            index_name = body.get('index_name', 'semantic-documents')
            result = agent.index_s3_documents(prefix, index_name)

        elif action == 'health_check':
            result = {
                'success': True,
                'service': 'Vector Embeddings Agent',
                'status': 'healthy',
                'opensearch_configured': agent.os_client is not None,
                'embedding_model': agent.embedding_model,
                'available_actions': [
                    'setup_index',
                    'index_document',
                    'semantic_search',
                    'hybrid_search',
                    'batch_index',
                    'index_s3_documents'
                ],
                'timestamp': datetime.utcnow().isoformat()
            }

        else:
            result = {
                'success': False,
                'error': f'Unknown action: {action}',
                'available_actions': [
                    'setup_index',
                    'index_document',
                    'semantic_search',
                    'hybrid_search',
                    'batch_index',
                    'index_s3_documents',
                    'health_check'
                ]
            }

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps(result)
        }

    except Exception as e:
        logger.error(f"Error in vector embeddings handler: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            })
        }
