# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Document Processing Orchestrator Lambda
Coordinates document processing workflow with retry logic and backoff
"""
import json
import boto3
import os
import logging
import time
import random
from datetime import datetime
from typing import Dict, Any, List, Optional
from botocore.exceptions import ClientError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize AWS clients
s3_client = boto3.client('s3')
textract_client = boto3.client('textract')
comprehend_client = boto3.client('comprehend')
bedrock_runtime = boto3.client('bedrock-runtime')
lambda_client = boto3.client('lambda')

# Environment variables
DATA_BUCKET = os.environ.get('DATA_BUCKET')
VECTOR_LAMBDA_ARN = os.environ.get('VECTOR_LAMBDA_ARN')
REASONING_LAMBDA_ARN = os.environ.get('REASONING_LAMBDA_ARN')
# Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
BEDROCK_REGION = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))


class DocumentOrchestrator:
    """Orchestrates document processing with retry logic"""

    def __init__(self):
        self.data_bucket = DATA_BUCKET
        self.embedding_model = 'amazon.titan-embed-text-v2:0'

        # Retry configuration
        self.max_retries = 5
        self.base_backoff = 2  # seconds
        self.max_backoff = 300  # 5 minutes
        self.jitter = True

    def calculate_backoff(self, attempt: int, base: float = None, max_delay: float = None) -> float:
        """
        Calculate exponential backoff with optional jitter

        Args:
            attempt: Current retry attempt (0-indexed)
            base: Base backoff in seconds
            max_delay: Maximum delay in seconds

        Returns:
            Delay in seconds
        """
        base = base or self.base_backoff
        max_delay = max_delay or self.max_backoff

        # Exponential backoff: base * (2 ^ attempt)
        delay = min(base * (2 ** attempt), max_delay)

        # Add jitter to prevent thundering herd
        if self.jitter:
            delay = delay * (0.5 + random.random() * 0.5)

        return delay

    def retry_with_backoff(self, func, *args, **kwargs):
        """
        Execute function with exponential backoff retry logic

        Args:
            func: Function to execute
            *args: Positional arguments for function
            **kwargs: Keyword arguments for function

        Returns:
            Function result

        Raises:
            Exception: If all retries exhausted
        """
        last_exception = None

        for attempt in range(self.max_retries):
            try:
                return func(*args, **kwargs)

            except ClientError as e:
                error_code = e.response['Error']['Code']
                last_exception = e

                # Determine if error is retryable
                retryable_errors = [
                    'ThrottlingException',
                    'TooManyRequestsException',
                    'ServiceUnavailable',
                    'InternalError',
                    'RequestTimeout'
                ]

                if error_code not in retryable_errors:
                    logger.error(f"Non-retryable error: {error_code}")
                    raise

                # Calculate backoff
                if error_code in ['ThrottlingException', 'TooManyRequestsException']:
                    # Longer backoff for throttling
                    delay = self.calculate_backoff(attempt, base=10)
                else:
                    delay = self.calculate_backoff(attempt)

                logger.warning(
                    f"Attempt {attempt + 1}/{self.max_retries} failed with {error_code}. "
                    f"Retrying in {delay:.2f}s..."
                )
                time.sleep(delay)

            except Exception as e:
                last_exception = e
                logger.error(f"Unexpected error on attempt {attempt + 1}: {e}")

                if attempt < self.max_retries - 1:
                    delay = self.calculate_backoff(attempt)
                    logger.info(f"Retrying in {delay:.2f}s...")
                    time.sleep(delay)
                else:
                    break

        # All retries exhausted
        logger.error(f"All {self.max_retries} retries exhausted")
        raise last_exception

    def extract_text(self, s3_key: str, file_type: str) -> Dict[str, Any]:
        """
        Extract text from document with retry logic

        Args:
            s3_key: S3 object key
            file_type: File type (pdf, image, text, document)

        Returns:
            Extraction result dictionary
        """
        try:
            if file_type == 'text':
                # Direct text extraction
                def get_text():
                    response = s3_client.get_object(Bucket=self.data_bucket, Key=s3_key)
                    return response['Body'].read().decode('utf-8')

                text = self.retry_with_backoff(get_text)

                return {
                    'success': True,
                    'text': text,
                    'method': 'direct',
                    'confidence': 100.0
                }

            elif file_type in ['pdf', 'image']:
                # Textract extraction with retry
                def detect_text():
                    return textract_client.detect_document_text(
                        Document={
                            'S3Object': {
                                'Bucket': self.data_bucket,
                                'Name': s3_key
                            }
                        }
                    )

                response = self.retry_with_backoff(detect_text)

                # Extract text blocks
                text_lines = []
                confidence_scores = []

                for block in response.get('Blocks', []):
                    if block['BlockType'] == 'LINE':
                        text_lines.append(block.get('Text', ''))
                        confidence_scores.append(block.get('Confidence', 0))

                avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0

                return {
                    'success': True,
                    'text': '\n'.join(text_lines),
                    'method': 'textract',
                    'confidence': avg_confidence,
                    'line_count': len(text_lines)
                }

            else:
                return {
                    'success': False,
                    'error': f'Unsupported file type: {file_type}'
                }

        except Exception as e:
            logger.error(f"Text extraction failed for {s3_key}: {e}")
            return {
                'success': False,
                'error': str(e),
                's3_key': s3_key
            }

    def extract_entities(self, text: str) -> Dict[str, Any]:
        """
        Extract entities using Comprehend with retry logic

        Args:
            text: Input text

        Returns:
            Entity extraction result
        """
        try:
            # Truncate text for Comprehend limits
            text_sample = text[:5000]

            def detect_entities():
                return comprehend_client.detect_entities(
                    Text=text_sample,
                    LanguageCode='en'
                )

            def detect_keyphrases():
                return comprehend_client.detect_key_phrases(
                    Text=text_sample,
                    LanguageCode='en'
                )

            # Execute with retry
            entities_response = self.retry_with_backoff(detect_entities)
            keyphrases_response = self.retry_with_backoff(detect_keyphrases)

            # Process results
            entities = [
                {
                    'text': e['Text'],
                    'type': e['Type'],
                    'confidence': e['Score']
                }
                for e in entities_response.get('Entities', [])
            ]

            key_phrases = [
                {
                    'text': kp['Text'],
                    'confidence': kp['Score']
                }
                for kp in keyphrases_response.get('KeyPhrases', [])
            ]

            return {
                'success': True,
                'entities': entities,
                'key_phrases': key_phrases,
                'entity_count': len(entities),
                'phrase_count': len(key_phrases)
            }

        except Exception as e:
            logger.error(f"Entity extraction failed: {e}")
            return {
                'success': False,
                'error': str(e),
                'entities': [],
                'key_phrases': []
            }

    def generate_embedding(self, text: str) -> Optional[List[float]]:
        """
        Generate embedding with Bedrock Titan using retry logic

        Args:
            text: Input text

        Returns:
            Embedding vector or None if failed
        """
        try:
            def invoke_bedrock():
                response = bedrock_runtime.invoke_model(
                    modelId=self.embedding_model,
                    body=json.dumps({"inputText": text[:8000]})  # Titan limit
                )
                body = json.loads(response['body'].read())
                return body['embedding']

            embedding = self.retry_with_backoff(invoke_bedrock)
            logger.info(f"Generated embedding of dimension {len(embedding)}")
            return embedding

        except Exception as e:
            logger.error(f"Embedding generation failed: {e}")
            return None

    def index_in_opensearch(self, document: Dict[str, Any]) -> Dict[str, Any]:
        """
        Index document in OpenSearch via Lambda with retry

        Args:
            document: Document data including text and metadata

        Returns:
            Indexing result
        """
        try:
            if not VECTOR_LAMBDA_ARN:
                return {'success': False, 'error': 'VECTOR_LAMBDA_ARN not configured'}

            payload = {
                'action': 'index_document',
                'text': document['text'],
                'metadata': document.get('metadata', {}),
                'index_name': document.get('index_name', 'documents'),
                'doc_id': document.get('doc_id')
            }

            def invoke_vector_lambda():
                response = lambda_client.invoke(
                    FunctionName=VECTOR_LAMBDA_ARN,
                    InvocationType='RequestResponse',
                    Payload=json.dumps(payload)
                )
                result = json.loads(response['Payload'].read())
                return result

            result = self.retry_with_backoff(invoke_vector_lambda)

            if isinstance(result, dict) and 'body' in result:
                result = json.loads(result['body'])

            return result

        except Exception as e:
            logger.error(f"OpenSearch indexing failed: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def create_graph_relationships(self, document: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create relationships in Neptune via Lambda with retry

        Args:
            document: Document data with entities and relationships

        Returns:
            Relationship creation result
        """
        try:
            if not REASONING_LAMBDA_ARN:
                return {'success': False, 'error': 'REASONING_LAMBDA_ARN not configured'}

            payload = {
                'action': 'create_document_vertex',
                'document': document
            }

            def invoke_reasoning_lambda():
                response = lambda_client.invoke(
                    FunctionName=REASONING_LAMBDA_ARN,
                    InvocationType='RequestResponse',
                    Payload=json.dumps(payload)
                )
                result = json.loads(response['Payload'].read())
                return result

            result = self.retry_with_backoff(invoke_reasoning_lambda)

            if isinstance(result, dict) and 'body' in result:
                result = json.loads(result['body'])

            return result

        except Exception as e:
            logger.error(f"Graph relationship creation failed: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def process_document_batch(self, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Process a batch of documents

        Args:
            events: List of S3 event dictionaries

        Returns:
            Batch processing results
        """
        results = {
            'successful': 0,
            'failed': 0,
            'documents': []
        }

        for event in events:
            s3_key = event['key']
            file_type = event.get('file_type', 'unknown')

            logger.info(f"Processing document: {s3_key} (type: {file_type})")

            try:
                # Step 1: Extract text
                extraction_result = self.extract_text(s3_key, file_type)

                if not extraction_result['success']:
                    results['failed'] += 1
                    results['documents'].append({
                        's3_key': s3_key,
                        'success': False,
                        'stage': 'text_extraction',
                        'error': extraction_result.get('error')
                    })
                    continue

                text = extraction_result['text']

                # Step 2: Extract entities (best effort)
                entity_result = self.extract_entities(text)

                # Step 3: Index in OpenSearch
                index_result = self.index_in_opensearch({
                    'text': text,
                    'metadata': {
                        's3_key': s3_key,
                        'file_type': file_type,
                        'bucket': event.get('bucket', self.data_bucket),
                        'size': event.get('size', 0),
                        'extraction_method': extraction_result.get('method'),
                        'confidence': extraction_result.get('confidence'),
                        'entities': entity_result.get('entities', [])[:10],  # Top 10 entities
                        'timestamp': datetime.utcnow().isoformat()
                    },
                    'doc_id': s3_key,
                    'index_name': 'documents'
                })

                # Step 4: Create graph relationships (best effort)
                graph_result = self.create_graph_relationships({
                    's3_key': s3_key,
                    'text': text[:1000],  # Summary
                    'entities': entity_result.get('entities', []),
                    'key_phrases': entity_result.get('key_phrases', [])
                })

                # Aggregate results
                success = index_result.get('success', False)

                if success:
                    results['successful'] += 1
                else:
                    results['failed'] += 1

                results['documents'].append({
                    's3_key': s3_key,
                    'success': success,
                    'extraction': extraction_result,
                    'entities': entity_result,
                    'opensearch': index_result,
                    'graph': graph_result
                })

            except Exception as e:
                logger.error(f"Error processing {s3_key}: {e}")
                results['failed'] += 1
                results['documents'].append({
                    's3_key': s3_key,
                    'success': False,
                    'error': str(e)
                })

        return results


def lambda_handler(event, context):
    """Lambda handler for document orchestration"""
    logger.info(f"Received orchestration request: {json.dumps(event, default=str)}")

    try:
        orchestrator = DocumentOrchestrator()

        # Parse batch plan from Step Functions input
        if 'batch_plan' in event:
            batch_plan = event['batch_plan']
            events_to_process = []

            # Extract events from all groups
            for file_type, events in batch_plan.get('groups', {}).items():
                events_to_process.extend(events)

        elif 'events' in event:
            events_to_process = event['events']

        elif 'Records' in event:
            # Direct S3 events
            events_to_process = event['Records']

        else:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'success': False,
                    'error': 'Invalid input format. Expected batch_plan, events, or Records.'
                })
            }

        # Process batch
        results = orchestrator.process_document_batch(events_to_process)

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': True,
                'results': results,
                'timestamp': datetime.utcnow().isoformat()
            })
        }

    except Exception as e:
        logger.error(f"Error in document orchestrator: {e}", exc_info=True)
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
