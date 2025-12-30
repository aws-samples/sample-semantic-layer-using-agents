# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Agent Orchestrator for Bedrock AgentCore Runtime
Uses Amazon Strands Framework to orchestrate between Neptune, OpenSearch, RDS, and Bedrock
"""
from bedrock_agentcore import BedrockAgentCoreApp
from agent_logic import SemanticLayerOrchestrator
import json
import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload):
    """
    AgentCore Runtime entrypoint

    Payload format:
    {
        "query": "Natural language question",
        "operation": "query" or "health_check",
        "execution_id": "optional-execution-id"
    }
    """
    try:
        logger.info(f"Received payload: {json.dumps(payload)[:200]}")

        query = payload.get('query', '')
        operation = payload.get('operation', 'query')
        execution_id = payload.get('execution_id')

        # Health check
        if operation == 'health_check':
            return {
                'success': True,
                'service': 'Agent Orchestrator',
                'status': 'healthy',
                'framework': 'Amazon Strands',
                'runtime': 'Bedrock AgentCore',
                'capabilities': [
                    'graph_querying',
                    'semantic_search',
                    'text_to_sql',
                    'multi_hop_reasoning',
                    'path_finding',
                    'async_execution',
                    'progress_tracking'
                ],
                'timestamp': datetime.utcnow().isoformat()
            }

        if not query:
            return {
                'success': False,
                'error': 'Query parameter is required',
                'timestamp': datetime.utcnow().isoformat()
            }

        # Create orchestrator with execution tracking
        start_time = datetime.utcnow()
        orchestrator = SemanticLayerOrchestrator(execution_id=execution_id)
        execution_id = orchestrator.execution_id

        logger.info(f"Using execution_id: {execution_id}")

        # Create and invoke agent
        agent = orchestrator.create_agent()

        logger.info("Invoking Strands agent...")
        orchestrator._add_progress("Starting semantic layer orchestrator", "system")

        response = agent(query)

        # Extract response text
        response_text = str(response)

        logger.info(f"Agent response length: {len(response_text)} characters")

        # Calculate duration
        end_time = datetime.utcnow()
        duration_seconds = (end_time - start_time).total_seconds()

        # Update execution with final result
        orchestrator._update_execution_status('COMPLETED', result=response_text)
        orchestrator._add_progress("Execution completed successfully", "system")

        # Update duration
        from decimal import Decimal
        orchestrator.executions_table.update_item(
            Key={'execution_id': execution_id},
            UpdateExpression='SET duration_seconds = :duration',
            ExpressionAttributeValues={
                ':duration': Decimal(str(duration_seconds))
            }
        )

        return {
            'success': True,
            'execution_id': execution_id,
            'query': query,
            'response': response_text,
            'framework': 'Amazon Strands',
            'runtime': 'Bedrock AgentCore',
            'model': 'claude-sonnet-4.5-global',
            'duration_seconds': duration_seconds,
            'timestamp': datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in orchestrator: {str(e)}", exc_info=True)

        # Try to update execution status
        try:
            if 'orchestrator' in locals() and execution_id:
                orchestrator._update_execution_status('FAILED', error=str(e))
                orchestrator._add_progress(f"Execution failed: {str(e)}", "system")
        except:
            pass

        return {
            'success': False,
            'error': str(e),
            'timestamp': datetime.utcnow().isoformat()
        }


if __name__ == "__main__":
    app.run()
