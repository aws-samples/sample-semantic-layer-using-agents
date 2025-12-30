# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Multi-Hop Reasoning Agent using Neptune and Bedrock
Performs graph traversal and complex reasoning across relationships
"""
import json
import boto3
import os
import logging
from typing import Dict, Any, List, Optional, Set
from datetime import datetime
from gremlin_python.driver import client, serializer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MultiHopReasoningAgent:
    """Agent for multi-hop reasoning across knowledge graphs"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.neptune_endpoint = os.environ.get('NEPTUNE_ENDPOINT', '')

        # Model - Use Nova Pro for graph queries, global Sonnet 4.5 for reasoning
        self.nova_model = 'us.amazon.nova-pro-v1:0'
        self.claude_model = 'global.anthropic.claude-sonnet-4-5-20250929-v1:0'

        # Initialize Neptune client
        self.neptune_client = self._init_neptune_client()

    def _init_neptune_client(self):
        """Initialize Neptune Gremlin client"""
        if not self.neptune_endpoint:
            logger.warning("Neptune endpoint not configured")
            return None

        try:
            # Format endpoint
            if ':' not in self.neptune_endpoint:
                neptune_url = f"wss://{self.neptune_endpoint}:8182/gremlin"
            else:
                host = self.neptune_endpoint.split(':')[0]
                neptune_url = f"wss://{host}:8182/gremlin"

            neptune_client = client.Client(
                neptune_url,
                'g',
                message_serializer=serializer.GraphSONSerializersV2d0()
            )

            logger.info(f"Neptune client initialized: {neptune_url}")
            return neptune_client

        except Exception as e:
            logger.error(f"Error initializing Neptune client: {e}")
            return None

    def query_graph(self, entity: str, relationship_type: str = None, depth: int = 2) -> Dict[str, Any]:
        """Query knowledge graph for entity relationships"""
        try:
            if not self.neptune_client:
                return {'success': False, 'error': 'Neptune client not initialized'}

            # Build Gremlin query
            if relationship_type:
                query = f"""
                g.V().has('name', '{entity}')
                 .outE('{relationship_type}').inV()
                 .path().by('name').by(label).limit(20)
                """
            else:
                query = f"""
                g.V().has('name', '{entity}')
                 .repeat(outE().inV().simplePath())
                 .times({depth})
                 .path().by('name').by(label).limit(20)
                """

            # Execute query
            result = self.neptune_client.submit(query).all().result()

            # Parse results
            relationships = []
            entities = set()

            for path in result:
                path_items = []
                for item in path.objects:
                    if isinstance(item, dict):
                        path_items.append(item.get('name', str(item)))
                    else:
                        path_items.append(str(item))

                if len(path_items) >= 3:
                    # Extract ALL edges from the path
                    # Path structure: [node0, edge0, node1, edge1, node2, ...]
                    for i in range(1, len(path_items) - 1, 2):  # Start at first edge, step by 2
                        relationships.append({
                            'from': path_items[i-1],
                            'relationship': path_items[i],
                            'to': path_items[i+1],
                            'full_path': path_items
                        })

                    # Extract ALL nodes from path (items at even indices: 0, 2, 4, ...)
                    for i in range(0, len(path_items), 2):
                        entities.add(path_items[i])

            return {
                'success': True,
                'entity': entity,
                'relationships': relationships,
                'entities': list(entities),
                'total_paths': len(result)
            }

        except Exception as e:
            logger.error(f"Error querying graph: {e}")
            return {'success': False, 'error': str(e)}

    def multi_hop_reasoning(self, query: str, max_hops: int = 4, strategy: str = 'semantic_guided') -> Dict[str, Any]:
        """Perform multi-hop reasoning using Bedrock and Neptune"""
        try:
            # Use Sonnet 4.5 to understand the query and plan reasoning
            system_prompt = """You are an expert reasoning agent working with a knowledge graph.
Analyze the query and identify:
1. Key entities to start from
2. Target concepts or entities to find
3. Types of relationships to explore
4. Reasoning strategy to use

Return JSON with: start_entities, target_concepts, relationship_types, reasoning_approach"""

            prompt = f"""
Query: {query}

Available graph data: Northwind database entities (Customer, Order, Product, Supplier, Employee, Category)
Max reasoning hops: {max_hops}

Plan the reasoning approach.
"""

            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 2000,
                "system": system_prompt,
                "messages": [{"role": "user", "content": prompt}]
            }

            response = self.bedrock.invoke_model(
                modelId=self.claude_model,
                body=json.dumps(body)
            )

            response_body = json.loads(response['body'].read())
            analysis_text = response_body['content'][0]['text']

            # Parse analysis
            try:
                analysis = json.loads(analysis_text)
            except:
                analysis = {
                    'start_entities': ['Customer'],
                    'target_concepts': ['Product'],
                    'relationship_types': ['purchases', 'ordered'],
                    'reasoning_approach': 'semantic_guided'
                }

            # Execute graph traversal
            reasoning_paths = []
            start_entities = analysis.get('start_entities', ['Customer'])

            for entity in start_entities[:3]:  # Limit to 3 start points
                graph_result = self.query_graph(entity, depth=max_hops)

                if graph_result['success']:
                    # Score each path's relevance to target concepts
                    for rel in graph_result['relationships']:
                        score = self._score_path_relevance(
                            rel,
                            analysis.get('target_concepts', [])
                        )

                        if score > 0.5:
                            reasoning_paths.append({
                                'path': rel['full_path'],
                                'relationship': rel,
                                'relevance_score': score,
                                'explanation': self._generate_path_explanation(rel, query)
                            })

            # Sort by relevance
            reasoning_paths.sort(key=lambda x: x['relevance_score'], reverse=True)

            return {
                'success': True,
                'query': query,
                'reasoning_paths': reasoning_paths[:10],  # Top 10 paths
                'total_paths_explored': len(reasoning_paths),
                'query_analysis': analysis,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in multi-hop reasoning: {e}")
            return {'success': False, 'error': str(e)}

    def _score_path_relevance(self, relationship: Dict, target_concepts: List[str]) -> float:
        """Score how relevant a path is to target concepts"""
        try:
            # Simple scoring based on entity matches
            score = 0.5  # Base score

            path_text = ' '.join(str(item) for item in relationship.get('full_path', []))

            for concept in target_concepts:
                if concept.lower() in path_text.lower():
                    score += 0.2

            return min(score, 1.0)

        except Exception as e:
            logger.error(f"Error scoring path: {e}")
            return 0.5

    def _generate_path_explanation(self, relationship: Dict, original_query: str) -> str:
        """Generate natural language explanation for a reasoning path"""
        try:
            path = relationship.get('full_path', [])
            if len(path) >= 3:
                return f"{path[0]} {path[1]} {path[2]}"
            return "Reasoning path found"

        except Exception as e:
            logger.error(f"Error generating explanation: {e}")
            return "Path explanation unavailable"

    def find_shortest_path(self, start_entity: str, end_entity: str, max_hops: int = 5) -> Dict[str, Any]:
        """Find shortest path between two entities"""
        try:
            if not self.neptune_client:
                return {'success': False, 'error': 'Neptune client not initialized'}

            query = f"""
            g.V().has('name', '{start_entity}')
             .repeat(outE().inV().simplePath())
             .until(has('name', '{end_entity}'))
             .path().by('name').by(label)
             .limit(1)
            """

            result = self.neptune_client.submit(query).all().result()

            if not result:
                return {
                    'success': True,
                    'path_found': False,
                    'message': f'No path found between {start_entity} and {end_entity}'
                }

            path = []
            for item in result[0].objects:
                if isinstance(item, dict):
                    path.append(item.get('name', str(item)))
                else:
                    path.append(str(item))

            return {
                'success': True,
                'path_found': True,
                'start_entity': start_entity,
                'end_entity': end_entity,
                'path': path,
                'hops': len(path) // 2
            }

        except Exception as e:
            logger.error(f"Error finding shortest path: {e}")
            return {'success': False, 'error': str(e)}

    def get_entity_neighbors(self, entity: str, relationship_types: List[str] = None) -> Dict[str, Any]:
        """Get direct neighbors of an entity"""
        try:
            if not self.neptune_client:
                return {'success': False, 'error': 'Neptune client not initialized'}

            if relationship_types:
                rel_filter = ", ".join([f"'{rt}'" for rt in relationship_types])
                query = f"""
                g.V().has('name', '{entity}')
                 .outE({rel_filter}).inV()
                 .dedup()
                 .values('name')
                 .limit(50)
                """
            else:
                query = f"""
                g.V().has('name', '{entity}')
                 .outE().inV()
                 .dedup()
                 .values('name')
                 .limit(50)
                """

            result = self.neptune_client.submit(query).all().result()

            neighbors = [str(item) for item in result]

            return {
                'success': True,
                'entity': entity,
                'neighbors': neighbors,
                'total_neighbors': len(neighbors)
            }

        except Exception as e:
            logger.error(f"Error getting neighbors: {e}")
            return {'success': False, 'error': str(e)}


def lambda_handler(event, context):
    """Lambda handler for multi-hop reasoning"""
    # Handle OPTIONS request for CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': ''
        }
    
    agent = MultiHopReasoningAgent()

    try:
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        action = body.get('action', 'multi_hop_reasoning')

        logger.info(f"Processing action: {action}")

        # Route to appropriate action
        if action == 'query_graph':
            entity = body.get('entity', '')
            relationship_type = body.get('relationship_type')
            depth = body.get('depth', 2)
            result = agent.query_graph(entity, relationship_type, depth)

        elif action == 'multi_hop_reasoning':
            query = body.get('query', '')
            max_hops = body.get('max_hops', 4)
            strategy = body.get('strategy', 'semantic_guided')
            result = agent.multi_hop_reasoning(query, max_hops, strategy)

        elif action == 'find_shortest_path':
            start_entity = body.get('start_entity', '')
            end_entity = body.get('end_entity', '')
            max_hops = body.get('max_hops', 5)
            result = agent.find_shortest_path(start_entity, end_entity, max_hops)

        elif action == 'get_neighbors':
            entity = body.get('entity', '')
            relationship_types = body.get('relationship_types')
            result = agent.get_entity_neighbors(entity, relationship_types)

        elif action == 'health_check':
            result = {
                'success': True,
                'service': 'Multi-Hop Reasoning Agent',
                'status': 'healthy',
                'neptune_configured': agent.neptune_client is not None,
                'models': {
                    'reasoning': agent.claude_model,
                    'graph_query': agent.nova_model
                },
                'available_actions': [
                    'query_graph',
                    'multi_hop_reasoning',
                    'find_shortest_path',
                    'get_neighbors'
                ],
                'timestamp': datetime.utcnow().isoformat()
            }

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

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps(result)
        }

    except Exception as e:
        logger.error(f"Error in multi-hop reasoning handler: {e}")
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps({
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            })
        }
