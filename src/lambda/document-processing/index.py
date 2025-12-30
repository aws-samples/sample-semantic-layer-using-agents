# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import json
import os
import boto3
import logging
from typing import Dict, List, Any, Optional
from botocore.exceptions import ClientError
import uuid
from datetime import datetime

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
s3_client = boto3.client('s3')
textract_client = boto3.client('textract')
comprehend_client = boto3.client('comprehend')

class UnstructuredDataProcessor:
    def __init__(self):
        self.data_bucket = os.environ.get('DATA_BUCKET')
        self.neptune_endpoint = os.environ.get('NEPTUNE_ENDPOINT')

    def detect_document_type(self, s3_key: str) -> str:
        """Detect document type based on file extension"""
        extension = s3_key.lower().split('.')[-1]

        type_mapping = {
            'pdf': 'pdf',
            'png': 'image',
            'jpg': 'image',
            'jpeg': 'image',
            'tiff': 'image',
            'txt': 'text',
            'docx': 'document',
            'doc': 'document'
        }

        return type_mapping.get(extension, 'unknown')

    def extract_text_with_textract(self, s3_key: str) -> Dict[str, Any]:
        """Extract text from documents using Amazon Textract"""
        try:
            document_type = self.detect_document_type(s3_key)

            # Use appropriate Textract API based on document type
            if document_type in ['pdf', 'image']:
                response = textract_client.detect_document_text(
                    Document={
                        'S3Object': {
                            'Bucket': self.data_bucket,
                            'Name': s3_key
                        }
                    }
                )
            else:
                # For other document types, return error
                return {
                    'success': False,
                    'error': f'Unsupported document type: {document_type}'
                }

            # Extract text blocks
            extracted_text = []
            confidence_scores = []

            for block in response.get('Blocks', []):
                if block['BlockType'] == 'LINE':
                    text = block.get('Text', '')
                    confidence = block.get('Confidence', 0)

                    extracted_text.append(text)
                    confidence_scores.append(confidence)

            full_text = '\n'.join(extracted_text)
            avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0

            return {
                'success': True,
                'extracted_text': full_text,
                'line_count': len(extracted_text),
                'average_confidence': avg_confidence,
                'document_type': document_type,
                'extraction_method': 'textract'
            }

        except Exception as e:
            logger.error(f"Textract extraction failed for {s3_key}: {e}")
            return {
                'success': False,
                'error': str(e),
                'extraction_method': 'textract'
            }

    def extract_text_direct(self, s3_key: str) -> Dict[str, Any]:
        """Extract text directly for plain text files"""
        try:
            response = s3_client.get_object(Bucket=self.data_bucket, Key=s3_key)
            text_content = response['Body'].read().decode('utf-8')

            return {
                'success': True,
                'extracted_text': text_content,
                'line_count': len(text_content.split('\n')),
                'average_confidence': 100.0,  # Perfect confidence for direct text
                'document_type': 'text',
                'extraction_method': 'direct'
            }

        except Exception as e:
            logger.error(f"Direct text extraction failed for {s3_key}: {e}")
            return {
                'success': False,
                'error': str(e),
                'extraction_method': 'direct'
            }

    def extract_entities_with_comprehend(self, text: str) -> Dict[str, Any]:
        """Extract entities from text using Amazon Comprehend"""
        try:
            # Entity detection
            entities_response = comprehend_client.detect_entities(
                Text=text[:5000],  # Comprehend has text length limits
                LanguageCode='en'
            )

            # Key phrase extraction
            keyphrases_response = comprehend_client.detect_key_phrases(
                Text=text[:5000],
                LanguageCode='en'
            )

            # Sentiment analysis
            sentiment_response = comprehend_client.detect_sentiment(
                Text=text[:5000],
                LanguageCode='en'
            )

            # Process entities
            entities = []
            for entity in entities_response.get('Entities', []):
                entities.append({
                    'text': entity['Text'],
                    'type': entity['Type'],
                    'confidence': entity['Score'],
                    'begin_offset': entity['BeginOffset'],
                    'end_offset': entity['EndOffset']
                })

            # Process key phrases
            key_phrases = []
            for phrase in keyphrases_response.get('KeyPhrases', []):
                key_phrases.append({
                    'text': phrase['Text'],
                    'confidence': phrase['Score'],
                    'begin_offset': phrase['BeginOffset'],
                    'end_offset': phrase['EndOffset']
                })

            return {
                'success': True,
                'entities': entities,
                'key_phrases': key_phrases,
                'sentiment': {
                    'sentiment': sentiment_response['Sentiment'],
                    'confidence_scores': sentiment_response['SentimentScore']
                },
                'entity_count': len(entities),
                'phrase_count': len(key_phrases)
            }

        except Exception as e:
            logger.error(f"Comprehend analysis failed: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def process_document(self, s3_key: str, extract_entities: bool = True) -> Dict[str, Any]:
        """Main document processing pipeline"""
        try:
            processing_id = str(uuid.uuid4())
            timestamp = datetime.utcnow().isoformat()

            logger.info(f"Processing document {s3_key} with ID {processing_id}")

            # Step 1: Text extraction
            document_type = self.detect_document_type(s3_key)

            if document_type == 'text':
                extraction_result = self.extract_text_direct(s3_key)
            else:
                extraction_result = self.extract_text_with_textract(s3_key)

            if not extraction_result['success']:
                return {
                    'processing_id': processing_id,
                    'success': False,
                    'error': extraction_result['error'],
                    'stage': 'text_extraction'
                }

            extracted_text = extraction_result['extracted_text']

            # Step 2: Entity extraction (if requested)
            entity_analysis = None
            if extract_entities and extracted_text:
                entity_analysis = self.extract_entities_with_comprehend(extracted_text)

            # Step 3: Store processed results
            processed_data = {
                'processing_id': processing_id,
                'timestamp': timestamp,
                'source_document': s3_key,
                'document_type': document_type,
                'text_extraction': extraction_result,
                'entity_analysis': entity_analysis,
                'text_length': len(extracted_text),
                'success': True
            }

            # Save to S3 for future reference
            results_key = f"processed/{processing_id}.json"
            s3_client.put_object(
                Bucket=self.data_bucket,
                Key=results_key,
                Body=json.dumps(processed_data, indent=2),
                ContentType='application/json'
            )

            return processed_data

        except Exception as e:
            logger.error(f"Document processing failed for {s3_key}: {e}")
            return {
                'processing_id': processing_id if 'processing_id' in locals() else 'unknown',
                'success': False,
                'error': str(e),
                'stage': 'processing_pipeline'
            }

    def list_all_documents(self) -> List[Dict[str, Any]]:
        """List all documents in S3 unstructured data storage"""
        try:
            # List documents in the unstructured/ prefix
            documents_response = s3_client.list_objects_v2(
                Bucket=self.data_bucket,
                Prefix='unstructured/'
            )

            documents = []
            for obj in documents_response.get('Contents', []):
                key = obj['Key']
                # Skip directories and README files
                if key.endswith('/') or 'README' in key.upper():
                    continue

                documents.append({
                    'key': key,
                    'name': key.split('/')[-1],
                    'path': key,
                    'size': obj['Size'],
                    'last_modified': obj['LastModified'].isoformat(),
                    'document_type': self.detect_document_type(key)
                })

            return documents

        except Exception as e:
            logger.error(f"Failed to list documents: {e}")
            return []

    def search_documents(self, query: str) -> List[Dict[str, Any]]:
        """Search documents by content and metadata using natural language query"""
        try:
            logger.info(f"Searching documents for query: {query}")

            # Get all documents
            all_documents = self.list_all_documents()

            query_lower = query.lower()
            matching_documents = []

            for doc in all_documents:
                relevance_score = 0
                matched_keywords = []

                # Read document content for content-based search
                try:
                    content_response = s3_client.get_object(
                        Bucket=self.data_bucket,
                        Key=doc['key']
                    )
                    content = content_response['Body'].read().decode('utf-8', errors='ignore')
                    content_lower = content.lower()

                    # Check for exact query match in content
                    if query_lower in content_lower:
                        relevance_score += 50
                        matched_keywords.append(f"content:{query_lower[:20]}")

                    # Check if query keywords match document keywords
                    query_words = query_lower.split()
                    for query_word in query_words:
                        if len(query_word) > 3:  # Skip short words
                            if query_word in content_lower:
                                relevance_score += 15
                                matched_keywords.append(f"query_match:{query_word}")

                    # Check filename/path for keywords
                    path_lower = doc['key'].lower()
                    for query_word in query_words:
                        if len(query_word) > 3:
                            if query_word in path_lower:
                                relevance_score += 10
                                matched_keywords.append(f"path:{query_word}")

                    if relevance_score > 0:
                        # Extract context snippets
                        snippets = []
                        lines = content.split('\n')
                        for i, line in enumerate(lines):
                            if any(qw in line.lower() for qw in query_words if len(qw) > 3):
                                snippets.append({
                                    'line_number': i + 1,
                                    'text': line.strip()[:200]
                                })
                                if len(snippets) >= 3:
                                    break

                        matching_documents.append({
                            'document': doc,
                            'relevance_score': relevance_score,
                            'matched_keywords': list(set(matched_keywords))[:10],
                            'snippets': snippets
                        })

                except Exception as e:
                    logger.warning(f"Could not read document {doc['key']}: {e}")
                    continue

            # Sort by relevance
            matching_documents.sort(key=lambda x: x['relevance_score'], reverse=True)

            return matching_documents[:10]  # Return top 10

        except Exception as e:
            logger.error(f"Failed to search documents: {e}")
            return []

def handler(event, context):
    """Lambda handler for unstructured data processing"""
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
    
    logger.info(f"Received document processing request: {json.dumps(event)}")

    try:
        processor = UnstructuredDataProcessor()

        # Parse request method and path
        http_method = event.get('httpMethod', 'GET')
        path = event.get('path', '')

        # Parse request body
        query_params = event.get('queryStringParameters') or {}
        body = {}
        if event.get('body'):
            try:
                body = json.loads(event['body'])
            except json.JSONDecodeError:
                pass

        # Determine operation - support both body parameter and query parameter
        operation = body.get('operation') or query_params.get('operation', 'search')

        # For natural language search, support 'query' parameter
        if 'query' in body or 'query' in query_params:
            return handle_document_search(processor, body, query_params, context)
        elif operation == 'process_document':
            return handle_document_processing(processor, body)
        elif operation == 'list_documents' or operation == 'list':
            return handle_document_listing(processor)
        elif operation == 'batch_process':
            return handle_batch_processing(processor, body)
        elif operation == 'search':
            return handle_document_search(processor, body, query_params, context)
        else:
            return handle_status_request(processor)

    except Exception as e:
        logger.error(f"Error in document processing handler: {e}")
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

def handle_document_processing(processor, body):
    """Handle single document processing request"""
    s3_key = body.get('s3_key')
    extract_entities = body.get('extract_entities', True)

    if not s3_key:
        return {
            'statusCode': 400,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': 'Missing s3_key parameter'})
        }

    result = processor.process_document(s3_key, extract_entities)

    return {
        'statusCode': 200 if result['success'] else 500,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps(result)
    }

def handle_document_listing(processor):
    """Handle document listing request"""
    documents = processor.list_all_documents()

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'documents': documents,
            'document_count': len(documents),
            'operation': 'list_documents'
        })
    }

def handle_document_search(processor, body, query_params, context=None):
    """Handle document search request"""
    query = body.get('query') or query_params.get('query', '')

    if not query:
        return {
            'statusCode': 400,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': 'Missing query parameter'})
        }

    # Perform search
    matching_documents = processor.search_documents(query)

    # Format response for MCP compatibility
    response = {
        'documents': matching_documents,
        'total_documents': len(matching_documents),
        'query': query,
        'timestamp': context.aws_request_id if context else 'unknown',
        'operation': 'search'
    }

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps(response)
    }

def handle_batch_processing(processor, body):
    """Handle batch processing request"""
    document_keys = body.get('document_keys', [])
    extract_entities = body.get('extract_entities', True)

    results = []
    for s3_key in document_keys:
        result = processor.process_document(s3_key, extract_entities)
        results.append(result)

    successful_count = sum(1 for r in results if r['success'])

    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'batch_results': results,
            'total_documents': len(results),
            'successful_count': successful_count,
            'failed_count': len(results) - successful_count,
            'operation': 'batch_process'
        })
    }

def handle_status_request(processor):
    """Handle status request"""
    try:
        documents = processor.list_unprocessed_documents()

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'status': 'operational',
                'services': {
                    'textract': 'available',
                    'comprehend': 'available',
                    's3': processor.data_bucket
                },
                'unprocessed_documents': len(documents),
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
            'body': json.dumps({
                'status': 'error',
                'error': str(e)
            })
        }