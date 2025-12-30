# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Bedrock Integration Agent - AgentCore Runtime Entrypoint
Provides text-to-SQL, relationship extraction, and query understanding via BedrockAgentCoreApp
"""
import json
import logging
from bedrock_agentcore import BedrockAgentCoreApp
from agent_logic import BedrockSemanticProcessor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create BedrockAgentCoreApp
app = BedrockAgentCoreApp()

# Initialize agent
agent = BedrockSemanticProcessor()


@app.entrypoint
def invoke(payload: dict) -> dict:
    """
    Handle incoming requests to Bedrock Integration Agent

    Supported actions:
    - text_to_sql: Convert natural language to SQL query
    - execute_sql: Execute SQL query against RDS
    - query_structured_data: Combined text-to-SQL and execution
    - extract_relationships: Extract semantic relationships from text
    - generate_embeddings: Generate Titan embeddings for text
    - understand_query: Semantic query understanding and expansion
    - health_check: Service health status
    """
    try:
        logger.info(f"Received payload: {json.dumps(payload)}")

        # Get action from payload
        action = payload.get('action') or payload.get('operation', 'extract_relationships')

        # Route to appropriate action
        if action == 'text_to_sql':
            query = payload.get('query', '')
            result = agent.text_to_sql(query)

        elif action == 'execute_sql':
            sql_query = payload.get('sql_query', '')
            max_rows = payload.get('max_rows', 100)
            result = agent.execute_sql(sql_query, max_rows)

        elif action == 'query_structured_data':
            query = payload.get('query', '')
            execute = payload.get('execute', True)
            result = agent.query_structured_data(query, execute)

        elif action == 'extract_relationships':
            text = payload.get('text', '')
            ctx = payload.get('context', {})
            result = agent.extract_complex_relationships(text, ctx)

        elif action == 'generate_embeddings':
            text = payload.get('text', '')
            result = agent.generate_embeddings(text)

        elif action == 'understand_query':
            query = payload.get('query', '')
            domain_context = payload.get('domain_context', {})
            result = agent.semantic_query_understanding(query, domain_context)

        elif action == 'health_check':
            result = agent.health_check()

        else:
            result = {
                'success': False,
                'error': f'Unknown action: {action}',
                'available_actions': [
                    'text_to_sql',
                    'execute_sql',
                    'query_structured_data',
                    'extract_relationships',
                    'generate_embeddings',
                    'understand_query',
                    'health_check'
                ]
            }

        logger.info(f"Action {action} completed: success={result.get('success', False)}")
        return result

    except Exception as e:
        logger.error(f"Error in bedrock integration: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'action': payload.get('action', 'unknown')
        }
