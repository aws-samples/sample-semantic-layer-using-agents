# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Entity Resolution Proxy Lambda

This Lambda function acts as a lightweight proxy to the Entity Resolution Agent
running on Amazon Bedrock AgentCore Runtime. It provides:
- Caching of entity resolution results in DynamoDB
- Cache invalidation on schema or data changes
- Error handling and retries
- Response formatting for downstream consumers

Environment Variables:
- AGENT_RUNTIME_ARN: ARN of the Entity Resolution AgentCore Runtime
- CACHE_TABLE_NAME: DynamoDB table name for caching results
- CACHE_TTL_HOURS: Time-to-live for cache entries (default: 24)
- AWS_REGION: AWS region
"""

import boto3
import json
import os
import hashlib
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
import logging

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
dynamodb = boto3.resource('dynamodb')
agentcore_client = boto3.client('bedrock-agentcore-runtime')

# Environment variables
AGENT_RUNTIME_ARN = os.environ['AGENT_RUNTIME_ARN']
CACHE_TABLE_NAME = os.environ['CACHE_TABLE_NAME']
CACHE_TTL_HOURS = int(os.environ.get('CACHE_TTL_HOURS', '24'))

# DynamoDB table
cache_table = dynamodb.Table(CACHE_TABLE_NAME)


def generate_cache_key(entity_mentions: List[Dict], confidence_threshold: float) -> str:
    """
    Generate a cache key for the entity resolution request.

    Args:
        entity_mentions: List of entity mentions to resolve
        confidence_threshold: Confidence threshold for resolution

    Returns:
        Cache key string
    """
    # Create a deterministic key from mentions (sorted by type and text)
    sorted_mentions = sorted(entity_mentions, key=lambda x: f"{x.get('type', '')}:{x.get('text', '')}")
    key_data = f"{json.dumps(sorted_mentions)}:{confidence_threshold}"
    return hashlib.sha256(key_data.encode()).hexdigest()


def get_cached_result(cache_key: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve cached entity resolution result from DynamoDB.

    Args:
        cache_key: Cache key to look up

    Returns:
        Cached result or None if not found or expired
    """
    try:
        response = cache_table.get_item(Key={'cache_key': cache_key})

        if 'Item' not in response:
            logger.info(f"Cache miss for key: {cache_key}")
            return None

        item = response['Item']

        # Check if cache is expired
        expiry_time = datetime.fromisoformat(item['expiry_time'])
        if datetime.utcnow() > expiry_time:
            logger.info(f"Cache expired for key: {cache_key}")
            return None

        logger.info(f"Cache hit for key: {cache_key}")
        return json.loads(item['result'])

    except Exception as e:
        logger.error(f"Error retrieving from cache: {e}")
        return None


def cache_result(cache_key: str, result: Dict[str, Any], database_name: str):
    """
    Store entity resolution result in DynamoDB cache.

    Args:
        cache_key: Cache key
        result: Result to cache
        database_name: Database name for metadata
    """
    try:
        expiry_time = datetime.utcnow() + timedelta(hours=CACHE_TTL_HOURS)

        cache_table.put_item(
            Item={
                'cache_key': cache_key,
                'database_name': database_name,
                'result': json.dumps(result),
                'created_at': datetime.utcnow().isoformat(),
                'expiry_time': expiry_time.isoformat(),
                'ttl': int(expiry_time.timestamp())  # For DynamoDB TTL
            }
        )

        logger.info(f"Cached result for key: {cache_key}")

    except Exception as e:
        logger.error(f"Error caching result: {e}")
        # Don't fail the request if caching fails


def invoke_entity_resolution_agent(database_name: str, data_bucket: str,
                                   entity_mentions: List[Dict],
                                   confidence_threshold: float) -> Dict[str, Any]:
    """
    Invoke the Entity Resolution Agent on AgentCore Runtime.

    Args:
        database_name: Name of the Glue Catalog database
        data_bucket: S3 bucket containing unstructured data
        entity_mentions: List of entity mentions to resolve
        confidence_threshold: Confidence threshold for automatic resolution

    Returns:
        Agent response
    """
    try:
        payload = {
            'database_name': database_name,
            'data_bucket': data_bucket,
            'entity_mentions': entity_mentions,
            'confidence_threshold': confidence_threshold
        }

        logger.info(f"Invoking Entity Resolution Agent for {len(entity_mentions)} mentions")

        response = agentcore_client.invoke_agent(
            agentId=AGENT_RUNTIME_ARN.split('/')[-1],  # Extract agent ID from ARN
            agentAliasId='PROD',
            inputText=json.dumps(payload),
            sessionId=f"entity-resolution-{database_name}"
        )

        # Parse the agent response
        # AgentCore returns a streaming response, accumulate it
        result_text = ""
        for event in response.get('completion', []):
            if 'chunk' in event:
                chunk = event['chunk']
                if 'bytes' in chunk:
                    result_text += chunk['bytes'].decode('utf-8')

        if not result_text:
            raise Exception("Empty response from agent")

        result = json.loads(result_text)
        return result

    except Exception as e:
        logger.error(f"Error invoking Entity Resolution Agent: {e}")
        raise


def invalidate_cache(database_name: str = None):
    """
    Invalidate cache entries for a specific database.

    This is called when a schema change or data change is detected.

    Args:
        database_name: Database name to invalidate cache for (optional)
    """
    try:
        if database_name:
            # Query all cache entries for this database
            response = cache_table.query(
                IndexName='DatabaseNameIndex',  # Assumes GSI exists
                KeyConditionExpression='database_name = :db_name',
                ExpressionAttributeValues={':db_name': database_name}
            )

            # Delete all matching cache entries
            for item in response.get('Items', []):
                cache_table.delete_item(Key={'cache_key': item['cache_key']})
                logger.info(f"Invalidated cache for key: {item['cache_key']}")

            logger.info(f"Invalidated {len(response.get('Items', []))} cache entries for database: {database_name}")
        else:
            logger.warning("No database_name provided for cache invalidation")

    except Exception as e:
        logger.error(f"Error invalidating cache: {e}")
        # Don't fail the request if cache invalidation fails


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for Entity Resolution Proxy.

    Expected event:
    {
        "database_name": "catalog-database-name",
        "data_bucket": "your-data-bucket",
        "entity_mentions": [
            {"type": "Product", "text": "Chai", "source": "doc_123"},
            {"type": "Customer", "text": "Alfred's Futterkiste", "source": "doc_456"}
        ],
        "confidence_threshold": 0.7,
        "invalidate_cache": false  # Optional: force cache invalidation
    }

    Returns:
    {
        "statusCode": 200,
        "body": {
            "status": "success",
            "database": "...",
            "result": {...},
            "cached": true/false
        }
    }
    """
    try:
        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        database_name = body.get('database_name')
        data_bucket = body.get('data_bucket')
        entity_mentions = body.get('entity_mentions', [])
        confidence_threshold = body.get('confidence_threshold', 0.7)
        force_invalidate = body.get('invalidate_cache', False)

        # Validate input
        if not database_name:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'status': 'error',
                    'message': 'database_name is required'
                })
            }

        if not data_bucket:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'status': 'error',
                    'message': 'data_bucket is required'
                })
            }

        if not entity_mentions:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'status': 'error',
                    'message': 'entity_mentions is required and must not be empty'
                })
            }

        # Generate cache key
        cache_key = generate_cache_key(entity_mentions, confidence_threshold)

        # Handle cache invalidation request
        if force_invalidate:
            invalidate_cache(database_name=database_name)
            logger.info(f"Cache invalidated for database: {database_name}")

        # Check cache
        cached_result = get_cached_result(cache_key) if not force_invalidate else None

        if cached_result:
            return {
                'statusCode': 200,
                'body': json.dumps({
                    'status': 'success',
                    'database': database_name,
                    'result': cached_result,
                    'cached': True,
                    'cache_key': cache_key
                })
            }

        # Cache miss - invoke agent
        logger.info(f"Cache miss - invoking agent for database: {database_name}")
        agent_result = invoke_entity_resolution_agent(
            database_name, data_bucket, entity_mentions, confidence_threshold
        )

        # Cache the result
        cache_result(cache_key, agent_result, database_name)

        return {
            'statusCode': 200,
            'body': json.dumps({
                'status': 'success',
                'database': database_name,
                'result': agent_result,
                'cached': False,
                'cache_key': cache_key
            })
        }

    except Exception as e:
        logger.error(f"Error in Entity Resolution Proxy: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({
                'status': 'error',
                'message': f'Failed to resolve entities: {str(e)}'
            })
        }
