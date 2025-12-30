# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Vector Embeddings Agent Logic
Provides semantic search and vector operations using OpenSearch and Bedrock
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
    """Agent for vector embeddings and semantic search operations"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION', 'us-west-2'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.s3 = boto3.client('s3', region_name=region)

        # OpenSearch configuration
        self.opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT', '')
        self.data_bucket = os.environ.get('DATA_BUCKET_NAME', '')

        # Models
        self.embedding_model = 'amazon.titan-embed-text-v2:0'

        # Initialize OpenSearch client
        self.os_client = self._init_opensearch_client()

    def _init_opensearch_client(self):
        """Initialize OpenSearch client with AWS auth"""
        if not self.opensearch_endpoint:
            logger.warning("OpenSearch endpoint not configured")
            return None

        try:
            # Remove https:// if present
            host = self.opensearch_endpoint.replace('https://', '').replace('http://', '')

            # Get AWS credentials for signing requests
            credentials = boto3.Session().get_credentials()
            region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION', 'us-west-2'))

            awsauth = AWS4Auth(
                credentials.access_key,
                credentials.secret_key,
                region,
                'es',
                session_token=credentials.token
            )

            os_client = OpenSearch(
                hosts=[{'host': host, 'port': 443}],
                http_auth=awsauth,
                use_ssl=True,
                verify_certs=True,
                connection_class=RequestsHttpConnection
            )

            logger.info(f"OpenSearch client initialized: {host}")
            return os_client

        except Exception as e:
            logger.error(f"Error initializing OpenSearch client: {e}")
            return None

    def generate_embedding(self, text: str) -> List[float]:
        """Generate embedding vector using Bedrock Titan"""
        try:
            body = json.dumps({
                "inputText": text,
                "dimensions": 1024,
                "normalize": True
            })

            response = self.bedrock.invoke_model(
                modelId=self.embedding_model,
                body=body
            )

            response_body = json.loads(response['body'].read())
            return response_body['embedding']

        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            raise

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
                    "index": {
                        "knn": True,
                        "knn.algo_param.ef_search": 512
                    }
                },
                "mappings": {
                    "properties": {
                        "embedding": {
                            "type": "knn_vector",
                            "dimension": 1024,
                            "method": {
                                "name": "hnsw",
                                "space_type": "cosinesimil",
                                "engine": "nmslib",
                                "parameters": {
                                    "ef_construction": 512,
                                    "m": 16
                                }
                            }
                        },
                        "text": {"type": "text"},
                        "metadata": {"type": "object", "enabled": True},
                        "timestamp": {"type": "date"}
                    }
                }
            }

            self.os_client.indices.create(index=index_name, body=index_body)

            return {
                'success': True,
                'message': f'Index {index_name} created successfully',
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

            # Prepare document
            document = {
                'text': text,
                'embedding': embedding,
                'metadata': metadata or {},
                'timestamp': datetime.utcnow().isoformat()
            }

            # Index document
            if doc_id:
                response = self.os_client.index(
                    index=index_name,
                    body=document,
                    id=doc_id,
                    refresh=True
                )
            else:
                response = self.os_client.index(
                    index=index_name,
                    body=document,
                    refresh=True
                )

            return {
                'success': True,
                'document_id': response['_id'],
                'index_name': index_name,
                'text_length': len(text)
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

            # Build k-NN search query
            # Return all fields except the embedding vector (which is large and not needed)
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
                "_source": {"excludes": ["embedding"]}
            }

            # Execute search
            response = self.os_client.search(index=index_name, body=search_body)

            # Parse results
            results = []
            for hit in response['hits']['hits']:
                score = hit['_score']

                # Apply similarity threshold
                if score >= similarity_threshold:
                    source = hit['_source']

                    # Return all fields from the source document
                    # This makes the agent schema-agnostic
                    result = {
                        'document_id': hit['_id'],
                        'similarity_score': score,
                    }

                    # Add all fields from source
                    result.update(source)

                    results.append(result)

            return {
                'success': True,
                'query': query,
                'results': results,
                'total_results': len(results),
                'index_name': index_name
            }

        except Exception as e:
            logger.error(f"Error performing semantic search: {e}")
            return {'success': False, 'error': str(e)}

    def hybrid_search(self, query: str, filters: Dict = None, limit: int = 10, index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Hybrid search combining semantic and metadata filters"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            # Generate query embedding
            query_embedding = self.generate_embedding(query)

            # Build hybrid query with filters
            must_clauses = [
                {
                    "knn": {
                        "embedding": {
                            "vector": query_embedding,
                            "k": limit
                        }
                    }
                }
            ]

            # Add metadata filters if provided
            if filters:
                for key, value in filters.items():
                    must_clauses.append({
                        "term": {f"metadata.{key}": value}
                    })

            search_body = {
                "size": limit,
                "query": {
                    "bool": {
                        "must": must_clauses
                    }
                },
                "_source": {"excludes": ["embedding"]}
            }

            # Execute search
            response = self.os_client.search(index=index_name, body=search_body)

            # Parse results - return all fields to be schema-agnostic
            results = []
            for hit in response['hits']['hits']:
                result = {
                    'document_id': hit['_id'],
                    'similarity_score': hit['_score'],
                }
                result.update(hit['_source'])
                results.append(result)

            return {
                'success': True,
                'query': query,
                'filters': filters or {},
                'results': results,
                'total_results': len(results),
                'index_name': index_name
            }

        except Exception as e:
            logger.error(f"Error performing hybrid search: {e}")
            return {'success': False, 'error': str(e)}

    def batch_index_documents(self, documents: List[Dict], index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Batch index multiple documents"""
        try:
            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            successful = 0
            failed = 0
            errors = []

            for doc in documents:
                try:
                    text = doc.get('text', '')
                    metadata = doc.get('metadata', {})
                    doc_id = doc.get('id')

                    result = self.index_document(text, metadata, index_name, doc_id)

                    if result['success']:
                        successful += 1
                    else:
                        failed += 1
                        errors.append(result.get('error', 'Unknown error'))

                except Exception as e:
                    failed += 1
                    errors.append(str(e))

            return {
                'success': True,
                'total_documents': len(documents),
                'successful': successful,
                'failed': failed,
                'errors': errors if errors else None,
                'index_name': index_name
            }

        except Exception as e:
            logger.error(f"Error batch indexing documents: {e}")
            return {'success': False, 'error': str(e)}

    def index_s3_documents(self, prefix: str = 'documents/', index_name: str = 'semantic-documents') -> Dict[str, Any]:
        """Index all documents from S3 bucket"""
        try:
            if not self.data_bucket:
                return {'success': False, 'error': 'Data bucket not configured'}

            if not self.os_client:
                return {'success': False, 'error': 'OpenSearch client not initialized'}

            # List objects in S3
            response = self.s3.list_objects_v2(
                Bucket=self.data_bucket,
                Prefix=prefix
            )

            if 'Contents' not in response:
                return {
                    'success': True,
                    'message': 'No documents found in S3',
                    'total_documents': 0
                }

            successful = 0
            failed = 0
            errors = []

            for obj in response['Contents']:
                key = obj['Key']

                # Skip directories
                if key.endswith('/'):
                    continue

                try:
                    # Get object content
                    s3_response = self.s3.get_object(
                        Bucket=self.data_bucket,
                        Key=key
                    )

                    content = s3_response['Body'].read().decode('utf-8')

                    # Extract metadata from S3 object
                    metadata = {
                        's3_key': key,
                        's3_bucket': self.data_bucket,
                        'file_name': key.split('/')[-1],
                        'size': obj['Size'],
                        'last_modified': obj['LastModified'].isoformat()
                    }

                    # Index document
                    result = self.index_document(
                        text=content,
                        metadata=metadata,
                        index_name=index_name,
                        doc_id=key.replace('/', '_')
                    )

                    if result['success']:
                        successful += 1
                    else:
                        failed += 1
                        errors.append(f"{key}: {result.get('error', 'Unknown error')}")

                except Exception as e:
                    failed += 1
                    errors.append(f"{key}: {str(e)}")

            return {
                'success': True,
                'total_documents': successful + failed,
                'successful': successful,
                'failed': failed,
                'errors': errors if errors else None,
                'index_name': index_name,
                's3_bucket': self.data_bucket,
                's3_prefix': prefix
            }

        except Exception as e:
            logger.error(f"Error indexing S3 documents: {e}")
            return {'success': False, 'error': str(e)}

    def health_check(self) -> Dict[str, Any]:
        """Service health status"""
        opensearch_status = 'disconnected'
        if self.os_client:
            try:
                self.os_client.cluster.health()
                opensearch_status = 'connected'
            except:
                opensearch_status = 'error'

        return {
            'success': True,
            'service': 'Vector Embeddings Agent',
            'status': 'healthy',
            'runtime': 'Bedrock AgentCore',
            'opensearch_configured': self.os_client is not None,
            'opensearch_status': opensearch_status,
            'data_bucket_configured': bool(self.data_bucket),
            'models': {
                'embeddings': self.embedding_model
            },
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
