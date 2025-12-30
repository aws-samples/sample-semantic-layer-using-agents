# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Schema Change Detector Lambda

Triggered by AWS Glue Crawler completion events.
Compares current Glue Data Catalog state with previous snapshots stored in DynamoDB.
Classifies changes as ADDITIVE, DESTRUCTIVE, or AMBIGUOUS.
Creates proposals for destructive changes requiring approval.
Publishes events to EventBridge for downstream processing.
"""

import json
import os
import boto3
from datetime import datetime, timezone
from typing import Dict, List, Any, Tuple
import uuid
from difflib import SequenceMatcher
import Levenshtein  # python-Levenshtein for edit distance

# AWS clients
glue = boto3.client('glue')
dynamodb = boto3.resource('dynamodb')
s3 = boto3.client('s3')
sns = boto3.client('sns')
events = boto3.client('events')

# Environment variables
GLUE_SNAPSHOTS_TABLE = os.environ['GLUE_SNAPSHOTS_TABLE']
PROPOSALS_TABLE = os.environ['PROPOSALS_TABLE']
AUDIT_LOG_TABLE = os.environ['AUDIT_LOG_TABLE']
CONFIG_BUCKET = os.environ['CONFIG_BUCKET']
SNS_TOPIC_ARN = os.environ['SNS_TOPIC_ARN']
EVENT_BUS_NAME = os.environ.get('EVENT_BUS_NAME', 'default')

# DynamoDB tables
glue_snapshots_table = dynamodb.Table(GLUE_SNAPSHOTS_TABLE)
proposals_table = dynamodb.Table(PROPOSALS_TABLE)
audit_log_table = dynamodb.Table(AUDIT_LOG_TABLE)


def lambda_handler(event, context):
    """
    Main handler for Glue crawler completion events
    """
    print(f"Received event: {json.dumps(event)}")

    try:
        # Load configuration
        config = load_configuration()

        # Get current Glue catalog state
        current_catalog = get_glue_catalog_state()

        # Get previous snapshot
        previous_snapshot = get_latest_snapshot()

        if not previous_snapshot:
            # First run - create initial snapshot
            print("No previous snapshot found. Creating initial snapshot.")
            snapshot_id = save_snapshot(current_catalog)
            return {
                'statusCode': 200,
                'body': json.dumps({
                    'message': 'Initial snapshot created',
                    'snapshot_id': snapshot_id
                })
            }

        # Compare catalogs and detect changes
        changes = detect_changes(previous_snapshot['catalog_state'], current_catalog, config)

        if not changes:
            print("No schema changes detected")
            save_snapshot(current_catalog)
            return {
                'statusCode': 200,
                'body': json.dumps({'message': 'No changes detected'})
            }

        # Classify changes
        classified_changes = classify_changes(changes, config)

        # Process each change type
        results = {
            'additive': [],
            'destructive': [],
            'ambiguous': []
        }

        # Handle additive changes (auto-apply)
        if classified_changes['additive'] and config.get('auto_apply_additive', True):
            print(f"Processing {len(classified_changes['additive'])} additive changes")
            for change in classified_changes['additive']:
                result = process_additive_change(change, config)
                results['additive'].append(result)

        # Handle destructive changes (create proposals)
        if classified_changes['destructive']:
            print(f"Processing {len(classified_changes['destructive'])} destructive changes")
            for change in classified_changes['destructive']:
                proposal = create_change_proposal(change, 'DESTRUCTIVE', config)
                results['destructive'].append(proposal)

        # Handle ambiguous changes (create proposals with analysis)
        if classified_changes['ambiguous']:
            print(f"Processing {len(classified_changes['ambiguous'])} ambiguous changes")
            for change in classified_changes['ambiguous']:
                proposal = create_change_proposal(change, 'AMBIGUOUS', config)
                results['ambiguous'].append(proposal)

        # Save new snapshot
        snapshot_id = save_snapshot(current_catalog)

        # Send notifications
        send_notifications(classified_changes, config)

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Schema changes detected and processed',
                'snapshot_id': snapshot_id,
                'changes': {
                    'additive': len(results['additive']),
                    'destructive': len(results['destructive']),
                    'ambiguous': len(results['ambiguous'])
                },
                'results': results
            }, default=str)
        }

    except Exception as e:
        print(f"Error processing schema changes: {str(e)}")
        import traceback
        traceback.print_exc()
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
    """Default configuration if S3 file not found"""
    return {
        'auto_apply_additive': True,
        'auto_approve_threshold': {
            'max_affected_vertices': 10,
            'max_affected_edges': 50
        },
        'rename_detection': {
            'enabled': True,
            'levenshtein_threshold': 3,
            'similarity_threshold': 0.8
        },
        'require_approval_for': {
            'edge_deletions': True,
            'table_drops': True,
            'column_drops': False
        }
    }


def get_glue_catalog_state() -> Dict[str, Any]:
    """Get current state of Glue Data Catalog"""
    catalog_state = {
        'databases': {},
        'timestamp': datetime.now(timezone.utc).isoformat()
    }

    # Get all databases
    databases_response = glue.get_databases()
    databases = databases_response.get('DatabaseList', [])

    for database in databases:
        db_name = database['Name']
        catalog_state['databases'][db_name] = {
            'tables': {},
            'metadata': database
        }

        # Get all tables in this database
        tables_response = glue.get_tables(DatabaseName=db_name)
        tables = tables_response.get('TableList', [])

        for table in tables:
            table_name = table['Name']
            catalog_state['databases'][db_name]['tables'][table_name] = {
                'columns': {col['Name']: col for col in table.get('StorageDescriptor', {}).get('Columns', [])},
                'partition_keys': {pk['Name']: pk for pk in table.get('PartitionKeys', [])},
                'metadata': table
            }

    return catalog_state


def get_latest_snapshot() -> Dict[str, Any]:
    """Get the most recent Glue catalog snapshot from DynamoDB"""
    try:
        # Query all items and sort by timestamp in Python (since scan doesn't support sorting)
        response = glue_snapshots_table.scan()

        items = response.get('Items', [])
        if not items:
            return None

        # Sort by timestamp descending
        items.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        snapshot = items[0]

        # Load catalog state from S3
        s3_uri = snapshot.get('catalog_s3_uri')
        if s3_uri:
            # Parse S3 URI
            bucket, key = parse_s3_uri(s3_uri)
            response = s3.get_object(Bucket=bucket, Key=key)
            catalog_state = json.loads(response['Body'].read().decode('utf-8'))
            snapshot['catalog_state'] = catalog_state

        return snapshot
    except Exception as e:
        print(f"Error retrieving latest snapshot: {e}")
        return None


def parse_s3_uri(s3_uri: str) -> Tuple[str, str]:
    """Parse S3 URI into bucket and key"""
    # Remove s3:// prefix
    path = s3_uri.replace('s3://', '')
    parts = path.split('/', 1)
    return parts[0], parts[1]


def save_snapshot(catalog_state: Dict[str, Any]) -> str:
    """Save current catalog state to S3 and reference in DynamoDB"""
    snapshot_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    # Calculate counts
    tables_count = sum(len(db['tables']) for db in catalog_state.get('databases', {}).values())
    columns_count = sum(
        len(table['columns'])
        for db in catalog_state.get('databases', {}).values()
        for table in db['tables'].values()
    )

    # Save catalog state to S3
    s3_key = f"snapshots/{snapshot_id}/catalog_state.json"
    s3.put_object(
        Bucket=CONFIG_BUCKET,
        Key=s3_key,
        Body=json.dumps(catalog_state, default=str),
        ContentType='application/json'
    )

    s3_uri = f"s3://{CONFIG_BUCKET}/{s3_key}"

    # Save metadata to DynamoDB
    glue_snapshots_table.put_item(
        Item={
            'snapshot_id': snapshot_id,
            'timestamp': timestamp,
            'catalog_s3_uri': s3_uri,
            'tables_count': tables_count,
            'columns_count': columns_count
        }
    )

    print(f"Saved snapshot {snapshot_id} to {s3_uri} with {tables_count} tables, {columns_count} columns")
    return snapshot_id


def detect_changes(previous: Dict[str, Any], current: Dict[str, Any], config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Detect changes between previous and current catalog states
    Returns list of change objects
    """
    changes = []

    prev_databases = previous.get('databases', {})
    curr_databases = current.get('databases', {})

    # Detect new databases
    for db_name in curr_databases:
        if db_name not in prev_databases:
            changes.append({
                'change_type': 'ADD_DATABASE',
                'database': db_name,
                'details': {'database_name': db_name}
            })

    # Detect dropped databases
    for db_name in prev_databases:
        if db_name not in curr_databases:
            changes.append({
                'change_type': 'DROP_DATABASE',
                'database': db_name,
                'details': {'database_name': db_name}
            })

    # Detect table and column changes within each database
    for db_name in curr_databases:
        if db_name in prev_databases:
            table_changes = detect_table_changes(
                prev_databases[db_name]['tables'],
                curr_databases[db_name]['tables'],
                db_name,
                config
            )
            changes.extend(table_changes)

    return changes


def detect_table_changes(prev_tables: Dict[str, Any], curr_tables: Dict[str, Any],
                        database_name: str, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Detect table-level changes"""
    changes = []

    # Detect new tables
    for table_name in curr_tables:
        if table_name not in prev_tables:
            changes.append({
                'change_type': 'ADD_TABLE',
                'database': database_name,
                'table': table_name,
                'details': {
                    'database_name': database_name,
                    'table_name': table_name,
                    'columns': list(curr_tables[table_name]['columns'].keys())
                }
            })

    # Detect dropped tables
    for table_name in prev_tables:
        if table_name not in curr_tables:
            changes.append({
                'change_type': 'DROP_TABLE',
                'database': database_name,
                'table': table_name,
                'details': {
                    'database_name': database_name,
                    'table_name': table_name,
                    'columns': list(prev_tables[table_name]['columns'].keys())
                }
            })

    # Detect column changes within existing tables
    for table_name in curr_tables:
        if table_name in prev_tables:
            column_changes = detect_column_changes(
                prev_tables[table_name]['columns'],
                curr_tables[table_name]['columns'],
                database_name,
                table_name,
                config
            )
            changes.extend(column_changes)

    # Detect possible renames
    if config.get('rename_detection', {}).get('enabled', True):
        rename_candidates = detect_renames(prev_tables, curr_tables, database_name, config)
        changes.extend(rename_candidates)

    return changes


def detect_column_changes(prev_columns: Dict[str, Any], curr_columns: Dict[str, Any],
                         database_name: str, table_name: str, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Detect column-level changes"""
    changes = []

    # Detect new columns
    for col_name in curr_columns:
        if col_name not in prev_columns:
            changes.append({
                'change_type': 'ADD_COLUMN',
                'database': database_name,
                'table': table_name,
                'column': col_name,
                'details': {
                    'database_name': database_name,
                    'table_name': table_name,
                    'column_name': col_name,
                    'column_type': curr_columns[col_name].get('Type', 'unknown')
                }
            })

    # Detect dropped columns
    for col_name in prev_columns:
        if col_name not in curr_columns:
            changes.append({
                'change_type': 'DROP_COLUMN',
                'database': database_name,
                'table': table_name,
                'column': col_name,
                'details': {
                    'database_name': database_name,
                    'table_name': table_name,
                    'column_name': col_name,
                    'column_type': prev_columns[col_name].get('Type', 'unknown')
                }
            })

    # Detect column type changes
    for col_name in curr_columns:
        if col_name in prev_columns:
            prev_type = prev_columns[col_name].get('Type', '')
            curr_type = curr_columns[col_name].get('Type', '')
            if prev_type != curr_type:
                changes.append({
                    'change_type': 'CHANGE_COLUMN_TYPE',
                    'database': database_name,
                    'table': table_name,
                    'column': col_name,
                    'details': {
                        'database_name': database_name,
                        'table_name': table_name,
                        'column_name': col_name,
                        'old_type': prev_type,
                        'new_type': curr_type
                    }
                })

    return changes


def detect_renames(prev_tables: Dict[str, Any], curr_tables: Dict[str, Any],
                  database_name: str, config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Detect possible table renames using string similarity"""
    renames = []
    rename_config = config.get('rename_detection', {})
    levenshtein_threshold = rename_config.get('levenshtein_threshold', 3)
    similarity_threshold = rename_config.get('similarity_threshold', 0.8)

    dropped_tables = [t for t in prev_tables if t not in curr_tables]
    added_tables = [t for t in curr_tables if t not in prev_tables]

    for dropped in dropped_tables:
        for added in added_tables:
            # Calculate Levenshtein distance
            distance = Levenshtein.distance(dropped, added)

            # Calculate similarity ratio
            similarity = SequenceMatcher(None, dropped, added).ratio()

            if distance <= levenshtein_threshold or similarity >= similarity_threshold:
                renames.append({
                    'change_type': 'POSSIBLE_RENAME_TABLE',
                    'database': database_name,
                    'details': {
                        'database_name': database_name,
                        'old_table_name': dropped,
                        'new_table_name': added,
                        'levenshtein_distance': distance,
                        'similarity_ratio': similarity
                    }
                })

    return renames


def classify_changes(changes: List[Dict[str, Any]], config: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """
    Classify changes into ADDITIVE, DESTRUCTIVE, or AMBIGUOUS
    """
    classified = {
        'additive': [],
        'destructive': [],
        'ambiguous': []
    }

    additive_ops = config.get('change_classification', {}).get('additive_operations', [
        'ADD_DATABASE', 'ADD_TABLE', 'ADD_COLUMN', 'ADD_INDEX'
    ])

    destructive_ops = config.get('change_classification', {}).get('destructive_operations', [
        'DROP_DATABASE', 'DROP_TABLE', 'DROP_COLUMN', 'DROP_FOREIGN_KEY', 'MODIFY_FOREIGN_KEY'
    ])

    ambiguous_ops = config.get('change_classification', {}).get('ambiguous_operations', [
        'RENAME_TABLE', 'RENAME_COLUMN', 'CHANGE_COLUMN_TYPE', 'CHANGE_CONSTRAINT', 'POSSIBLE_RENAME_TABLE'
    ])

    for change in changes:
        change_type = change['change_type']

        if change_type in additive_ops:
            classified['additive'].append(change)
        elif change_type in destructive_ops:
            classified['destructive'].append(change)
        elif change_type in ambiguous_ops:
            classified['ambiguous'].append(change)
        else:
            # Unknown change type - treat as ambiguous
            classified['ambiguous'].append(change)

    return classified


def process_additive_change(change: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Process an additive change - publish event for Neptune Schema Updater
    """
    event_detail = {
        'change': change,
        'action': 'apply_additive_change',
        'timestamp': datetime.now(timezone.utc).isoformat()
    }

    # Publish to EventBridge
    events.put_events(
        Entries=[
            {
                'Source': 'schema-change-detector',
                'DetailType': 'schema.change.safe',
                'Detail': json.dumps(event_detail, default=str),
                'EventBusName': EVENT_BUS_NAME
            }
        ]
    )

    # Log to audit table
    log_audit_entry('APPLY_ADDITIVE', change, 'auto-applied')

    return {
        'change': change,
        'status': 'published',
        'action': 'auto_apply'
    }


def create_change_proposal(change: Dict[str, Any], classification: str, config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Create a change proposal in DynamoDB for destructive/ambiguous changes
    """
    proposal_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    # Determine if auto-approval is possible for destructive changes
    auto_approve = False
    if classification == 'DESTRUCTIVE':
        # Check approval requirements
        require_approval = config.get('require_approval_for', {})
        change_type = change['change_type']

        if change_type == 'DROP_TABLE' and not require_approval.get('table_drops', True):
            auto_approve = True
        elif change_type == 'DROP_COLUMN' and not require_approval.get('column_drops', False):
            auto_approve = True

    proposal = {
        'proposal_id': proposal_id,
        'created_at': timestamp,
        'change_type': classification,
        'details': json.dumps(change, default=str),
        'status': 'approved' if auto_approve else 'pending',
        'impact_analysis': json.dumps({
            'analysis_pending': True,
            'auto_approved': auto_approve
        }),
        'approved_by': 'system' if auto_approve else None,
        'approved_at': timestamp if auto_approve else None
    }

    proposals_table.put_item(Item=proposal)

    # If auto-approved, publish event immediately
    if auto_approve:
        publish_approved_event(proposal_id, change)
    else:
        # Publish destructive change event for Impact Analyzer
        publish_destructive_event(proposal_id, change, classification)

    # Log to audit
    log_audit_entry('CREATE_PROPOSAL', change, classification)

    return {
        'proposal_id': proposal_id,
        'classification': classification,
        'status': 'approved' if auto_approve else 'pending',
        'change': change
    }


def publish_approved_event(proposal_id: str, change: Dict[str, Any]):
    """Publish approved change event to EventBridge"""
    event_detail = {
        'proposal_id': proposal_id,
        'change': change,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }

    events.put_events(
        Entries=[
            {
                'Source': 'schema-change-detector',
                'DetailType': 'schema.change.approved',
                'Detail': json.dumps(event_detail, default=str),
                'EventBusName': EVENT_BUS_NAME
            }
        ]
    )


def publish_destructive_event(proposal_id: str, change: Dict[str, Any], classification: str):
    """Publish destructive change event to EventBridge for Impact Analyzer"""
    event_detail = {
        'proposal_id': proposal_id,
        'change': change,
        'classification': classification,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }

    events.put_events(
        Entries=[
            {
                'Source': 'schema-change-detector',
                'DetailType': 'schema.change.destructive',
                'Detail': json.dumps(event_detail, default=str),
                'EventBusName': EVENT_BUS_NAME
            }
        ]
    )


def log_audit_entry(operation: str, change: Dict[str, Any], classification: str):
    """Log change to audit log table"""
    change_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    audit_log_table.put_item(
        Item={
            'change_id': change_id,
            'timestamp': timestamp,
            'operation': operation,
            'change_details': json.dumps(change, default=str),
            'classification': classification,
            'applied_by': 'schema-change-detector'
        }
    )


def send_notifications(classified_changes: Dict[str, List[Dict[str, Any]]], config: Dict[str, Any]):
    """Send SNS notifications for schema changes"""
    notification_config = config.get('notifications', {})

    # Determine what to notify
    should_notify = False
    message_parts = []

    if classified_changes['destructive'] and notification_config.get('email_on_destructive', True):
        should_notify = True
        message_parts.append(f"{len(classified_changes['destructive'])} DESTRUCTIVE changes detected (require approval)")

    if classified_changes['ambiguous'] and notification_config.get('email_on_ambiguous', True):
        should_notify = True
        message_parts.append(f"{len(classified_changes['ambiguous'])} AMBIGUOUS changes detected (require review)")

    if classified_changes['additive'] and notification_config.get('email_on_additive', False):
        should_notify = True
        message_parts.append(f"{len(classified_changes['additive'])} ADDITIVE changes auto-applied")

    if should_notify:
        message = "Schema Changes Detected:\n\n" + "\n".join(message_parts)
        message += "\n\nPlease review the schema change proposals in the DynamoDB console or via API."

        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject='Schema Changes Detected - Review Required',
            Message=message
        )

        print(f"Sent SNS notification to {SNS_TOPIC_ARN}")
