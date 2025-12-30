# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Lambda function to test Neptune vertex and edge creation
"""
import json
import logging
from test_neptune import test_neptune

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    """Test Neptune operations"""
    try:
        logger.info("Starting Neptune test...")

        results = test_neptune()

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Neptune test completed',
                'results': results
            })
        }
    except Exception as e:
        logger.error(f"Neptune test failed: {e}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }
