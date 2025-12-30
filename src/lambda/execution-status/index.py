# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Execution Status Lambda
Handles polling for execution status and retrieving results
"""
import json
import boto3
import os
import logging
from typing import Dict, Any
from datetime import datetime
from decimal import Decimal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

dynamodb = boto3.resource('dynamodb')
executions_table = dynamodb.Table(os.environ.get('EXECUTIONS_TABLE', 'agent-executions'))


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder for DynamoDB Decimal types"""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super(DecimalEncoder, self).default(obj)


def get_execution_status(execution_id: str) -> Dict[str, Any]:
    """Get the current status of an execution"""
    try:
        logger.info(f"Getting status for execution: {execution_id}")

        response = executions_table.get_item(
            Key={'execution_id': execution_id}
        )

        if 'Item' not in response:
            return {
                'success': False,
                'error': 'Execution not found',
                'execution_id': execution_id
            }

        item = response['Item']

        # Return status with progress updates
        return {
            'success': True,
            'execution_id': execution_id,
            'status': item.get('status', 'UNKNOWN'),
            'query': item.get('query', ''),
            'progress': item.get('progress', []),
            'created_at': item.get('created_at', ''),
            'updated_at': item.get('updated_at', ''),
            'error': item.get('error'),
            'metadata': {
                'progress_count': len(item.get('progress', [])),
                'last_update': item.get('updated_at', '')
            }
        }

    except Exception as e:
        logger.error(f"Error getting execution status: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'execution_id': execution_id
        }


def get_execution_result(execution_id: str) -> Dict[str, Any]:
    """Get the final result of a completed execution"""
    try:
        logger.info(f"Getting result for execution: {execution_id}")

        response = executions_table.get_item(
            Key={'execution_id': execution_id}
        )

        if 'Item' not in response:
            return {
                'success': False,
                'error': 'Execution not found',
                'execution_id': execution_id
            }

        item = response['Item']
        status = item.get('status', 'UNKNOWN')

        if status == 'RUNNING':
            return {
                'success': False,
                'error': 'Execution still running. Use /status endpoint to check progress.',
                'execution_id': execution_id,
                'status': status
            }

        # Return complete result
        return {
            'success': True,
            'execution_id': execution_id,
            'status': status,
            'query': item.get('query', ''),
            'result': item.get('result'),
            'progress': item.get('progress', []),
            'created_at': item.get('created_at', ''),
            'completed_at': item.get('completed_at', ''),
            'duration_seconds': item.get('duration_seconds'),
            'error': item.get('error')
        }

    except Exception as e:
        logger.error(f"Error getting execution result: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'execution_id': execution_id
        }


def delete_execution(execution_id: str) -> Dict[str, Any]:
    """Delete/cancel an execution"""
    try:
        logger.info(f"Deleting execution: {execution_id}")

        # Check if exists
        response = executions_table.get_item(
            Key={'execution_id': execution_id}
        )

        if 'Item' not in response:
            return {
                'success': False,
                'error': 'Execution not found',
                'execution_id': execution_id
            }

        # Update status to CANCELLED
        executions_table.update_item(
            Key={'execution_id': execution_id},
            UpdateExpression='SET #status = :status, updated_at = :updated_at',
            ExpressionAttributeNames={
                '#status': 'status'
            },
            ExpressionAttributeValues={
                ':status': 'CANCELLED',
                ':updated_at': datetime.utcnow().isoformat()
            }
        )

        return {
            'success': True,
            'execution_id': execution_id,
            'message': 'Execution cancelled successfully'
        }

    except Exception as e:
        logger.error(f"Error deleting execution: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'execution_id': execution_id
        }


def lambda_handler(event, context):
    """Lambda handler for execution status/result queries"""
    # Handle OPTIONS request for CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,DELETE,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': ''
        }
    
    try:
        logger.info(f"Received event: {json.dumps(event)}")

        # Parse request
        http_method = event.get('httpMethod', 'GET')
        path = event.get('path', '')
        path_parameters = event.get('pathParameters', {})

        execution_id = path_parameters.get('execution_id')

        if not execution_id:
            return {
                'statusCode': 400,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*',
                    'Access-Control-Allow-Methods': 'GET,DELETE,OPTIONS',
                    'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
                },
                'body': json.dumps({
                    'success': False,
                    'error': 'execution_id is required'
                })
            }

        # Route based on path
        if '/status/' in path:
            result = get_execution_status(execution_id)
        elif '/result/' in path:
            result = get_execution_result(execution_id)
        elif http_method == 'DELETE':
            result = delete_execution(execution_id)
        else:
            result = {
                'success': False,
                'error': 'Invalid endpoint'
            }

        status_code = 200 if result.get('success') else 404

        return {
            'statusCode': status_code,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,DELETE,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps(result, cls=DecimalEncoder)
        }

    except Exception as e:
        logger.error(f"Error in handler: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,DELETE,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps({
                'success': False,
                'error': str(e)
            })
        }
