# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Rollback Manager Lambda

Handles rollback of Neptune schema changes to a previous version.
Triggered manually via API or automatically on validation failures.
Restores schema state from S3 snapshots.
"""

import json
import os
import boto3
from datetime import datetime, timezone
from typing import Dict, List, Any
import uuid
from gremlin_python.driver import client, serializer

# AWS clients
dynamodb = boto3.resource('dynamodb')
s3 = boto3.client('s3')
sns = boto3.client('sns')

# Environment variables
VERSIONS_TABLE = os.environ['VERSIONS_TABLE']
AUDIT_LOG_TABLE = os.environ['AUDIT_LOG_TABLE']
SNAPSHOTS_BUCKET = os.environ['SNAPSHOTS_BUCKET']
NEPTUNE_ENDPOINT = os.environ['NEPTUNE_ENDPOINT']
SNS_TOPIC_ARN = os.environ['SNS_TOPIC_ARN']

# DynamoDB tables
versions_table = dynamodb.Table(VERSIONS_TABLE)
audit_log_table = dynamodb.Table(AUDIT_LOG_TABLE)


def lambda_handler(event, context):
    """
    Main handler for Neptune schema rollback
    Event format:
    {
        "version_id": "uuid",  # Version to rollback to
        "rollback_type": "full|partial",
        "elements": []  # Optional: specific elements for partial rollback
    }
    """
    print(f"Received rollback request: {json.dumps(event)}")

    try:
        # Extract rollback parameters
        if 'detail' in event:
            detail = event['detail']
            version_id = detail.get('version_id')
            rollback_type = detail.get('rollback_type', 'full')
            elements = detail.get('elements', [])
        else:
            version_id = event.get('version_id')
            rollback_type = event.get('rollback_type', 'full')
            elements = event.get('elements', [])

        if not version_id:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Missing version_id'})
            }

        # Load version snapshot from DynamoDB
        version_snapshot = load_version_snapshot(version_id)
        if not version_snapshot:
            return {
                'statusCode': 404,
                'body': json.dumps({'error': f'Version {version_id} not found'})
            }

        # Check if rollback is possible
        if not version_snapshot.get('can_rollback', False):
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'This version cannot be rolled back',
                    'reason': 'No snapshot available or version too old'
                })
            }

        # Load snapshot from S3
        snapshot_data = load_snapshot_from_s3(version_snapshot.get('snapshot_s3_uri'))

        # Perform rollback
        if rollback_type == 'partial':
            result = perform_partial_rollback(version_id, snapshot_data, elements)
        else:
            result = perform_full_rollback(version_id, snapshot_data)

        # Validate rollback succeeded
        validation_result = validate_rollback(snapshot_data)

        if not validation_result['valid']:
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Rollback validation failed',
                    'validation_errors': validation_result.get('errors', [])
                })
            }

        # Log rollback
        log_rollback(version_id, rollback_type, result)

        # Send success notification
        send_notification(
            f"Schema rollback completed successfully",
            f"Rolled back to version: {version_id}\\nType: {rollback_type}\\nRestored elements: {result.get('restored_count', 0)}"
        )

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Rollback completed successfully',
                'version_id': version_id,
                'rollback_type': rollback_type,
                'result': result
            }, default=str)
        }

    except Exception as e:
        print(f"Error during rollback: {str(e)}")
        import traceback
        traceback.print_exc()

        # Send error notification
        send_notification(
            f"Schema rollback failed",
            f"Error: {str(e)}",
            error=True
        )

        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def load_version_snapshot(version_id: str) -> Dict[str, Any]:
    """Load version snapshot metadata from DynamoDB"""
    try:
        response = versions_table.get_item(
            Key={'version_id': version_id}
        )
        return response.get('Item')
    except Exception as e:
        print(f"Error loading version snapshot: {e}")
        return None


def load_snapshot_from_s3(s3_uri: str) -> Dict[str, Any]:
    """Load snapshot data from S3"""
    # Parse S3 URI (format: s3://bucket/key)
    if not s3_uri or not s3_uri.startswith('s3://'):
        raise ValueError(f"Invalid S3 URI: {s3_uri}")

    parts = s3_uri[5:].split('/', 1)
    bucket = parts[0]
    key = parts[1] if len(parts) > 1 else ''

    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        snapshot_data = json.loads(response['Body'].read().decode('utf-8'))
        return snapshot_data
    except Exception as e:
        print(f"Error loading snapshot from S3: {e}")
        raise


def perform_full_rollback(version_id: str, snapshot_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Perform full rollback to the specified version
    Restores all vertices and edges to their state at snapshot time
    """
    neptune_client = get_neptune_client()

    try:
        restored_vertices = 0
        restored_edges = 0

        # Revert all vertices that were deprecated after this snapshot
        query = f"""
        g.V().has('status', 'deprecated').
        has('schema_version', gt('{version_id}')).
        property('status', 'active').
        property('restored_at', '{datetime.now(timezone.utc).isoformat()}').
        property('restored_from_version', '{version_id}').
        sideEffect(count()).
        count()
        """

        result = neptune_client.submit(query).all().result()
        restored_vertices = result[0] if result else 0

        print(f"Restored {restored_vertices} vertices")

        # Revert all edges that were deprecated after this snapshot
        edge_query = f"""
        g.E().has('status', 'deprecated').
        has('schema_version', gt('{version_id}')).
        property('status', 'active').
        property('restored_at', '{datetime.now(timezone.utc).isoformat()}').
        property('restored_from_version', '{version_id}').
        sideEffect(count()).
        count()
        """

        edge_result = neptune_client.submit(edge_query).all().result()
        restored_edges = edge_result[0] if edge_result else 0

        print(f"Restored {restored_edges} edges")

        # Remove deprecated property markers from vertices
        cleanup_query = """
        g.V().has('deprecated_properties').
        properties('deprecated_properties').drop().
        iterate()
        """
        neptune_client.submit(cleanup_query).all().result()

        return {
            'rollback_type': 'full',
            'restored_vertices': restored_vertices,
            'restored_edges': restored_edges,
            'restored_count': restored_vertices + restored_edges,
            'snapshot_version': version_id
        }

    finally:
        neptune_client.close()


def perform_partial_rollback(version_id: str, snapshot_data: Dict[str, Any],
                            elements: List[str]) -> Dict[str, Any]:
    """
    Perform partial rollback for specific elements only
    Elements is a list of vertex/edge IDs or labels
    """
    neptune_client = get_neptune_client()

    try:
        restored_count = 0

        for element in elements:
            # Try to restore by label first
            label_query = f"""
            g.V().hasLabel('{element}').
            has('status', 'deprecated').
            property('status', 'active').
            property('restored_at', '{datetime.now(timezone.utc).isoformat()}').
            property('restored_from_version', '{version_id}').
            count()
            """

            result = neptune_client.submit(label_query).all().result()
            count = result[0] if result else 0
            restored_count += count

            if count > 0:
                print(f"Restored {count} vertices with label {element}")
            else:
                # Try by ID if label didn't match
                id_query = f"""
                g.V('{element}').
                has('status', 'deprecated').
                property('status', 'active').
                property('restored_at', '{datetime.now(timezone.utc).isoformat()}').
                property('restored_from_version', '{version_id}').
                count()
                """

                id_result = neptune_client.submit(id_query).all().result()
                id_count = id_result[0] if id_result else 0
                restored_count += id_count

                if id_count > 0:
                    print(f"Restored vertex with ID {element}")

        return {
            'rollback_type': 'partial',
            'restored_count': restored_count,
            'elements_requested': len(elements),
            'snapshot_version': version_id
        }

    finally:
        neptune_client.close()


def validate_rollback(snapshot_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate that rollback completed successfully
    Check that graph state matches expected snapshot state
    """
    neptune_client = get_neptune_client()

    try:
        errors = []

        # Check that we can query the graph
        try:
            vertex_count = neptune_client.submit("g.V().count()").all().result()[0]
            edge_count = neptune_client.submit("g.E().count()").all().result()[0]

            print(f"Post-rollback graph state: {vertex_count} vertices, {edge_count} edges")
        except Exception as e:
            errors.append(f"Graph query failed after rollback: {str(e)}")
            return {'valid': False, 'errors': errors}

        # Check that expected labels exist
        expected_labels = snapshot_data.get('vertex_labels', [])
        if expected_labels:
            actual_labels_query = "g.V().label().dedup().fold()"
            actual_labels = neptune_client.submit(actual_labels_query).all().result()[0]

            missing_labels = set(expected_labels) - set(actual_labels)
            if missing_labels:
                errors.append(f"Missing expected vertex labels: {missing_labels}")

        if errors:
            return {
                'valid': False,
                'errors': errors,
                'vertex_count': vertex_count,
                'edge_count': edge_count
            }

        return {
            'valid': True,
            'vertex_count': vertex_count,
            'edge_count': edge_count
        }

    except Exception as e:
        return {
            'valid': False,
            'errors': [f"Validation exception: {str(e)}"]
        }

    finally:
        neptune_client.close()


def log_rollback(version_id: str, rollback_type: str, result: Dict[str, Any]):
    """Log rollback to audit trail"""
    rollback_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    audit_log_table.put_item(
        Item={
            'change_id': rollback_id,
            'timestamp': timestamp,
            'operation': 'ROLLBACK',
            'change_details': json.dumps({
                'rollback_type': rollback_type,
                'target_version': version_id
            }, default=str),
            'result': json.dumps(result, default=str),
            'schema_version': version_id,
            'affected_elements': result.get('restored_count', 0),
            'applied_by': 'rollback-manager'
        }
    )

    print(f"Logged rollback {rollback_id}")


def get_neptune_client():
    """Create Neptune Gremlin client"""
    endpoint = NEPTUNE_ENDPOINT.replace(':8182', '')

    return client.Client(
        f'wss://{endpoint}:8182/gremlin',
        'g',
        message_serializer=serializer.GraphSONSerializersV2d0()
    )


def send_notification(subject: str, message: str, error: bool = False):
    """Send SNS notification"""
    try:
        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"{'ERROR: ' if error else ''}{subject}",
            Message=message
        )
    except Exception as e:
        print(f"Failed to send notification: {e}")
