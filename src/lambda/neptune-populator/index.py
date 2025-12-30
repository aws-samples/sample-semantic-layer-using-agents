# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
One-time Lambda function to populate Neptune knowledge graph
"""
import json
import logging
from populate_neptune import NeptunePopulator

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def lambda_handler(event, context):
    """Lambda handler to populate Neptune graph"""
    try:
        logger.info("Starting Neptune knowledge graph population")
        logger.info("=" * 60)

        # Initialize populator
        populator = NeptunePopulator()

        # Clear existing data
        logger.info("\n[1/9] Clearing existing graph data...")
        populator.clear_graph()

        # Create structured entities
        logger.info("\n[2/9] Creating Category vertices...")
        cat_count = populator.create_categories()

        logger.info("\n[3/9] Creating Supplier vertices...")
        sup_count = populator.create_suppliers()

        logger.info("\n[4/9] Creating Product vertices with relationships...")
        prod_count = populator.create_products()

        logger.info("\n[5/9] Creating Customer vertices...")
        cust_count = populator.create_customers()

        logger.info("\n[6/9] Creating Employee vertices...")
        emp_count = populator.create_employees()

        logger.info("\n[7/9] Creating Order vertices with relationships...")
        order_count = populator.create_orders()

        logger.info("\n[8/9] Creating Order-Product relationships...")
        detail_count = populator.create_order_details()

        # Create document entities and extract relationships
        logger.info("\n[9/9] Creating Document vertices and extracting relationships...")
        doc_count, doc_rel_count = populator.create_documents()

        # Get final statistics
        logger.info("\n" + "=" * 60)
        logger.info("Graph Population Summary:")
        stats = populator.get_graph_stats()
        for key, value in sorted(stats.items()):
            logger.info(f"  {key}: {value}")

        logger.info("\n" + "=" * 60)
        logger.info("✅ Neptune knowledge graph population complete!")

        return {
            'statusCode': 200,
            'body': json.dumps({
                'success': True,
                'message': 'Neptune graph populated successfully',
                'statistics': stats,
                'counts': {
                    'categories': cat_count,
                    'suppliers': sup_count,
                    'products': prod_count,
                    'customers': cust_count,
                    'employees': emp_count,
                    'orders': order_count,
                    'order_details': detail_count,
                    'documents': doc_count,
                    'document_relationships': doc_rel_count
                }
            })
        }

    except Exception as e:
        logger.error(f"❌ Failed to populate Neptune: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({
                'success': False,
                'error': str(e)
            })
        }
