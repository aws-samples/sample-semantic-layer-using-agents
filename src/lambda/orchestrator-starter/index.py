# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Orchestrator Starter Lambda
Initiates async execution via Step Functions
"""
import json
import boto3
import os
import logging
import uuid
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

stepfunctions = boto3.client('stepfunctions')
STATE_MACHINE_ARN = os.environ.get('STATE_MACHINE_ARN', '')


def lambda_handler(event, context):
    """Lambda handler to start async orchestration"""
    # Handle OPTIONS request for CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': ''
        }
    
    try:
        logger.info(f"Received event: {json.dumps(event)}")

        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        query = body.get('query', '')
        callback_url = body.get('callback_url')  # Optional

        if not query:
            return {
                'statusCode': 400,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'success': False,
                    'error': 'query parameter is required',
                    'timestamp': datetime.utcnow().isoformat()
                })
            }

        # Generate execution_id here so we can return it immediately
        # This will be used by Step Functions instead of generating its own
        execution_id = str(uuid.uuid4())

        logger.info(f"Generated execution_id: {execution_id}")

        # Create initial execution record in DynamoDB
        dynamodb = boto3.resource('dynamodb')
        executions_table = dynamodb.Table(os.environ.get('EXECUTIONS_TABLE', 'agent-executions'))
        
        executions_table.put_item(
            Item={
                'execution_id': execution_id,
                'status': 'RUNNING',
                'query': query,
                'callback_url': callback_url if callback_url else None,
                'progress': [],
                'created_at': datetime.utcnow().isoformat(),
                'updated_at': datetime.utcnow().isoformat(),
                'ttl': int(datetime.utcnow().timestamp() + 604800)  # 7 days TTL
            }
        )

        # Start Step Functions execution with the pre-generated execution_id
        execution_input = {
            'execution_id': execution_id,
            'query': query,
            'callback_url': callback_url
        }

        response = stepfunctions.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            input=json.dumps(execution_input)
        )

        execution_arn = response['executionArn']

        logger.info(f"Started Step Functions execution: {execution_arn}")
        logger.info(f"Using execution_id: {execution_id}")

        return {
            'statusCode': 202,  # Accepted
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps({
                'success': True,
                'message': 'Execution started',
                'execution_id': execution_id,
                'execution_arn': execution_arn,
                'query': query,
                'callback_url': callback_url,
                'status_endpoint': '/v3/orchestrate/status',
                'result_endpoint': '/v3/orchestrate/result',
                'timestamp': datetime.utcnow().isoformat()
            })
        }

    except Exception as e:
        logger.error(f"Error starting execution: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps({
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            })
        }
