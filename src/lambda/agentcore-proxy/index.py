# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Generic proxy Lambda for AgentCore Runtime invocations
Forwards API Gateway requests to AgentCore Runtimes via bedrock-agentcore:InvokeAgentRuntime
"""
import json
import boto3
import os
import logging
import uuid
from typing import Dict, Any

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Bedrock AgentCore client
bedrock_agentcore = boto3.client('bedrock-agentcore')


def parse_streaming_response(response: Dict[str, Any]) -> Dict[str, Any]:
    """Parse streaming response from AgentCore Runtime"""
    try:
        result_text = ''

        # Check for 'response' key (AgentCore Runtime API response format)
        if 'response' in response:
            response_data = response['response']
            # The response field contains an EventStream iterator
            if hasattr(response_data, '__iter__') and not isinstance(response_data, (str, bytes)):
                for event in response_data:
                    # Event can be a dict, bytes, or string
                    if isinstance(event, dict):
                        if 'chunk' in event:
                            chunk_bytes = event['chunk'].get('bytes')
                            if chunk_bytes:
                                result_text += chunk_bytes.decode('utf-8')
                        elif 'bytes' in event:
                            result_text += event['bytes'].decode('utf-8')
                    elif isinstance(event, bytes):
                        result_text += event.decode('utf-8')
                    elif isinstance(event, str):
                        result_text += event
            elif isinstance(response_data, bytes):
                result_text = response_data.decode('utf-8')
            elif isinstance(response_data, str):
                result_text = response_data
        # Check for EventStream in response
        elif 'EventStream' in response:
            # Handle event stream
            for event in response['EventStream']:
                if 'chunk' in event:
                    chunk_bytes = event['chunk'].get('bytes')
                    if chunk_bytes:
                        result_text += chunk_bytes.decode('utf-8')
        elif 'completion' in response:
            # Legacy format - Handle event stream
            for event in response['completion']:
                if 'chunk' in event:
                    chunk = event['chunk']
                    if 'bytes' in chunk:
                        result_text += chunk['bytes'].decode('utf-8')
        # Check if response body is directly in the response
        elif 'body' in response:
            if isinstance(response['body'], bytes):
                result_text = response['body'].decode('utf-8')
            else:
                result_text = str(response['body'])

        # Try to parse as JSON
        if result_text:
            try:
                return json.loads(result_text)
            except json.JSONDecodeError:
                # If not JSON, return as-is
                return {'response': result_text}

        # If still no result, return the whole response for debugging
        logger.warning(f"Could not parse response format. Keys: {response.keys()}")
        return {'error': 'Empty or unrecognized response from runtime', 'debug_keys': list(response.keys())}

    except Exception as e:
        logger.error(f"Error parsing streaming response: {e}", exc_info=True)
        return {'error': str(e)}


def lambda_handler(event, context):
    """
    Proxy Lambda handler that forwards requests to AgentCore Runtime

    Environment Variables:
    - RUNTIME_ARN: ARN of the AgentCore Runtime to invoke
    """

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

    try:
        # Get Runtime ARN from environment
        runtime_arn = os.environ.get('RUNTIME_ARN')
        if not runtime_arn:
            logger.error("RUNTIME_ARN environment variable not set")
            return {
                'statusCode': 500,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'success': False,
                    'error': 'Runtime ARN not configured'
                })
            }

        # Parse request body
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        logger.info(f"Invoking Runtime {runtime_arn} with payload: {json.dumps(body)[:200]}")

        # Generate unique session ID for this invocation
        runtime_session_id = body.get('session_id', str(uuid.uuid4()))

        # Invoke AgentCore Runtime using correct API parameters
        response = bedrock_agentcore.invoke_agent_runtime(
            agentRuntimeArn=runtime_arn,
            runtimeSessionId=runtime_session_id,
            payload=json.dumps(body).encode('utf-8')
        )

        # Parse streaming response
        result = parse_streaming_response(response)

        logger.info(f"Runtime invocation completed successfully")

        # Return response
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps(result)
        }

    except Exception as e:
        logger.error(f"Error invoking AgentCore Runtime: {str(e)}", exc_info=True)

        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': False,
                'error': str(e)
            })
        }
