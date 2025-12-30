# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Agent Orchestrator using Amazon Strands Framework
Intelligently coordinates between Neptune, OpenSearch, RDS, and Bedrock
for complex multi-hop reasoning and cross-domain queries
"""
import json
import boto3
import os
import logging
import uuid
from typing import Dict, Any, List, Optional
from datetime import datetime
from decimal import Decimal
from strands import Agent, tool

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SemanticLayerOrchestrator:
    """Orchestrator agent that coordinates between all semantic layer services"""

    def __init__(self, execution_id: Optional[str] = None):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.lambda_client = boto3.client('lambda')
        self.dynamodb = boto3.resource('dynamodb')

        # Execution tracking
        self.execution_id = execution_id or str(uuid.uuid4())
        self.executions_table = self.dynamodb.Table(os.environ.get('EXECUTIONS_TABLE', 'agent-executions'))
        self.progress_updates = []

        # Get Lambda ARNs from environment
        self.reasoning_lambda_arn = os.environ.get('REASONING_LAMBDA_ARN', '')
        self.vector_lambda_arn = os.environ.get('VECTOR_LAMBDA_ARN', '')
        self.bedrock_lambda_arn = os.environ.get('BEDROCK_LAMBDA_ARN', '')

        # Model configuration - Sonnet 4.5 with global endpoint
        self.claude_model = 'global.anthropic.claude-sonnet-4-5-20250929-v1:0'

        logger.info(f"Orchestrator initialized with execution_id: {self.execution_id}")

    def _invoke_lambda(self, function_arn: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Helper to invoke another Lambda function"""
        try:
            logger.info(f"Invoking Lambda: {function_arn}")
            response = self.lambda_client.invoke(
                FunctionName=function_arn,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            result = json.loads(response['Payload'].read())

            # Handle API Gateway response format
            if 'body' in result:
                if isinstance(result['body'], str):
                    return json.loads(result['body'])
                return result['body']

            return result

        except Exception as e:
            logger.error(f"Error invoking Lambda {function_arn}: {e}")
            return {'success': False, 'error': str(e)}

    def _add_progress(self, message: str, tool_name: str = None, details: Dict[str, Any] = None):
        """Add a progress update and write to DynamoDB"""
        try:
            progress_entry = {
                'timestamp': datetime.utcnow().isoformat(),
                'message': message,
                'tool': tool_name,
                'details': details or {}
            }

            self.progress_updates.append(progress_entry)

            # Write to DynamoDB
            self.executions_table.update_item(
                Key={'execution_id': self.execution_id},
                UpdateExpression='SET progress = list_append(if_not_exists(progress, :empty_list), :new_progress), updated_at = :updated_at',
                ExpressionAttributeValues={
                    ':new_progress': [progress_entry],
                    ':empty_list': [],
                    ':updated_at': datetime.utcnow().isoformat()
                }
            )

            logger.info(f"Progress update: {message}")

        except Exception as e:
            logger.error(f"Error adding progress: {e}")
            # Don't fail execution if progress tracking fails

    def _update_execution_status(self, status: str, result: str = None, error: str = None):
        """Update execution status in DynamoDB"""
        try:
            update_expr = 'SET #status = :status, updated_at = :updated_at'
            expr_attr_names = {'#status': 'status'}
            expr_attr_values = {
                ':status': status,
                ':updated_at': datetime.utcnow().isoformat()
            }

            if result is not None:
                update_expr += ', #result = :result'
                expr_attr_names['#result'] = 'result'  # 'result' is a reserved keyword
                expr_attr_values[':result'] = result

            if error is not None:
                update_expr += ', #error = :error'
                expr_attr_names['#error'] = 'error'  # 'error' is also a reserved keyword
                expr_attr_values[':error'] = error

            if status in ['COMPLETED', 'FAILED']:
                update_expr += ', completed_at = :completed_at'
                expr_attr_values[':completed_at'] = datetime.utcnow().isoformat()

            self.executions_table.update_item(
                Key={'execution_id': self.execution_id},
                UpdateExpression=update_expr,
                ExpressionAttributeNames=expr_attr_names,
                ExpressionAttributeValues=expr_attr_values
            )

            logger.info(f"Updated execution status to: {status}")

        except Exception as e:
            logger.error(f"Error updating execution status: {e}")

    # Define tools for the agent

    @tool
    def query_graph(self, entity: str, depth: int = 2, relationship_type: str = None) -> dict:
        """Query the Neptune knowledge graph to find relationships and connections between entities.

        Use this when you need to:
        - Find how entities are connected
        - Explore relationships (supplied_by, belongs_to, contains, placed, etc.)
        - Discover paths between entities
        - Understand entity neighborhoods

        Args:
            entity: The entity name to query (e.g., "Queso Cabrales", "Maria Anders")
            depth: How many relationship hops to traverse (1-5, default 2)
            relationship_type: Optional filter for specific relationship types
        """
        try:
            self._add_progress(f"Querying knowledge graph for entity: {entity} (depth: {depth})", "query_graph", {"entity": entity, "depth": depth})

            payload = {
                'action': 'query_graph',
                'entity': entity,
                'depth': depth
            }
            if relationship_type:
                payload['relationship_type'] = relationship_type

            result = self._invoke_lambda(self.reasoning_lambda_arn, payload)

            self._add_progress(f"Found {result.get('total_paths', 0)} relationship paths", "query_graph")

            return {
                "status": "success",
                "content": [{
                    "json": result
                }]
            }
        except Exception as e:
            logger.error(f"Error in query_graph: {e}")
            self._add_progress(f"Error querying graph: {str(e)}", "query_graph")
            return {
                "status": "error",
                "content": [{"text": f"Error querying graph: {str(e)}"}]
            }

    @tool
    def semantic_search(self, query: str, index_name: str = "documents", limit: int = 5) -> dict:
        """Search unstructured documents and products using semantic similarity.

        Use this when you need to:
        - Find relevant documents by meaning, not just keywords
        - Search product descriptions semantically
        - Locate documents mentioning specific topics or concepts

        Args:
            query: Natural language search query
            index_name: Which index to search ("documents" or "products")
            limit: Maximum number of results to return
        """
        try:
            self._add_progress(f"Performing semantic search in {index_name} index", "semantic_search", {"query": query, "limit": limit})

            payload = {
                'action': 'semantic_search',
                'query': query,
                'index_name': index_name,
                'limit': limit,
                'similarity_threshold': 0.5
            }

            result = self._invoke_lambda(self.vector_lambda_arn, payload)

            self._add_progress(f"Found {result.get('total_results', 0)} semantic matches", "semantic_search")

            return {
                "status": "success",
                "content": [{
                    "json": result
                }]
            }
        except Exception as e:
            logger.error(f"Error in semantic_search: {e}")
            self._add_progress(f"Error in semantic search: {str(e)}", "semantic_search")
            return {
                "status": "error",
                "content": [{"text": f"Error performing semantic search: {str(e)}"}]
            }

    @tool
    def text_to_sql(self, natural_language_query: str, execute: bool = True) -> dict:
        """Convert natural language to SQL and optionally execute against the relational database.

        Use this when you need to:
        - Query structured data from the database
        - Get specific data points or aggregations
        - Answer questions requiring database queries


        Args:
            natural_language_query: The question in natural language
            execute: Whether to execute the query (default True)
        """
        try:
            self._add_progress(f"Converting natural language to SQL", "text_to_sql", {"query": natural_language_query})

            # First, generate SQL
            payload = {
                'action': 'text_to_sql',
                'query': natural_language_query
            }

            sql_result = self._invoke_lambda(self.bedrock_lambda_arn, payload)

            if not sql_result.get('success'):
                self._add_progress(f"Error generating SQL", "text_to_sql")
                return {
                    "status": "error",
                    "content": [{"text": f"Error generating SQL: {sql_result.get('error', 'Unknown error')}"}]
                }

            sql_query = sql_result.get('sql_query', '')
            self._add_progress(f"Generated SQL query", "text_to_sql", {"sql": sql_query[:100]})

            # Execute if requested
            if execute and sql_query:
                self._add_progress(f"Executing SQL query against database", "text_to_sql")

                execute_payload = {
                    'action': 'execute_sql',
                    'sql_query': sql_query
                }

                execute_result = self._invoke_lambda(self.bedrock_lambda_arn, execute_payload)

                self._add_progress(f"SQL query executed successfully", "text_to_sql")

                return {
                    "status": "success",
                    "content": [{
                        "json": {
                            "sql_query": sql_query,
                            "execution_result": execute_result
                        }
                    }]
                }

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "sql_query": sql_query,
                        "note": "Query not executed (execute=False)"
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error in text_to_sql: {e}")
            self._add_progress(f"Error in text_to_sql: {str(e)}", "text_to_sql")
            return {
                "status": "error",
                "content": [{"text": f"Error with SQL query: {str(e)}"}]
            }

    @tool
    def multi_hop_reasoning(self, reasoning_query: str, max_hops: int = 4) -> dict:
        """Perform complex multi-hop reasoning across the knowledge graph.

        Use this when you need to:
        - Trace supply chains (supplier → product → order → customer)
        - Find paths between entities
        - Discover complex relationships requiring multiple steps
        - Perform root cause analysis

        Args:
            reasoning_query: The complex question requiring multi-step reasoning
            max_hops: Maximum number of reasoning steps (1-8, default 4)
        """
        try:
            self._add_progress(f"Starting multi-hop reasoning (max hops: {max_hops})", "multi_hop_reasoning", {"query": reasoning_query})

            payload = {
                'action': 'multi_hop_reasoning',
                'query': reasoning_query,
                'max_hops': max_hops,
                'strategy': 'semantic_guided'
            }

            result = self._invoke_lambda(self.reasoning_lambda_arn, payload)

            self._add_progress(f"Completed multi-hop reasoning", "multi_hop_reasoning")

            return {
                "status": "success",
                "content": [{
                    "json": result
                }]
            }
        except Exception as e:
            logger.error(f"Error in multi_hop_reasoning: {e}")
            self._add_progress(f"Error in multi-hop reasoning: {str(e)}", "multi_hop_reasoning")
            return {
                "status": "error",
                "content": [{"text": f"Error in multi-hop reasoning: {str(e)}"}]
            }

    @tool
    def find_shortest_path(self, start_entity: str, end_entity: str, max_hops: int = 5) -> dict:
        """Find the shortest path between two entities in the knowledge graph.

        Use this when you need to:
        - Discover how two entities are connected
        - Find the minimum number of steps between entities
        - Understand relationship chains

        Args:
            start_entity: Starting entity name
            end_entity: Target entity name
            max_hops: Maximum path length to search (1-8, default 5)
        """
        try:
            self._add_progress(f"Finding shortest path from {start_entity} to {end_entity}", "find_shortest_path")

            payload = {
                'action': 'find_shortest_path',
                'start_entity': start_entity,
                'end_entity': end_entity,
                'max_hops': max_hops
            }

            result = self._invoke_lambda(self.reasoning_lambda_arn, payload)

            self._add_progress(f"Found path with {result.get('path_length', 0)} hops", "find_shortest_path")

            return {
                "status": "success",
                "content": [{
                    "json": result
                }]
            }
        except Exception as e:
            logger.error(f"Error in find_shortest_path: {e}")
            self._add_progress(f"Error finding shortest path: {str(e)}", "find_shortest_path")
            return {
                "status": "error",
                "content": [{"text": f"Error finding shortest path: {str(e)}"}]
            }

    def create_agent(self) -> Agent:
        """Create the Strands agent with all tools"""

        system_prompt = """You are an intelligent semantic layer orchestrator with access to multiple data sources and reasoning capabilities.

Your role is to help users query and understand data across:
1. **Structured Data (RDS)**: Relational database with business data (schema discovered automatically)
2. **Unstructured Documents (OpenSearch)**: Documents, specifications, emails, reports, and other unstructured content
3. **Knowledge Graph (Neptune)**: Relationships between all entities discovered from structured and unstructured sources

**Available Tools:**
- `query_graph`: Query Neptune to find entity relationships and connections
- `semantic_search`: Search documents and products using semantic similarity
- `text_to_sql`: Query structured database data with natural language
- `multi_hop_reasoning`: Perform complex multi-step reasoning across relationships
- `find_shortest_path`: Find how two entities are connected

**Best Practices:**
1. **Break down complex questions** into simpler sub-questions
2. **Choose the right tool** for each sub-question:
   - Use `text_to_sql` for quantitative data (counts, sums, aggregations)
   - Use `semantic_search` to find relevant documents or product descriptions
   - Use `query_graph` to explore relationships and connections
   - Use `multi_hop_reasoning` for supply chain tracing or complex paths
   - Use `find_shortest_path` to connect two specific entities

3. **Combine results intelligently**:
   - Cross-reference structured data with unstructured documents
   - Use graph relationships to provide context for database queries
   - Link entities discovered in documents to structured data

4. **Provide comprehensive answers**:
   - Cite your sources (database tables, documents, graph paths)
   - Explain the reasoning steps you took
   - Highlight connections between different data sources

**Example Workflow:**
For "Which products mentioned in customer complaints had quality issues?"
1. Use `semantic_search` on "documents" index with "customer complaints quality issues"
2. Extract product names from documents
3. Use `query_graph` to find related quality reports or supplier connections
4. Use `text_to_sql` to get product details from the database
5. Synthesize findings across all sources

Think step-by-step and use the appropriate tools to provide accurate, comprehensive answers."""

        # Create agent with all tools
        agent = Agent(
            system_prompt=system_prompt,
            tools=[
                self.query_graph,
                self.semantic_search,
                self.text_to_sql,
                self.multi_hop_reasoning,
                self.find_shortest_path
            ],
            name="SemanticLayerOrchestrator"
        )

        return agent


def lambda_handler(event, context):
    """Lambda handler for orchestrator agent - supports async execution tracking"""
    # Handle OPTIONS request for CORS preflight
    if event.get('httpMethod') == 'OPTIONS':
        return {
            'statusCode': 200,
            'headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,PUT,DELETE,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': ''
        }
    
    execution_id = None
    orchestrator = None
    start_time = datetime.utcnow()

    try:
        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        query = body.get('query', '')
        operation = body.get('operation', 'query')
        execution_id = body.get('execution_id')  # May be provided by Step Functions
        callback_url = body.get('callback_url')  # Optional webhook URL

        logger.info(f"Received {operation} operation with query: {query[:100] if query else 'N/A'}...")

        if operation == 'health_check':
            return {
                'statusCode': 200,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'success': True,
                    'service': 'Agent Orchestrator',
                    'status': 'healthy',
                    'framework': 'Amazon Strands',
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
                })
            }

        if not query:
            return {
                'statusCode': 400,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'success': False,
                    'error': 'Query parameter is required',
                    'timestamp': datetime.utcnow().isoformat()
                })
            }

        # Create orchestrator with execution tracking
        orchestrator = SemanticLayerOrchestrator(execution_id=execution_id)
        execution_id = orchestrator.execution_id  # Get the generated or provided ID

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
        orchestrator.executions_table.update_item(
            Key={'execution_id': execution_id},
            UpdateExpression='SET duration_seconds = :duration',
            ExpressionAttributeValues={
                ':duration': Decimal(str(duration_seconds))
            }
        )

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key'
            },
            'body': json.dumps({
                'success': True,
                'execution_id': execution_id,
                'query': query,
                'response': response_text,
                'framework': 'Amazon Strands',
                'model': 'claude-sonnet-4.5-global',
                'duration_seconds': duration_seconds,
                'timestamp': datetime.utcnow().isoformat()
            })
        }

    except Exception as e:
        logger.error(f"Error in orchestrator: {str(e)}", exc_info=True)

        # Update execution status to FAILED
        if orchestrator and execution_id:
            try:
                orchestrator._update_execution_status('FAILED', error=str(e))
                orchestrator._add_progress(f"Execution failed: {str(e)}", "system")
            except:
                pass

        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': False,
                'execution_id': execution_id,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            })
        }
