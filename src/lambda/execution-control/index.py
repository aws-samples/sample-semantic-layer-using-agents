# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Execution Control Lambda Function
Manages workflow execution locks to prevent concurrent runs
"""
import json
import boto3
import os
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from botocore.exceptions import ClientError
from decimal import Decimal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# JSON encoder to handle Decimal types from DynamoDB
class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super(DecimalEncoder, self).default(obj)

# Initialize AWS clients
dynamodb = boto3.resource('dynamodb')
stepfunctions = boto3.client('stepfunctions')

# Environment variables
LOCKS_TABLE_NAME = os.environ.get('LOCKS_TABLE_NAME', 'SemanticLayerExecutionLocks')


class ExecutionController:
    """Manages workflow execution locks in DynamoDB"""

    def __init__(self):
        self.table = dynamodb.Table(LOCKS_TABLE_NAME)
        self.lock_ttl_minutes = 60  # Locks expire after 1 hour

    def acquire_lock(self, workflow_name: str, execution_id: str, event_count: int = 0) -> Dict[str, Any]:
        """
        Attempt to acquire an execution lock for a workflow

        Args:
            workflow_name: Name of the workflow (e.g., 'data-processing')
            execution_id: Step Functions execution ARN
            event_count: Number of events in this batch

        Returns:
            Dict with success status and details
        """
        try:
            current_time = datetime.utcnow()
            ttl = int((current_time + timedelta(minutes=self.lock_ttl_minutes)).timestamp())

            # Check if there's an existing lock
            existing_lock = self._get_lock(workflow_name)

            if existing_lock:
                # Verify if the existing execution is still running
                is_running = self._is_execution_running(existing_lock['execution_id'])

                if is_running:
                    logger.info(f"Workflow {workflow_name} already running: {existing_lock['execution_id']}")
                    return {
                        'success': False,
                        'reason': 'workflow_already_running',
                        'existing_execution_id': existing_lock['execution_id'],
                        'start_time': existing_lock['start_time'],
                        'event_count': existing_lock.get('event_count', 0)
                    }
                else:
                    logger.info(f"Stale lock found for {workflow_name}, automatically clearing")
                    # Stale lock - execution is no longer running, delete it
                    try:
                        self.table.delete_item(Key={'workflow_name': workflow_name})
                        logger.info(f"Cleared stale lock for {workflow_name}")
                    except Exception as e:
                        logger.warning(f"Failed to clear stale lock: {e}")

            # Acquire the lock using conditional write
            try:
                self.table.put_item(
                    Item={
                        'workflow_name': workflow_name,
                        'execution_id': execution_id,
                        'start_time': current_time.isoformat(),
                        'status': 'RUNNING',
                        'event_count': event_count,
                        'ttl': ttl
                    },
                    ConditionExpression='attribute_not_exists(workflow_name) OR #status <> :running',
                    ExpressionAttributeNames={'#status': 'status'},
                    ExpressionAttributeValues={':running': 'RUNNING'}
                )

                logger.info(f"Successfully acquired lock for {workflow_name}: {execution_id}")
                return {
                    'success': True,
                    'workflow_name': workflow_name,
                    'execution_id': execution_id,
                    'start_time': current_time.isoformat(),
                    'event_count': event_count
                }

            except ClientError as e:
                if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
                    # Another execution acquired the lock just before us
                    logger.warning(f"Race condition: lock already acquired for {workflow_name}")
                    return {
                        'success': False,
                        'reason': 'lock_race_condition'
                    }
                raise

        except Exception as e:
            logger.error(f"Error acquiring lock: {e}")
            return {
                'success': False,
                'reason': 'error',
                'error': str(e)
            }

    def release_lock(self, workflow_name: str, execution_id: str, status: str = 'COMPLETED') -> Dict[str, Any]:
        """
        Release an execution lock

        Args:
            workflow_name: Name of the workflow
            execution_id: Step Functions execution ARN
            status: Final status (COMPLETED or FAILED)

        Returns:
            Dict with success status
        """
        try:
            completion_time = datetime.utcnow().isoformat()

            # Update the lock status
            self.table.update_item(
                Key={'workflow_name': workflow_name},
                UpdateExpression='SET #status = :status, completion_time = :completion_time',
                ConditionExpression='execution_id = :execution_id',
                ExpressionAttributeNames={'#status': 'status'},
                ExpressionAttributeValues={
                    ':status': status,
                    ':completion_time': completion_time,
                    ':execution_id': execution_id
                }
            )

            logger.info(f"Successfully released lock for {workflow_name}: {execution_id}")
            return {
                'success': True,
                'workflow_name': workflow_name,
                'execution_id': execution_id,
                'status': status,
                'completion_time': completion_time
            }

        except ClientError as e:
            if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
                logger.warning(f"Lock mismatch: current execution doesn't own the lock")
                return {
                    'success': False,
                    'reason': 'lock_not_owned'
                }
            logger.error(f"Error releasing lock: {e}")
            return {
                'success': False,
                'reason': 'error',
                'error': str(e)
            }
        except Exception as e:
            logger.error(f"Error releasing lock: {e}")
            return {
                'success': False,
                'reason': 'error',
                'error': str(e)
            }

    def check_lock(self, workflow_name: str) -> Dict[str, Any]:
        """
        Check if a workflow execution lock exists and auto-clear if stale

        Args:
            workflow_name: Name of the workflow

        Returns:
            Dict with lock status and details
        """
        try:
            lock = self._get_lock(workflow_name)

            if not lock:
                return {
                    'locked': False,
                    'workflow_name': workflow_name
                }

            # Check if the execution is still running
            is_running = self._is_execution_running(lock['execution_id'])
            
            # Auto-clear stale locks
            if not is_running and lock['status'] == 'RUNNING':
                logger.info(f"Auto-clearing stale lock for {workflow_name}")
                try:
                    self.table.delete_item(Key={'workflow_name': workflow_name})
                    return {
                        'locked': False,
                        'workflow_name': workflow_name,
                        'message': 'Stale lock cleared automatically'
                    }
                except Exception as e:
                    logger.warning(f"Failed to auto-clear stale lock: {e}")

            return {
                'locked': is_running,
                'workflow_name': workflow_name,
                'execution_id': lock['execution_id'],
                'start_time': lock['start_time'],
                'status': lock['status'],
                'event_count': lock.get('event_count', 0),
                'is_stale': not is_running and lock['status'] == 'RUNNING'
            }

        except Exception as e:
            logger.error(f"Error checking lock: {e}")
            return {
                'locked': False,
                'error': str(e)
            }

    def _get_lock(self, workflow_name: str) -> Optional[Dict[str, Any]]:
        """Get lock details from DynamoDB"""
        try:
            response = self.table.get_item(Key={'workflow_name': workflow_name})
            return response.get('Item')
        except Exception as e:
            logger.error(f"Error getting lock from DynamoDB: {e}")
            return None

    def _is_execution_running(self, execution_arn: str) -> bool:
        """Check if a Step Functions execution is still running"""
        try:
            response = stepfunctions.describe_execution(executionArn=execution_arn)
            status = response['status']
            return status == 'RUNNING'
        except ClientError as e:
            if e.response['Error']['Code'] == 'ExecutionDoesNotExist':
                logger.info(f"Execution no longer exists: {execution_arn}")
                return False
            logger.error(f"Error checking execution status: {e}")
            return False
        except Exception as e:
            logger.error(f"Error checking execution status: {e}")
            return False

    def get_execution_metrics(self, workflow_name: str) -> Dict[str, Any]:
        """Get execution metrics and history for a workflow"""
        try:
            # Query DynamoDB for historical executions
            # Note: This requires a GSI on status + completion_time
            response = self.table.query(
                KeyConditionExpression='workflow_name = :workflow_name',
                ExpressionAttributeValues={':workflow_name': workflow_name},
                ScanIndexForward=False,
                Limit=10
            )

            items = response.get('Items', [])

            # Calculate metrics
            total_executions = len(items)
            completed = sum(1 for item in items if item.get('status') == 'COMPLETED')
            failed = sum(1 for item in items if item.get('status') == 'FAILED')

            return {
                'workflow_name': workflow_name,
                'total_executions': total_executions,
                'completed': completed,
                'failed': failed,
                'recent_executions': items[:5]
            }

        except Exception as e:
            logger.error(f"Error getting execution metrics: {e}")
            return {
                'workflow_name': workflow_name,
                'error': str(e)
            }


def lambda_handler(event, context):
    """Lambda handler for execution control operations"""
    logger.info(f"Received execution control request: {json.dumps(event)}")

    try:
        controller = ExecutionController()

        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        operation = body.get('operation', 'check_lock')
        workflow_name = body.get('workflow_name', 'data-processing')

        # Route to appropriate operation
        if operation == 'acquire_lock':
            execution_id = body.get('execution_id', context.invoked_function_arn)
            event_count = body.get('event_count', 0)
            result = controller.acquire_lock(workflow_name, execution_id, event_count)

        elif operation == 'release_lock':
            execution_id = body.get('execution_id', context.invoked_function_arn)
            status = body.get('status', 'COMPLETED')
            result = controller.release_lock(workflow_name, execution_id, status)

        elif operation == 'check_lock':
            result = controller.check_lock(workflow_name)

        elif operation == 'get_metrics':
            result = controller.get_execution_metrics(workflow_name)

        else:
            result = {
                'success': False,
                'error': f'Unknown operation: {operation}',
                'available_operations': ['acquire_lock', 'release_lock', 'check_lock', 'get_metrics']
            }

        return {
            'statusCode': 200 if result.get('success', False) or 'locked' in result else 400,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps(result, cls=DecimalEncoder)
        }

    except Exception as e:
        logger.error(f"Error in execution control handler: {e}")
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
            }, cls=DecimalEncoder)
        }
