# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Schema Approval API Lambda

Provides REST API endpoints for managing schema change proposals.
Handles approval workflow for destructive schema changes.
"""

import json
import os
import boto3
from datetime import datetime, timezone
from typing import Dict, List, Any
import uuid

# AWS clients
dynamodb = boto3.resource('dynamodb')
events = boto3.client('events')
s3 = boto3.client('s3')
lambda_client = boto3.client('lambda')

# Environment variables
PROPOSALS_TABLE = os.environ['PROPOSALS_TABLE']
VERSIONS_TABLE = os.environ['VERSIONS_TABLE']
AUDIT_LOG_TABLE = os.environ['AUDIT_LOG_TABLE']
SNAPSHOTS_BUCKET = os.environ['SNAPSHOTS_BUCKET']
EVENT_BUS_NAME = os.environ.get('EVENT_BUS_NAME', 'default')
ROLLBACK_LAMBDA_ARN = os.environ.get('ROLLBACK_LAMBDA_ARN', '')

# DynamoDB tables
proposals_table = dynamodb.Table(PROPOSALS_TABLE)
versions_table = dynamodb.Table(VERSIONS_TABLE)
audit_log_table = dynamodb.Table(AUDIT_LOG_TABLE)


def lambda_handler(event, context):
    """
    Main handler for approval API
    Routes requests based on HTTP method and path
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
    
    print(f"Received event: {json.dumps(event)}")

    try:
        http_method = event.get('httpMethod', '')
        path = event.get('path', '')
        path_parameters = event.get('pathParameters', {}) or {}
        query_parameters = event.get('queryStringParameters', {}) or {}
        body = {}

        if event.get('body'):
            try:
                body = json.loads(event['body'])
            except:
                pass

        # Route based on HTTP method and path
        if http_method == 'GET' and '/proposals' in path and not path_parameters.get('id'):
            # GET /v3/schema/proposals - List proposals
            status_filter = query_parameters.get('status', 'pending')
            limit = int(query_parameters.get('limit', '50'))
            response = list_proposals(status_filter, limit)

        elif http_method == 'GET' and '/proposals/' in path and path_parameters.get('id'):
            # GET /v3/schema/proposals/{id} - Get proposal details
            proposal_id = path_parameters['id']
            response = get_proposal_details(proposal_id)

        elif http_method == 'POST' and '/approve' in path and path_parameters.get('id'):
            # POST /v3/schema/proposals/{id}/approve - Approve proposal
            proposal_id = path_parameters['id']
            notes = body.get('notes', '')
            approved_by = body.get('approved_by', 'api-user')
            response = approve_proposal(proposal_id, notes, approved_by)

        elif http_method == 'POST' and '/reject' in path and path_parameters.get('id'):
            # POST /v3/schema/proposals/{id}/reject - Reject proposal
            proposal_id = path_parameters['id']
            reason = body.get('reason', '')
            rejected_by = body.get('rejected_by', 'api-user')
            response = reject_proposal(proposal_id, reason, rejected_by)

        elif http_method == 'POST' and '/rollback/' in path and path_parameters.get('version'):
            # POST /v3/schema/rollback/{version} - Initiate rollback
            version_id = path_parameters['version']
            rollback_type = body.get('rollback_type', 'full')
            elements = body.get('elements', [])
            response = initiate_rollback(version_id, rollback_type, elements)

        elif http_method == 'GET' and '/versions' in path:
            # GET /v3/schema/versions - List schema versions
            limit = int(query_parameters.get('limit', '20'))
            response = list_schema_versions(limit)

        else:
            response = {
                'statusCode': 404,
                'body': json.dumps({'error': 'Endpoint not found'})
            }

        # Add CORS headers
        if 'headers' not in response:
            response['headers'] = {}

        response['headers'].update({
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key',
            'Access-Control-Allow-Methods': 'GET,POST,OPTIONS'
        })

        return response

    except Exception as e:
        print(f"Error handling request: {str(e)}")
        import traceback
        traceback.print_exc()

        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({'error': str(e)})
        }


def list_proposals(status_filter: str = 'pending', limit: int = 50) -> Dict[str, Any]:
    """
    List schema change proposals
    Can filter by status: pending, approved, rejected, all
    """
    try:
        if status_filter == 'all':
            # Scan all proposals
            response = proposals_table.scan(Limit=limit)
        else:
            # Query by status using GSI
            response = proposals_table.query(
                IndexName='status-index',
                KeyConditionExpression='#status = :status',
                ExpressionAttributeNames={'#status': 'status'},
                ExpressionAttributeValues={':status': status_filter},
                Limit=limit,
                ScanIndexForward=False  # Most recent first
            )

        proposals = response.get('Items', [])

        # Parse JSON fields
        for proposal in proposals:
            if 'details' in proposal and isinstance(proposal['details'], str):
                proposal['details'] = json.loads(proposal['details'])
            if 'impact_analysis' in proposal and isinstance(proposal['impact_analysis'], str):
                proposal['impact_analysis'] = json.loads(proposal['impact_analysis'])

        return {
            'statusCode': 200,
            'body': json.dumps({
                'proposals': proposals,
                'count': len(proposals),
                'status_filter': status_filter
            }, default=str)
        }

    except Exception as e:
        print(f"Error listing proposals: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def get_proposal_details(proposal_id: str) -> Dict[str, Any]:
    """
    Get detailed information about a specific proposal
    Includes impact analysis and related reports
    """
    try:
        # Query proposal from DynamoDB (table has composite key: proposal_id + created_at)
        response = proposals_table.query(
            KeyConditionExpression='proposal_id = :id',
            ExpressionAttributeValues={':id': proposal_id},
            Limit=1
        )

        items = response.get('Items', [])
        if not items:
            return {
                'statusCode': 404,
                'body': json.dumps({'error': f'Proposal {proposal_id} not found'})
            }

        proposal = items[0]

        # Parse JSON fields
        if 'details' in proposal and isinstance(proposal['details'], str):
            proposal['details'] = json.loads(proposal['details'])
        if 'impact_analysis' in proposal and isinstance(proposal['impact_analysis'], str):
            proposal['impact_analysis'] = json.loads(proposal['impact_analysis'])

        # Load impact report from S3 if available
        if 'report_s3_uri' in proposal:
            try:
                report = load_report_from_s3(proposal['report_s3_uri'])
                proposal['impact_report'] = report
            except Exception as e:
                print(f"Failed to load impact report: {e}")

        return {
            'statusCode': 200,
            'body': json.dumps(proposal, default=str)
        }

    except Exception as e:
        print(f"Error getting proposal details: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def approve_proposal(proposal_id: str, notes: str, approved_by: str) -> Dict[str, Any]:
    """
    Approve a schema change proposal
    Updates proposal status and publishes approval event
    """
    try:
        # Query current proposal (table has composite key: proposal_id + created_at)
        response = proposals_table.query(
            KeyConditionExpression='proposal_id = :id',
            ExpressionAttributeValues={':id': proposal_id},
            Limit=1
        )

        items = response.get('Items', [])
        if not items:
            return {
                'statusCode': 404,
                'body': json.dumps({'error': f'Proposal {proposal_id} not found'})
            }

        proposal = items[0]

        # Check if already processed
        if proposal.get('status') != 'pending':
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Proposal already processed',
                    'current_status': proposal.get('status')
                })
            }

        # Update proposal status
        timestamp = datetime.now(timezone.utc).isoformat()
        proposals_table.update_item(
            Key={'proposal_id': proposal_id, 'created_at': proposal['created_at']},
            UpdateExpression='SET #status = :status, approved_at = :timestamp, approved_by = :by, approval_notes = :notes',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':status': 'approved',
                ':timestamp': timestamp,
                ':by': approved_by,
                ':notes': notes
            }
        )

        # Parse change details
        change_details = json.loads(proposal.get('details', '{}')) if isinstance(proposal.get('details'), str) else proposal.get('details', {})

        # Publish approval event to trigger Neptune Schema Updater
        events.put_events(
            Entries=[
                {
                    'Source': 'approval-api',
                    'DetailType': 'schema.change.approved',
                    'Detail': json.dumps({
                        'proposal_id': proposal_id,
                        'change': change_details,
                        'approved_by': approved_by,
                        'approved_at': timestamp,
                        'notes': notes
                    }, default=str),
                    'EventBusName': EVENT_BUS_NAME
                }
            ]
        )

        # Log approval
        log_approval(proposal_id, approved_by, notes)

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Proposal approved successfully',
                'proposal_id': proposal_id,
                'approved_by': approved_by,
                'approved_at': timestamp
            })
        }

    except Exception as e:
        print(f"Error approving proposal: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def reject_proposal(proposal_id: str, reason: str, rejected_by: str) -> Dict[str, Any]:
    """
    Reject a schema change proposal
    Updates proposal status with rejection reason
    """
    try:
        # Query current proposal (table has composite key: proposal_id + created_at)
        response = proposals_table.query(
            KeyConditionExpression='proposal_id = :id',
            ExpressionAttributeValues={':id': proposal_id},
            Limit=1
        )

        items = response.get('Items', [])
        if not items:
            return {
                'statusCode': 404,
                'body': json.dumps({'error': f'Proposal {proposal_id} not found'})
            }

        proposal = items[0]

        # Check if already processed
        if proposal.get('status') != 'pending':
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Proposal already processed',
                    'current_status': proposal.get('status')
                })
            }

        # Update proposal status
        timestamp = datetime.now(timezone.utc).isoformat()
        proposals_table.update_item(
            Key={'proposal_id': proposal_id, 'created_at': proposal['created_at']},
            UpdateExpression='SET #status = :status, rejected_at = :timestamp, rejected_by = :by, rejection_reason = :reason',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':status': 'rejected',
                ':timestamp': timestamp,
                ':by': rejected_by,
                ':reason': reason
            }
        )

        # Log rejection
        log_rejection(proposal_id, rejected_by, reason)

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Proposal rejected',
                'proposal_id': proposal_id,
                'rejected_by': rejected_by,
                'rejected_at': timestamp,
                'reason': reason
            })
        }

    except Exception as e:
        print(f"Error rejecting proposal: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def initiate_rollback(version_id: str, rollback_type: str, elements: List[str]) -> Dict[str, Any]:
    """
    Initiate a rollback to a previous schema version
    Invokes the Rollback Manager Lambda
    """
    try:
        if not ROLLBACK_LAMBDA_ARN:
            return {
                'statusCode': 500,
                'body': json.dumps({'error': 'Rollback Lambda ARN not configured'})
            }

        # Invoke Rollback Manager Lambda
        payload = {
            'version_id': version_id,
            'rollback_type': rollback_type,
            'elements': elements
        }

        response = lambda_client.invoke(
            FunctionName=ROLLBACK_LAMBDA_ARN,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read())

        return {
            'statusCode': result.get('statusCode', 200),
            'body': result.get('body', '{}')
        }

    except Exception as e:
        print(f"Error initiating rollback: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def list_schema_versions(limit: int = 20) -> Dict[str, Any]:
    """
    List schema versions with rollback capability
    """
    try:
        response = versions_table.scan(Limit=limit)

        versions = response.get('Items', [])

        # Sort by timestamp descending
        versions.sort(key=lambda x: x.get('applied_at', ''), reverse=True)

        # Parse JSON fields
        for version in versions:
            if 'changes_applied' in version and isinstance(version['changes_applied'], str):
                version['changes_applied'] = json.loads(version['changes_applied'])

        return {
            'statusCode': 200,
            'body': json.dumps({
                'versions': versions,
                'count': len(versions)
            }, default=str)
        }

    except Exception as e:
        print(f"Error listing versions: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def load_report_from_s3(s3_uri: str) -> Dict[str, Any]:
    """Load impact report from S3"""
    if not s3_uri or not s3_uri.startswith('s3://'):
        raise ValueError(f"Invalid S3 URI: {s3_uri}")

    parts = s3_uri[5:].split('/', 1)
    bucket = parts[0]
    key = parts[1] if len(parts) > 1 else ''

    response = s3.get_object(Bucket=bucket, Key=key)
    report = json.loads(response['Body'].read().decode('utf-8'))
    return report


def log_approval(proposal_id: str, approved_by: str, notes: str):
    """Log approval to audit trail"""
    audit_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    audit_log_table.put_item(
        Item={
            'change_id': audit_id,
            'timestamp': timestamp,
            'operation': 'APPROVE_PROPOSAL',
            'change_details': json.dumps({
                'proposal_id': proposal_id,
                'approved_by': approved_by,
                'notes': notes
            }),
            'result': json.dumps({'status': 'approved'}),
            'applied_by': approved_by
        }
    )


def log_rejection(proposal_id: str, rejected_by: str, reason: str):
    """Log rejection to audit trail"""
    audit_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    audit_log_table.put_item(
        Item={
            'change_id': audit_id,
            'timestamp': timestamp,
            'operation': 'REJECT_PROPOSAL',
            'change_details': json.dumps({
                'proposal_id': proposal_id,
                'rejected_by': rejected_by,
                'reason': reason
            }),
            'result': json.dumps({'status': 'rejected'}),
            'applied_by': rejected_by
        }
    )
