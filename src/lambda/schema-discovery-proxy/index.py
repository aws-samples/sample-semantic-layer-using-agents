# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Schema Discovery Proxy Lambda

This Lambda function acts as a lightweight proxy to the Schema Discovery Agent
running on Amazon Bedrock AgentCore Runtime. It provides:
- Caching of schema discovery results in DynamoDB
- Cache invalidation on schema changes
- Error handling and retries
- Response formatting for downstream consumers

Environment Variables:
- AGENT_RUNTIME_ARN: ARN of the Schema Discovery AgentCore Runtime
- CACHE_TABLE_NAME: DynamoDB table name for caching results
- CACHE_TTL_HOURS: Time-to-live for cache entries (default: 24)
- AWS_REGION: AWS region
"""

import boto3
import json
import os
import hashlib
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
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


def generate_cache_key(database_name: str, action: str) -> str:
    """
    Generate a cache key for the schema discovery request.

    Args:
        database_name: Name of the Glue Catalog database
        action: Action type (discover, generate_prompt, full_analysis)

    Returns:
        Cache key string
    """
    key_data = f"{database_name}:{action}"
    return hashlib.sha256(key_data.encode()).hexdigest()


def get_cached_result(cache_key: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve cached schema discovery result from DynamoDB.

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
    Store schema discovery result in DynamoDB cache.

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


def invoke_schema_discovery_agent(database_name: str, action: str) -> Dict[str, Any]:
    """
    Invoke the Schema Discovery Agent on AgentCore Runtime.

    Args:
        database_name: Name of the Glue Catalog database
        action: Action to perform

    Returns:
        Agent response
    """
    try:
        payload = {
            'database_name': database_name,
            'action': action
        }

        logger.info(f"Invoking Schema Discovery Agent for database: {database_name}, action: {action}")

        response = agentcore_client.invoke_agent(
            agentId=AGENT_RUNTIME_ARN.split('/')[-1],  # Extract agent ID from ARN
            agentAliasId='PROD',
            inputText=json.dumps(payload),
            sessionId=f"schema-discovery-{database_name}"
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
        logger.error(f"Error invoking Schema Discovery Agent: {e}")
        raise


def invalidate_cache(database_name: str):
    """
    Invalidate all cache entries for a specific database.

    This is called when a schema change is detected.

    Args:
        database_name: Database name to invalidate cache for
    """
    try:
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

    except Exception as e:
        logger.error(f"Error invalidating cache: {e}")
        # Don't fail the request if cache invalidation fails


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for Schema Discovery Proxy.

    Expected event:
    {
        "database_name": "catalog-database-name",
        "action": "discover" | "generate_prompt" | "full_analysis",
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
        action = body.get('action', 'full_analysis')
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

        # Generate cache key
        cache_key = generate_cache_key(database_name, action)

        # Handle cache invalidation request
        if force_invalidate:
            invalidate_cache(database_name)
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
        agent_result = invoke_schema_discovery_agent(database_name, action)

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
        logger.error(f"Error in Schema Discovery Proxy: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({
                'status': 'error',
                'message': f'Failed to discover schema: {str(e)}'
            })
        }
