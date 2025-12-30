# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Event Batching Lambda Function
Deduplicates and batches S3 events to prevent event storms
"""
import json
import boto3
import os
import logging
from datetime import datetime
from typing import Dict, Any, List
from collections import defaultdict
from urllib.parse import unquote_plus

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize AWS clients
s3_client = boto3.client('s3')


class EventBatcher:
    """Batches and deduplicates S3 events"""

    def __init__(self):
        self.supported_extensions = {
            'pdf': 'pdf',
            'png': 'image',
            'jpg': 'image',
            'jpeg': 'image',
            'tiff': 'image',
            'txt': 'text',
            'md': 'text',
            'docx': 'document',
            'doc': 'document'
        }

    def extract_s3_events(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract S3 events from various sources (EventBridge, direct S3, etc.)

        Args:
            event: Lambda event payload

        Returns:
            List of S3 event dictionaries
        """
        s3_events = []

        # Handle EventBridge batched events
        if 'Records' in event:
            for record in event['Records']:
                if record.get('eventSource') == 'aws:s3':
                    # Direct S3 event
                    s3_events.append(self._parse_s3_record(record))
                elif 'detail-type' in record and record['detail-type'] == 'Object Created':
                    # EventBridge event
                    s3_events.append(self._parse_eventbridge_record(record))
                elif 'bucket' in record and 'object' in record:
                    # Direct S3 detail structure (from Step Functions wrapped array)
                    s3_events.append({
                        'bucket': record['bucket']['name'],
                        'key': record['object']['key'],
                        'size': record['object']['size'],
                        'etag': record['object'].get('etag', '')
                    })

        # Handle EventBridge array format
        elif isinstance(event, list):
            for item in event:
                if item.get('detail-type') == 'Object Created':
                    s3_events.append(self._parse_eventbridge_record(item))
                elif 'bucket' in item and 'object' in item:
                    # Direct S3 detail structure
                    s3_events.append({
                        'bucket': item['bucket']['name'],
                        'key': item['object']['key'],
                        'size': item['object']['size'],
                        'etag': item['object'].get('etag', '')
                    })

        # Handle single EventBridge event
        elif event.get('detail-type') == 'Object Created':
            s3_events.append(self._parse_eventbridge_record(event))

        # Handle Step Functions input format
        elif 'detail' in event and 'bucket' in event['detail']:
            s3_events.append({
                'bucket': event['detail']['bucket']['name'],
                'key': event['detail']['object']['key'],
                'size': event['detail']['object']['size'],
                'etag': event['detail']['object'].get('etag', '')
            })

        # Handle direct S3 detail structure
        elif 'bucket' in event and 'object' in event:
            s3_events.append({
                'bucket': event['bucket']['name'],
                'key': event['object']['key'],
                'size': event['object']['size'],
                'etag': event['object'].get('etag', '')
            })

        return s3_events

    def _parse_s3_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Parse standard S3 event record"""
        s3_data = record['s3']
        return {
            'bucket': s3_data['bucket']['name'],
            'key': unquote_plus(s3_data['object']['key']),
            'size': s3_data['object']['size'],
            'etag': s3_data['object'].get('eTag', '')
        }

    def _parse_eventbridge_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Parse EventBridge event record"""
        detail = record.get('detail', {})
        return {
            'bucket': detail['bucket']['name'],
            'key': detail['object']['key'],
            'size': detail['object']['size'],
            'etag': detail['object'].get('etag', '')
        }

    def deduplicate_events(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Deduplicate events by S3 key and etag

        Args:
            events: List of S3 events

        Returns:
            Deduplicated list of events
        """
        unique_events = {}

        for event in events:
            key = event['key']
            etag = event['etag']

            # Use key + etag as unique identifier
            unique_id = f"{key}|{etag}"

            # Keep the most recent event for each unique file
            if unique_id not in unique_events:
                unique_events[unique_id] = event

        logger.info(f"Deduplicated {len(events)} events to {len(unique_events)} unique events")
        return list(unique_events.values())

    def detect_file_type(self, key: str) -> str:
        """Detect file type from extension"""
        extension = key.lower().split('.')[-1]
        return self.supported_extensions.get(extension, 'unknown')

    def filter_supported_files(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter out unsupported file types and system files"""
        filtered_events = []

        for event in events:
            key = event['key']

            # Skip directories
            if key.endswith('/'):
                continue

            # Skip system files
            if any(x in key.upper() for x in ['README', '.DS_STORE', '__MACOSX', 'THUMBS.DB']):
                logger.info(f"Skipping system file: {key}")
                continue

            # Check file type
            file_type = self.detect_file_type(key)
            if file_type == 'unknown':
                logger.warning(f"Skipping unsupported file type: {key}")
                continue

            event['file_type'] = file_type
            filtered_events.append(event)

        logger.info(f"Filtered {len(events)} events to {len(filtered_events)} supported files")
        return filtered_events

    def group_by_type(self, events: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """Group events by file type for optimized processing"""
        groups = defaultdict(list)

        for event in events:
            file_type = event.get('file_type', 'unknown')
            groups[file_type].append(event)

        return dict(groups)

    def validate_s3_objects(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Validate that S3 objects still exist and are accessible

        Args:
            events: List of S3 events

        Returns:
            List of validated events (excluding deleted/inaccessible objects)
        """
        validated_events = []

        for event in events:
            try:
                # Quick head object check
                s3_client.head_object(
                    Bucket=event['bucket'],
                    Key=event['key']
                )
                validated_events.append(event)

            except s3_client.exceptions.NoSuchKey:
                logger.warning(f"Object no longer exists: {event['key']}")
            except Exception as e:
                logger.error(f"Error validating object {event['key']}: {e}")

        logger.info(f"Validated {len(validated_events)} of {len(events)} objects")
        return validated_events

    def create_batch_plan(self, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Create a batch processing plan from S3 events

        Args:
            events: List of S3 events

        Returns:
            Batch processing plan with grouped events
        """
        # Extract S3 events
        s3_events = self.extract_s3_events({'Records': events}) if isinstance(events, list) else self.extract_s3_events(events)

        # Deduplicate
        unique_events = self.deduplicate_events(s3_events)

        # Filter supported files
        supported_events = self.filter_supported_files(unique_events)

        # Validate S3 objects
        validated_events = self.validate_s3_objects(supported_events)

        # Group by file type
        grouped_events = self.group_by_type(validated_events)

        # Create batch plan
        batch_plan = {
            'timestamp': datetime.utcnow().isoformat(),
            'total_events': len(validated_events),
            'groups': grouped_events,
            'processing_summary': {
                file_type: len(events_list)
                for file_type, events_list in grouped_events.items()
            },
            'metadata': {
                'original_event_count': len(s3_events),
                'deduplicated_count': len(unique_events),
                'supported_count': len(supported_events),
                'validated_count': len(validated_events)
            }
        }

        logger.info(f"Created batch plan: {batch_plan['processing_summary']}")
        return batch_plan

    def create_processing_batches(
        self,
        events: List[Dict[str, Any]],
        max_batch_size: int = 25
    ) -> List[List[Dict[str, Any]]]:
        """
        Split events into processing batches to avoid Lambda timeouts

        Args:
            events: List of S3 events
            max_batch_size: Maximum number of events per batch

        Returns:
            List of event batches
        """
        batches = []
        current_batch = []

        for event in events:
            current_batch.append(event)

            if len(current_batch) >= max_batch_size:
                batches.append(current_batch)
                current_batch = []

        # Add remaining events
        if current_batch:
            batches.append(current_batch)

        logger.info(f"Split {len(events)} events into {len(batches)} batches")
        return batches


def lambda_handler(event, context):
    """Lambda handler for event batching operations"""
    logger.info(f"Received event batching request with {len(event.get('Records', [event]))} events")

    try:
        batcher = EventBatcher()

        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        operation = body.get('operation', 'create_batch_plan')

        # Route to appropriate operation
        if operation == 'create_batch_plan':
            # Main operation: create comprehensive batch plan
            result = batcher.create_batch_plan(body)

        elif operation == 'extract_events':
            # Extract and deduplicate S3 events
            s3_events = batcher.extract_s3_events(body)
            unique_events = batcher.deduplicate_events(s3_events)
            result = {
                'success': True,
                'events': unique_events,
                'event_count': len(unique_events),
                'original_count': len(s3_events)
            }

        elif operation == 'group_events':
            # Group events by file type
            s3_events = batcher.extract_s3_events(body)
            unique_events = batcher.deduplicate_events(s3_events)
            supported_events = batcher.filter_supported_files(unique_events)
            grouped = batcher.group_by_type(supported_events)
            result = {
                'success': True,
                'groups': grouped,
                'summary': {k: len(v) for k, v in grouped.items()}
            }

        elif operation == 'create_batches':
            # Create processing batches
            s3_events = batcher.extract_s3_events(body)
            unique_events = batcher.deduplicate_events(s3_events)
            supported_events = batcher.filter_supported_files(unique_events)
            max_batch_size = body.get('max_batch_size', 25)
            batches = batcher.create_processing_batches(supported_events, max_batch_size)
            result = {
                'success': True,
                'batches': batches,
                'batch_count': len(batches),
                'total_events': len(supported_events)
            }

        else:
            result = {
                'success': False,
                'error': f'Unknown operation: {operation}',
                'available_operations': [
                    'create_batch_plan',
                    'extract_events',
                    'group_events',
                    'create_batches'
                ]
            }

        return {
            'statusCode': 200 if result.get('success', True) else 400,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps(result) if isinstance(result, dict) else json.dumps({'result': result})
        }

    except Exception as e:
        logger.error(f"Error in event batching handler: {e}", exc_info=True)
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
            })
        }
