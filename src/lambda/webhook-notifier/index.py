# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Webhook Notifier Lambda
Sends HTTP POST notifications to callback URLs when executions complete
"""
import json
import boto3
import os
import logging
from typing import Dict, Any
import urllib3
from datetime import datetime
from decimal import Decimal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

http = urllib3.PoolManager()
dynamodb = boto3.resource('dynamodb')
executions_table = dynamodb.Table(os.environ.get('EXECUTIONS_TABLE', 'agent-executions'))


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder for DynamoDB Decimal types"""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super(DecimalEncoder, self).default(obj)


def send_webhook_notification(execution_id: str, callback_url: str) -> bool:
    """Send webhook notification to callback URL"""
    try:
        logger.info(f"Sending webhook notification for execution {execution_id} to {callback_url}")

        # Get execution details
        response = executions_table.get_item(
            Key={'execution_id': execution_id}
        )

        if 'Item' not in response:
            logger.error(f"Execution {execution_id} not found in DynamoDB")
            return False

        item = response['Item']

        # Prepare webhook payload
        payload = {
            'event_type': 'execution_completed',
            'execution_id': execution_id,
            'status': item.get('status', 'UNKNOWN'),
            'query': item.get('query', ''),
            'result': item.get('result'),
            'created_at': item.get('created_at', ''),
            'completed_at': item.get('completed_at', ''),
            'duration_seconds': float(item.get('duration_seconds', 0)) if item.get('duration_seconds') else None,
            'error': item.get('error'),
            'timestamp': datetime.utcnow().isoformat()
        }

        # Send HTTP POST request
        encoded_data = json.dumps(payload, cls=DecimalEncoder).encode('utf-8')

        response = http.request(
            'POST',
            callback_url,
            body=encoded_data,
            headers={
                'Content-Type': 'application/json',
                'User-Agent': 'SemanticLayerWebhook/1.0'
            },
            timeout=30.0,
            retries=3
        )

        if response.status >= 200 and response.status < 300:
            logger.info(f"Webhook notification sent successfully. Status: {response.status}")
            return True
        else:
            logger.warning(f"Webhook notification failed. Status: {response.status}, Response: {response.data.decode('utf-8')}")
            return False

    except Exception as e:
        logger.error(f"Error sending webhook notification: {e}", exc_info=True)
        return False


def lambda_handler(event, context):
    """Lambda handler triggered by EventBridge on execution completion"""
    try:
        logger.info(f"Received event: {json.dumps(event)}")

        # Parse event - can be triggered by EventBridge or DynamoDB Streams
        if 'detail' in event:
            # EventBridge event
            detail = event['detail']
            execution_id = detail.get('execution_id')
            callback_url = detail.get('callback_url')
        elif 'Records' in event:
            # DynamoDB Streams event
            for record in event['Records']:
                if record['eventName'] in ['INSERT', 'MODIFY']:
                    new_image = record['dynamodb'].get('NewImage', {})
                    status = new_image.get('status', {}).get('S', '')

                    if status in ['COMPLETED', 'FAILED']:
                        execution_id = new_image.get('execution_id', {}).get('S')
                        callback_url = new_image.get('callback_url', {}).get('S')

                        if execution_id and callback_url:
                            send_webhook_notification(execution_id, callback_url)

            return {
                'statusCode': 200,
                'body': json.dumps({'success': True})
            }
        else:
            # Direct invocation with parameters
            body = json.loads(event.get('body', '{}')) if isinstance(event.get('body'), str) else event.get('body', {})
            execution_id = body.get('execution_id')
            callback_url = body.get('callback_url')

        if not execution_id or not callback_url:
            logger.error("Missing execution_id or callback_url")
            return {
                'statusCode': 400,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'success': False,
                    'error': 'execution_id and callback_url are required'
                })
            }

        # Send webhook notification
        success = send_webhook_notification(execution_id, callback_url)

        return {
            'statusCode': 200 if success else 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': success,
                'execution_id': execution_id,
                'callback_url': callback_url,
                'timestamp': datetime.utcnow().isoformat()
            })
        }

    except Exception as e:
        logger.error(f"Error in webhook handler: {e}", exc_info=True)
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
