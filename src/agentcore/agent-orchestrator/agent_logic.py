# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Core orchestrator logic using Amazon Strands Framework
Coordinates between Neptune, OpenSearch, RDS, and Bedrock
"""
import json
import boto3
import os
import logging
import uuid
from typing import Dict, Any, Optional
from datetime import datetime
from strands import Agent, tool

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SemanticLayerOrchestrator:
    """Orchestrator agent that coordinates between all semantic layer services"""

    def __init__(self, execution_id: Optional[str] = None):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION', 'us-west-2'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.bedrock_agentcore = boto3.client('bedrock-agentcore', region_name=region)
        self.lambda_client = boto3.client('lambda', region_name=region)
        self.dynamodb = boto3.resource('dynamodb', region_name=region)

        # Execution tracking
        self.execution_id = execution_id or str(uuid.uuid4())
        self.executions_table = self.dynamodb.Table(os.environ.get('EXECUTIONS_TABLE', 'agent-executions'))
        self.progress_updates = []

        # Get Runtime ARNs from environment (for future use when other agents are migrated)
        self.reasoning_runtime_arn = os.environ.get('REASONING_RUNTIME_ARN', '')
        self.vector_runtime_arn = os.environ.get('VECTOR_RUNTIME_ARN', '')
        self.bedrock_runtime_arn = os.environ.get('BEDROCK_RUNTIME_ARN', '')

        # Get Lambda ARNs from environment (current - during transition)
        self.reasoning_lambda_arn = os.environ.get('REASONING_LAMBDA_ARN', '')
        self.vector_lambda_arn = os.environ.get('VECTOR_LAMBDA_ARN', '')
        self.bedrock_lambda_arn = os.environ.get('BEDROCK_LAMBDA_ARN', '')

        # Model configuration - Sonnet 4.5 with global endpoint
        self.claude_model = 'global.anthropic.claude-sonnet-4-5-20250929-v1:0'

        logger.info(f"Orchestrator initialized with execution_id: {self.execution_id}")

    def _invoke_lambda(self, function_arn: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Helper to invoke a Lambda function"""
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

    def _invoke_runtime(self, runtime_arn: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Helper to invoke an AgentCore Runtime (for future use when agents are migrated)"""
        try:
            logger.info(f"Invoking AgentCore Runtime: {runtime_arn}")

            # Generate a unique session ID for the runtime invocation
            session_id = str(uuid.uuid4())

            response = self.bedrock_agentcore.invoke_agent_runtime(
                runtimeArn=runtime_arn,
                sessionId=session_id,
                inputText=json.dumps(payload)
            )

            # Read the response stream
            result_text = ''
            if 'completion' in response:
                for event in response['completion']:
                    if 'chunk' in event:
                        chunk = event['chunk']
                        if 'bytes' in chunk:
                            result_text += chunk['bytes'].decode('utf-8')

            # Parse JSON result
            if result_text:
                return json.loads(result_text)

            return {'success': False, 'error': 'Empty response from runtime'}

        except Exception as e:
            logger.error(f"Error invoking Runtime {runtime_arn}: {e}")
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
                expr_attr_names['#result'] = 'result'
                expr_attr_values[':result'] = result

            if error is not None:
                update_expr += ', #error = :error'
                expr_attr_names['#error'] = 'error'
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
        """Convert natural language to SQL and optionally execute against the Northwind database.

        Use this when you need to:
        - Query structured data (customers, orders, products, employees, suppliers)
        - Get specific data points or aggregations
        - Answer questions requiring database queries

        The database contains:
        - customers: customer information and demographics
        - orders: order transactions and history
        - products: product catalog with prices and inventory
        - employees: employee data
        - suppliers: supplier information
        - categories: product categories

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
1. **Structured Data (RDS)**: Northwind database with customers, orders, products, employees, suppliers
2. **Unstructured Documents (OpenSearch)**: Product specifications, emails, quality reports, marketing materials
3. **Knowledge Graph (Neptune)**: Relationships between all entities (supplied_by, contains, placed, belongs_to, etc.)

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
