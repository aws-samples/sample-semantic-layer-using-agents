# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Multi-Hop Reasoning Agent - AgentCore Runtime Entrypoint
Provides graph traversal and complex reasoning via BedrockAgentCoreApp
"""
import json
import logging
from bedrock_agentcore import BedrockAgentCoreApp
from agent_logic import MultiHopReasoningAgent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create BedrockAgentCoreApp
app = BedrockAgentCoreApp()

# Initialize agent
agent = MultiHopReasoningAgent()


@app.entrypoint
def invoke(payload: dict) -> dict:
    """
    Handle incoming requests to Multi-Hop Reasoning Agent

    Supported actions:
    - query_graph: Query knowledge graph for entity relationships
    - multi_hop_reasoning: Perform multi-hop reasoning using Bedrock and Neptune
    - find_shortest_path: Find shortest path between two entities
    - get_neighbors: Get direct neighbors of an entity
    - health_check: Service health status
    """
    try:
        logger.info(f"Received payload: {json.dumps(payload)}")

        # Get action from payload
        action = payload.get('action', 'multi_hop_reasoning')

        # Route to appropriate action
        if action == 'query_graph':
            entity = payload.get('entity', '')
            relationship_type = payload.get('relationship_type')
            depth = payload.get('depth', 2)
            result = agent.query_graph(entity, relationship_type, depth)

        elif action == 'multi_hop_reasoning':
            query = payload.get('query', '')
            max_hops = payload.get('max_hops', 4)
            strategy = payload.get('strategy', 'semantic_guided')
            result = agent.multi_hop_reasoning(query, max_hops, strategy)

        elif action == 'find_shortest_path':
            start_entity = payload.get('start_entity', '')
            end_entity = payload.get('end_entity', '')
            max_hops = payload.get('max_hops', 5)
            result = agent.find_shortest_path(start_entity, end_entity, max_hops)

        elif action == 'get_neighbors':
            entity = payload.get('entity', '')
            relationship_types = payload.get('relationship_types')
            result = agent.get_entity_neighbors(entity, relationship_types)

        elif action == 'health_check':
            result = agent.health_check()

        else:
            result = {
                'success': False,
                'error': f'Unknown action: {action}',
                'available_actions': [
                    'query_graph',
                    'multi_hop_reasoning',
                    'find_shortest_path',
                    'get_neighbors',
                    'health_check'
                ]
            }

        logger.info(f"Action {action} completed: success={result.get('success', False)}")
        return result

    except Exception as e:
        logger.error(f"Error in multi-hop reasoning: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'action': payload.get('action', 'unknown')
        }
