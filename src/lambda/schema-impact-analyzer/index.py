# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Schema Impact Analyzer Lambda

Analyzes the impact of schema changes on the Neptune graph.
Triggered by EventBridge events from Schema Change Detector for destructive changes.
Calculates risk scores and generates detailed impact reports.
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
events = boto3.client('events')

# Environment variables
PROPOSALS_TABLE = os.environ['PROPOSALS_TABLE']
VERSIONS_TABLE = os.environ['VERSIONS_TABLE']
SNAPSHOTS_BUCKET = os.environ['SNAPSHOTS_BUCKET']
NEPTUNE_ENDPOINT = os.environ['NEPTUNE_ENDPOINT']
EVENT_BUS_NAME = os.environ.get('EVENT_BUS_NAME', 'default')

# DynamoDB tables
proposals_table = dynamodb.Table(PROPOSALS_TABLE)
versions_table = dynamodb.Table(VERSIONS_TABLE)


def lambda_handler(event, context):
    """
    Main handler for schema change impact analysis
    Event format:
    {
        "proposal_id": "uuid",
        "change": {...},
        "timestamp": "iso8601"
    }
    """
    print(f"Received event: {json.dumps(event)}")

    try:
        # Extract proposal information
        if 'detail' in event:
            # Called from EventBridge
            detail = event['detail']
            proposal_id = detail.get('proposal_id')
            change = detail.get('change')
        else:
            # Called directly
            proposal_id = event.get('proposal_id')
            change = event.get('change')

        if not proposal_id or not change:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Missing proposal_id or change data'})
            }

        # Load proposal from DynamoDB
        proposal = load_proposal(proposal_id)
        if not proposal:
            return {
                'statusCode': 404,
                'body': json.dumps({'error': f'Proposal {proposal_id} not found'})
            }

        # Parse change details
        change_details = json.loads(proposal.get('details', '{}'))
        change_type = change_details.get('change_type')

        # Perform impact analysis
        impact_result = analyze_impact(change_details)

        # Generate detailed report
        report = generate_impact_report(proposal_id, change_details, impact_result)

        # Save report to S3
        report_s3_uri = save_report_to_s3(proposal_id, report)

        # Update proposal with impact data
        update_proposal_with_impact(proposal_id, impact_result, report_s3_uri)

        # Check if auto-approval is possible
        if should_auto_approve(impact_result):
            publish_approval_event(proposal_id, change_details, auto_approved=True)
            status = 'auto_approved'
        else:
            status = 'awaiting_approval'

        return {
            'statusCode': 200,
            'body': json.dumps({
                'proposal_id': proposal_id,
                'status': status,
                'impact': {
                    'risk_score': impact_result.get('risk_score'),
                    'affected_vertices': impact_result.get('affected_vertices'),
                    'affected_edges': impact_result.get('affected_edges'),
                },
                'report_uri': report_s3_uri
            }, default=str)
        }

    except Exception as e:
        print(f"Error analyzing impact: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def load_proposal(proposal_id: str) -> Dict[str, Any]:
    """Load proposal from DynamoDB"""
    try:
        response = proposals_table.get_item(
            Key={'proposal_id': proposal_id}
        )
        return response.get('Item')
    except Exception as e:
        print(f"Error loading proposal: {e}")
        return None


def analyze_impact(change_details: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyze the impact of a schema change on Neptune graph
    Returns impact metrics and risk assessment
    """
    change_type = change_details.get('change_type')
    details = change_details.get('details', {})

    impact = {
        'change_type': change_type,
        'affected_vertices': 0,
        'affected_edges': 0,
        'orphaned_vertices': 0,
        'risk_score': 0,
        'recommendations': [],
        'warnings': []
    }

    # Connect to Neptune
    try:
        neptune_client = get_neptune_client()

        if change_type == 'DROP_TABLE':
            impact = analyze_table_drop(neptune_client, details)
        elif change_type == 'DROP_COLUMN':
            impact = analyze_column_drop(neptune_client, details)
        elif change_type == 'DROP_FOREIGN_KEY':
            impact = analyze_foreign_key_drop(neptune_client, details)
        elif change_type == 'MODIFY_FOREIGN_KEY':
            impact = analyze_foreign_key_modification(neptune_client, details)
        elif change_type == 'CHANGE_COLUMN_TYPE':
            impact = analyze_column_type_change(neptune_client, details)
        else:
            # Unknown change type
            impact['warnings'].append(f'Unknown change type: {change_type}')
            impact['risk_score'] = 50  # Medium risk for unknown changes

        # Close Neptune client
        neptune_client.close()

    except Exception as e:
        print(f"Error connecting to Neptune: {e}")
        impact['warnings'].append(f'Could not connect to Neptune: {str(e)}')
        impact['risk_score'] = 100  # High risk if we can't assess

    return impact


def get_neptune_client():
    """Create Neptune Gremlin client"""
    endpoint = NEPTUNE_ENDPOINT.replace(':8182', '')  # Remove port if present

    return client.Client(
        f'wss://{endpoint}:8182/gremlin',
        'g',
        message_serializer=serializer.GraphSONSerializersV2d0()
    )


def analyze_table_drop(neptune_client, details: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze impact of dropping a table"""
    table_name = details.get('table_name')

    # Query Neptune for vertices with this label
    query = f"g.V().hasLabel('{table_name}').count()"

    try:
        result = neptune_client.submit(query).all().result()
        vertex_count = result[0] if result else 0

        # Count outgoing edges from these vertices
        edge_query = f"g.V().hasLabel('{table_name}').outE().count()"
        edge_result = neptune_client.submit(edge_query).all().result()
        edge_count = edge_result[0] if edge_result else 0

        # Check for vertices that would become orphaned
        orphan_query = f"g.V().hasLabel('{table_name}').in().dedup().count()"
        orphan_result = neptune_client.submit(orphan_query).all().result()
        potential_orphans = orphan_result[0] if orphan_result else 0

        # Calculate risk score
        risk_score = calculate_risk_score(vertex_count, edge_count, potential_orphans)

        return {
            'change_type': 'DROP_TABLE',
            'affected_vertices': vertex_count,
            'affected_edges': edge_count,
            'orphaned_vertices': potential_orphans,
            'risk_score': risk_score,
            'recommendations': generate_recommendations(vertex_count, edge_count, potential_orphans),
            'warnings': generate_warnings(vertex_count, edge_count, potential_orphans, 'DROP_TABLE')
        }

    except Exception as e:
        print(f"Error querying Neptune: {e}")
        return {
            'change_type': 'DROP_TABLE',
            'affected_vertices': 0,
            'affected_edges': 0,
            'orphaned_vertices': 0,
            'risk_score': 100,
            'recommendations': ['Manual review required - Neptune query failed'],
            'warnings': [f'Neptune query error: {str(e)}']
        }


def analyze_column_drop(neptune_client, details: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze impact of dropping a column"""
    table_name = details.get('table_name')
    column_name = details.get('column_name')

    # Count vertices that use this property
    query = f"g.V().hasLabel('{table_name}').has('{column_name}').count()"

    try:
        result = neptune_client.submit(query).all().result()
        vertex_count = result[0] if result else 0

        # Check if this property is used in edges
        edge_query = f"g.E().has('{column_name}').count()"
        edge_result = neptune_client.submit(edge_query).all().result()
        edge_count = edge_result[0] if edge_result else 0

        # Lower risk for column drops
        risk_score = min(vertex_count + edge_count * 2, 100)

        return {
            'change_type': 'DROP_COLUMN',
            'affected_vertices': vertex_count,
            'affected_edges': edge_count,
            'orphaned_vertices': 0,
            'risk_score': risk_score,
            'recommendations': [
                f'Soft delete recommended: Set property to deprecated status',
                f'Affected vertices: {vertex_count}'
            ],
            'warnings': [] if risk_score < 50 else [
                f'Many vertices ({vertex_count}) use this property'
            ]
        }

    except Exception as e:
        print(f"Error querying Neptune: {e}")
        return {
            'change_type': 'DROP_COLUMN',
            'affected_vertices': 0,
            'affected_edges': 0,
            'orphaned_vertices': 0,
            'risk_score': 50,
            'recommendations': ['Manual review required'],
            'warnings': [f'Neptune query error: {str(e)}']
        }


def analyze_foreign_key_drop(neptune_client, details: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze impact of dropping a foreign key"""
    # This would require knowing the edge label that corresponds to the FK
    # For now, return a conservative estimate
    return {
        'change_type': 'DROP_FOREIGN_KEY',
        'affected_vertices': 0,
        'affected_edges': 0,
        'orphaned_vertices': 0,
        'risk_score': 75,  # Medium-high risk
        'recommendations': [
            'Soft delete edges instead of hard delete',
            'Verify no downstream dependencies'
        ],
        'warnings': [
            'Foreign key relationships may exist in Neptune as edges',
            'Manual review recommended'
        ]
    }


def analyze_foreign_key_modification(neptune_client, details: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze impact of modifying a foreign key"""
    return {
        'change_type': 'MODIFY_FOREIGN_KEY',
        'affected_vertices': 0,
        'affected_edges': 0,
        'orphaned_vertices': 0,
        'risk_score': 80,  # High risk
        'recommendations': [
            'Update edge endpoints instead of deleting',
            'Create new edges before removing old ones'
        ],
        'warnings': [
            'Edge modifications are complex operations',
            'Strongly recommend manual review and testing'
        ]
    }


def analyze_column_type_change(neptune_client, details: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze impact of changing column type"""
    table_name = details.get('table_name')
    column_name = details.get('column_name')
    old_type = details.get('old_type', '')
    new_type = details.get('new_type', '')

    # Count affected vertices
    query = f"g.V().hasLabel('{table_name}').has('{column_name}').count()"

    try:
        result = neptune_client.submit(query).all().result()
        vertex_count = result[0] if result else 0

        # Type changes are medium risk
        risk_score = min(vertex_count + 30, 100)

        return {
            'change_type': 'CHANGE_COLUMN_TYPE',
            'affected_vertices': vertex_count,
            'affected_edges': 0,
            'orphaned_vertices': 0,
            'risk_score': risk_score,
            'recommendations': [
                f'Property type change: {old_type} → {new_type}',
                'Values may need transformation',
                f'{vertex_count} vertices affected'
            ],
            'warnings': [] if is_safe_type_conversion(old_type, new_type) else [
                f'Type conversion from {old_type} to {new_type} may lose data'
            ]
        }

    except Exception as e:
        return {
            'change_type': 'CHANGE_COLUMN_TYPE',
            'affected_vertices': 0,
            'affected_edges': 0,
            'orphaned_vertices': 0,
            'risk_score': 60,
            'recommendations': ['Manual review required'],
            'warnings': [f'Neptune query error: {str(e)}']
        }


def is_safe_type_conversion(old_type: str, new_type: str) -> bool:
    """Check if a type conversion is safe"""
    safe_conversions = {
        ('int', 'bigint'),
        ('varchar', 'text'),
        ('int', 'decimal'),
        ('date', 'timestamp'),
    }

    # Normalize types
    old_norm = old_type.lower().split('(')[0]
    new_norm = new_type.lower().split('(')[0]

    return (old_norm, new_norm) in safe_conversions


def calculate_risk_score(vertex_count: int, edge_count: int, orphaned_count: int) -> int:
    """
    Calculate risk score (0-100)
    Higher score = higher risk
    """
    # Base score from affected elements
    base_score = vertex_count + (edge_count * 2)

    # Penalty for orphaned vertices
    orphan_penalty = orphaned_count * 5

    # Cap at 100
    risk_score = min(base_score + orphan_penalty, 100)

    return risk_score


def generate_recommendations(vertex_count: int, edge_count: int, orphaned_count: int) -> List[str]:
    """Generate recommendations based on impact"""
    recommendations = []

    if vertex_count > 0:
        recommendations.append(f'Use soft delete for {vertex_count} affected vertices')

    if edge_count > 0:
        recommendations.append(f'Mark {edge_count} edges as deprecated instead of deleting')

    if orphaned_count > 0:
        recommendations.append(f'Review {orphaned_count} potentially orphaned vertices')
        recommendations.append('Consider cascading soft delete to dependent vertices')

    if vertex_count > 100:
        recommendations.append('Large number of vertices affected - consider batch processing')

    return recommendations


def generate_warnings(vertex_count: int, edge_count: int, orphaned_count: int, change_type: str) -> List[str]:
    """Generate warnings based on impact"""
    warnings = []

    if vertex_count > 500:
        warnings.append(f'HIGH IMPACT: {vertex_count} vertices will be affected')

    if edge_count > 1000:
        warnings.append(f'HIGH IMPACT: {edge_count} edges will be affected')

    if orphaned_count > 50:
        warnings.append(f'CRITICAL: {orphaned_count} vertices may become orphaned')

    if change_type == 'DROP_TABLE' and (vertex_count > 0 or edge_count > 0):
        warnings.append('Dropping a table with existing data - ensure backup exists')

    return warnings


def generate_impact_report(proposal_id: str, change_details: Dict[str, Any],
                          impact_result: Dict[str, Any]) -> Dict[str, Any]:
    """Generate detailed impact report"""
    return {
        'report_id': str(uuid.uuid4()),
        'proposal_id': proposal_id,
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'change_details': change_details,
        'impact_analysis': impact_result,
        'summary': {
            'risk_level': get_risk_level(impact_result['risk_score']),
            'requires_approval': impact_result['risk_score'] >= 50,
            'estimated_duration': estimate_update_duration(impact_result),
            'rollback_available': True
        },
        'next_steps': [
            'Review impact analysis',
            'Approve or reject via API endpoint',
            'If approved, Neptune Schema Updater will apply changes',
            'Rollback available if issues occur'
        ]
    }


def get_risk_level(risk_score: int) -> str:
    """Convert risk score to level"""
    if risk_score < 25:
        return 'LOW'
    elif risk_score < 50:
        return 'MEDIUM'
    elif risk_score < 75:
        return 'HIGH'
    else:
        return 'CRITICAL'


def estimate_update_duration(impact_result: Dict[str, Any]) -> str:
    """Estimate how long the update will take"""
    total_elements = impact_result['affected_vertices'] + impact_result['affected_edges']

    if total_elements < 100:
        return '< 1 minute'
    elif total_elements < 1000:
        return '1-5 minutes'
    elif total_elements < 10000:
        return '5-15 minutes'
    else:
        return '> 15 minutes'


def save_report_to_s3(proposal_id: str, report: Dict[str, Any]) -> str:
    """Save impact report to S3"""
    s3_key = f"impact-reports/{proposal_id}/report_{report['report_id']}.json"

    s3.put_object(
        Bucket=SNAPSHOTS_BUCKET,
        Key=s3_key,
        Body=json.dumps(report, indent=2, default=str),
        ContentType='application/json'
    )

    s3_uri = f"s3://{SNAPSHOTS_BUCKET}/{s3_key}"
    print(f"Saved impact report to {s3_uri}")

    return s3_uri


def update_proposal_with_impact(proposal_id: str, impact_result: Dict[str, Any],
                                report_s3_uri: str):
    """Update proposal in DynamoDB with impact analysis"""
    proposals_table.update_item(
        Key={'proposal_id': proposal_id},
        UpdateExpression='SET impact_analysis = :impact, report_s3_uri = :uri, analyzed_at = :timestamp',
        ExpressionAttributeValues={
            ':impact': json.dumps(impact_result, default=str),
            ':uri': report_s3_uri,
            ':timestamp': datetime.now(timezone.utc).isoformat()
        }
    )
    print(f"Updated proposal {proposal_id} with impact analysis")


def should_auto_approve(impact_result: Dict[str, Any]) -> bool:
    """
    Determine if change can be auto-approved based on impact
    Returns True if risk is low enough for auto-approval
    """
    risk_score = impact_result.get('risk_score', 100)
    affected_vertices = impact_result.get('affected_vertices', 0)
    affected_edges = impact_result.get('affected_edges', 0)

    # Auto-approve if:
    # - Risk score < 50 (medium or lower)
    # - Affected vertices < 10
    # - Affected edges < 50

    if risk_score < 50 and affected_vertices < 10 and affected_edges < 50:
        return True

    return False


def publish_approval_event(proposal_id: str, change: Dict[str, Any], auto_approved: bool = False):
    """Publish approval event to EventBridge"""
    event_detail = {
        'proposal_id': proposal_id,
        'change': change,
        'auto_approved': auto_approved,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }

    events.put_events(
        Entries=[
            {
                'Source': 'schema-impact-analyzer',
                'DetailType': 'schema.change.approved',
                'Detail': json.dumps(event_detail, default=str),
                'EventBusName': EVENT_BUS_NAME
            }
        ]
    )

    print(f"Published approval event for proposal {proposal_id} (auto_approved={auto_approved})")
