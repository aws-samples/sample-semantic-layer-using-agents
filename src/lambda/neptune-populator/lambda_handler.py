# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Lambda handler wrapper for Neptune population script
"""
import json
from populate_neptune import main

def lambda_handler(event, context):
    """Lambda entry point"""
    try:
        # Run the main population script
        main()

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Neptune population completed successfully',
                'success': True
            })
        }
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()

        return {
            'statusCode': 500,
            'body': json.dumps({
                'message': f'Neptune population failed: {str(e)}',
                'success': False
            })
        }
