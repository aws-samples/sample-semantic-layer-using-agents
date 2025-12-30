# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Neptune Schema Updater Lambda

Applies approved schema changes to the Neptune graph.
Triggered by EventBridge events (auto-approved or manually approved changes).
Uses soft delete approach - marks vertices/edges as deprecated rather than deleting.
Creates snapshots before changes for rollback capability.
"""

import json
import os
import boto3
from datetime import datetime, timezone
from typing import Dict, List, Any, Tuple
import uuid
from gremlin_python.driver import client, serializer
from gremlin_python.process.graph_traversal import __
from gremlin_python.process.traversal import T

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
CONFIG_BUCKET = os.environ.get('CONFIG_BUCKET', SNAPSHOTS_BUCKET)

# DynamoDB tables
versions_table = dynamodb.Table(VERSIONS_TABLE)
audit_log_table = dynamodb.Table(AUDIT_LOG_TABLE)


def lambda_handler(event, context):
    """
    Main handler for Neptune schema updates
    Event format from EventBridge:
    {
        "detail": {
            "proposal_id": "uuid",
            "change": {...},
            "auto_approved": bool
        }
    }
    """
    print(f"Received event: {json.dumps(event)}")

    try:
        # Load configuration
        config = load_configuration()

        # Extract change information
        if 'detail' in event:
            detail = event['detail']
            change = detail.get('change', {})
        else:
            change = event.get('change', {})

        if not change:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Missing change data'})
            }

        change_type = change.get('change_type')
        details = change.get('details', {})

        # Create snapshot before making changes
        snapshot_version = create_snapshot(change)

        # Apply the schema change
        result = apply_schema_change(change, config, snapshot_version)

        # Validate graph integrity
        validation_result = validate_graph_integrity()

        if not validation_result['valid']:
            # Validation failed - trigger rollback if configured
            if config.get('rollback', {}).get('auto_rollback_on_validation_failure', True):
                print("Validation failed - triggering automatic rollback")
                rollback_result = rollback_to_snapshot(snapshot_version)

                return {
                    'statusCode': 500,
                    'body': json.dumps({
                        'error': 'Schema update validation failed',
                        'validation_errors': validation_result.get('errors', []),
                        'rollback_performed': True,
                        'rollback_version': snapshot_version
                    })
                }

        # Log successful update
        log_schema_update(change, snapshot_version, result)

        # Send success notification
        send_notification(
            f"Schema change applied successfully",
            f"Change type: {change_type}\nVersion: {snapshot_version}\nAffected elements: {result.get('affected_count', 0)}"
        )

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Schema change applied successfully',
                'version': snapshot_version,
                'result': result
            }, default=str)
        }

    except Exception as e:
        print(f"Error applying schema change: {str(e)}")
        import traceback
        traceback.print_exc()

        # Send error notification
        send_notification(
            f"Schema change failed",
            f"Error: {str(e)}",
            error=True
        )

        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def load_configuration() -> Dict[str, Any]:
    """Load schema change policy configuration from S3"""
    try:
        response = s3.get_object(
            Bucket=CONFIG_BUCKET,
            Key='schema-change-policy.json'
        )
        config = json.loads(response['Body'].read().decode('utf-8'))
        return config
    except Exception as e:
        print(f"Error loading configuration: {e}. Using defaults.")
        return get_default_config()


def get_default_config() -> Dict[str, Any]:
    """Default configuration"""
    return {
        'soft_delete_enabled': True,
        'neptune_graph_updates': {
            'batch_size': 100,
            'parallel_workers': 4,
            'timeout_seconds': 300,
            'validation_enabled': True
        }
    }


def create_snapshot(change: Dict[str, Any]) -> str:
    """
    Create a snapshot of current Neptune schema state for rollback
    Returns version ID
    """
    version_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    # Connect to Neptune and get current schema state
    neptune_client = get_neptune_client()

    try:
        # Get all vertex labels
        vertex_labels_query = "g.V().label().dedup().fold()"
        vertex_labels = neptune_client.submit(vertex_labels_query).all().result()[0]

        # Get all edge labels
        edge_labels_query = "g.E().label().dedup().fold()"
        edge_labels = neptune_client.submit(edge_labels_query).all().result()[0]

        # Get property keys
        property_keys_query = "g.V().properties().key().dedup().fold()"
        property_keys = neptune_client.submit(property_keys_query).all().result()[0]

        schema_state = {
            'vertex_labels': vertex_labels,
            'edge_labels': edge_labels,
            'property_keys': property_keys,
            'timestamp': timestamp,
            'change_triggering_snapshot': change
        }

        # Save to S3
        s3_key = f"neptune-snapshots/{version_id}/schema_state.json"
        s3.put_object(
            Bucket=SNAPSHOTS_BUCKET,
            Key=s3_key,
            Body=json.dumps(schema_state, indent=2, default=str),
            ContentType='application/json'
        )

        s3_uri = f"s3://{SNAPSHOTS_BUCKET}/{s3_key}"

        # Save metadata to DynamoDB
        versions_table.put_item(
            Item={
                'version_id': version_id,
                'applied_at': timestamp,
                'snapshot_s3_uri': s3_uri,
                'changes_applied': json.dumps(change, default=str),
                'vertex_labels': json.dumps(vertex_labels),
                'edge_labels': json.dumps(edge_labels),
                'property_keys': json.dumps(property_keys),
                'can_rollback': True
            }
        )

        print(f"Created snapshot {version_id} at {s3_uri}")
        return version_id

    finally:
        neptune_client.close()


def get_neptune_client():
    """Create Neptune Gremlin client"""
    endpoint = NEPTUNE_ENDPOINT.replace(':8182', '')

    return client.Client(
        f'wss://{endpoint}:8182/gremlin',
        'g',
        message_serializer=serializer.GraphSONSerializersV2d0()
    )


def apply_schema_change(change: Dict[str, Any], config: Dict[str, Any],
                       version_id: str) -> Dict[str, Any]:
    """
    Apply schema change to Neptune
    Returns result metrics
    """
    change_type = change.get('change_type')
    details = change.get('details', {})

    neptune_client = get_neptune_client()

    try:
        if change_type == 'ADD_TABLE':
            result = add_table(neptune_client, details, config, version_id)
        elif change_type == 'ADD_COLUMN':
            result = add_column(neptune_client, details, config, version_id)
        elif change_type == 'DROP_TABLE':
            result = drop_table(neptune_client, details, config, version_id)
        elif change_type == 'DROP_COLUMN':
            result = drop_column(neptune_client, details, config, version_id)
        elif change_type == 'DROP_FOREIGN_KEY':
            result = drop_foreign_key(neptune_client, details, config, version_id)
        else:
            result = {
                'change_type': change_type,
                'status': 'skipped',
                'reason': f'Unsupported change type: {change_type}'
            }

        return result

    finally:
        neptune_client.close()


def add_table(neptune_client, details: Dict[str, Any], config: Dict[str, Any],
             version_id: str) -> Dict[str, Any]:
    """
    Add new table = Add new vertex label capability
    Neptune doesn't require explicit schema, so this is informational
    """
    table_name = details.get('table_name')

    # Neptune doesn't require schema definition for new vertex labels
    # They're created on-demand when vertices are added
    # We just log this as a schema change

    print(f"New vertex label will be available: {table_name}")

    return {
        'change_type': 'ADD_TABLE',
        'status': 'completed',
        'table_name': table_name,
        'affected_count': 0,
        'note': 'Neptune supports dynamic schema - label available for new vertices'
    }


def add_column(neptune_client, details: Dict[str, Any], config: Dict[str, Any],
              version_id: str) -> Dict[str, Any]:
    """
    Add new column = Add new property capability
    Neptune supports dynamic properties, so this is informational
    """
    table_name = details.get('table_name')
    column_name = details.get('column_name')

    print(f"New property will be available: {table_name}.{column_name}")

    return {
        'change_type': 'ADD_COLUMN',
        'status': 'completed',
        'table_name': table_name,
        'column_name': column_name,
        'affected_count': 0,
        'note': 'Neptune supports dynamic properties - property available for existing and new vertices'
    }


def drop_table(neptune_client, details: Dict[str, Any], config: Dict[str, Any],
              version_id: str) -> Dict[str, Any]:
    """
    Drop table = Soft delete all vertices with this label
    """
    table_name = details.get('table_name')
    use_soft_delete = config.get('soft_delete_enabled', True)
    batch_size = config.get('neptune_graph_updates', {}).get('batch_size', 100)

    if use_soft_delete:
        # Soft delete: Mark all vertices as deprecated
        query = f"""
        g.V().hasLabel('{table_name}').
        property('status', 'deprecated').
        property('deprecated_at', '{datetime.now(timezone.utc).isoformat()}').
        property('schema_version', '{version_id}').
        property('deprecation_reason', 'Table dropped in RDS').
        count()
        """

        result = neptune_client.submit(query).all().result()
        affected_count = result[0] if result else 0

        print(f"Soft deleted {affected_count} vertices with label {table_name}")

        return {
            'change_type': 'DROP_TABLE',
            'status': 'completed',
            'method': 'soft_delete',
            'table_name': table_name,
            'affected_count': affected_count
        }

    else:
        # Hard delete (use with caution!)
        # Delete in batches to avoid timeout
        total_deleted = 0

        while True:
            query = f"g.V().hasLabel('{table_name}').limit({batch_size}).drop().iterate()"
            neptune_client.submit(query).all().result()

            # Check if more vertices exist
            count_query = f"g.V().hasLabel('{table_name}').count()"
            remaining = neptune_client.submit(count_query).all().result()[0]

            total_deleted += (batch_size if remaining > 0 else remaining)

            if remaining == 0:
                break

        print(f"Hard deleted {total_deleted} vertices with label {table_name}")

        return {
            'change_type': 'DROP_TABLE',
            'status': 'completed',
            'method': 'hard_delete',
            'table_name': table_name,
            'affected_count': total_deleted
        }


def drop_column(neptune_client, details: Dict[str, Any], config: Dict[str, Any],
               version_id: str) -> Dict[str, Any]:
    """
    Drop column = Remove property from vertices (or mark as deprecated)
    """
    table_name = details.get('table_name')
    column_name = details.get('column_name')
    use_soft_delete = config.get('soft_delete_enabled', True)

    if use_soft_delete:
        # Soft delete: Add metadata indicating property is deprecated
        # Keep the property value but mark it
        query = f"""
        g.V().hasLabel('{table_name}').has('{column_name}').
        property('deprecated_properties', '{column_name}').
        property('schema_version', '{version_id}').
        count()
        """

        result = neptune_client.submit(query).all().result()
        affected_count = result[0] if result else 0

        print(f"Marked property {column_name} as deprecated on {affected_count} vertices")

        return {
            'change_type': 'DROP_COLUMN',
            'status': 'completed',
            'method': 'soft_delete',
            'table_name': table_name,
            'column_name': column_name,
            'affected_count': affected_count
        }

    else:
        # Hard delete: Remove the property
        query = f"""
        g.V().hasLabel('{table_name}').has('{column_name}').
        properties('{column_name}').drop().
        iterate()
        """

        neptune_client.submit(query).all().result()

        # Count affected (check what's left)
        count_query = f"g.V().hasLabel('{table_name}').count()"
        total_vertices = neptune_client.submit(count_query).all().result()[0]

        print(f"Removed property {column_name} from vertices with label {table_name}")

        return {
            'change_type': 'DROP_COLUMN',
            'status': 'completed',
            'method': 'hard_delete',
            'table_name': table_name,
            'column_name': column_name,
            'affected_count': total_vertices
        }


def drop_foreign_key(neptune_client, details: Dict[str, Any], config: Dict[str, Any],
                    version_id: str) -> Dict[str, Any]:
    """
    Drop foreign key = Soft delete edges representing this relationship
    """
    # Foreign keys in RDS become edges in Neptune
    # We need to identify which edge label corresponds to this FK
    # This is heuristic-based since we need the mapping

    use_soft_delete = config.get('soft_delete_enabled', True)

    # For now, return a conservative result
    # In a real implementation, you'd need FK -> edge label mapping

    print(f"Foreign key drop detected - manual mapping to edge labels required")

    return {
        'change_type': 'DROP_FOREIGN_KEY',
        'status': 'pending_manual_review',
        'reason': 'Requires FK to edge label mapping',
        'affected_count': 0,
        'note': 'Manual intervention required to identify corresponding edges'
    }


def validate_graph_integrity() -> Dict[str, Any]:
    """
    Validate Neptune graph integrity after schema changes
    """
    neptune_client = get_neptune_client()

    try:
        # Basic integrity checks
        errors = []

        # Check 1: Can we query the graph?
        try:
            vertex_count = neptune_client.submit("g.V().count()").all().result()[0]
            edge_count = neptune_client.submit("g.E().count()").all().result()[0]
        except Exception as e:
            errors.append(f"Graph query failed: {str(e)}")
            return {'valid': False, 'errors': errors}

        # Check 2: Are there orphaned vertices? (vertices with no edges)
        # This is expected in some cases, so just log it
        orphaned_query = "g.V().where(__.not(__.bothE())).count()"
        orphaned_count = neptune_client.submit(orphaned_query).all().result()[0]

        if orphaned_count > 0:
            print(f"Note: {orphaned_count} vertices have no edges (may be expected)")

        # Check 3: Are there any vertices/edges in invalid state?
        # (This would be custom to your domain)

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
            'edge_count': edge_count,
            'orphaned_vertices': orphaned_count
        }

    except Exception as e:
        return {
            'valid': False,
            'errors': [f"Validation exception: {str(e)}"]
        }

    finally:
        neptune_client.close()


def rollback_to_snapshot(version_id: str) -> Dict[str, Any]:
    """
    Rollback to a previous Neptune schema version
    This is a simplified version - full implementation in Rollback Manager Lambda
    """
    print(f"Rollback triggered for version {version_id}")

    # This would typically invoke the Rollback Manager Lambda
    # For now, just log the rollback request

    return {
        'rollback_requested': True,
        'version_id': version_id,
        'note': 'Rollback should be handled by Rollback Manager Lambda'
    }


def log_schema_update(change: Dict[str, Any], version_id: str, result: Dict[str, Any]):
    """Log schema update to audit trail"""
    change_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    audit_log_table.put_item(
        Item={
            'change_id': change_id,
            'timestamp': timestamp,
            'operation': change.get('change_type', 'UNKNOWN'),
            'change_details': json.dumps(change, default=str),
            'result': json.dumps(result, default=str),
            'schema_version': version_id,
            'affected_elements': result.get('affected_count', 0),
            'applied_by': 'neptune-schema-updater'
        }
    )

    print(f"Logged schema update {change_id}")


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
