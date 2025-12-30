# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Vector Embeddings Agent - AgentCore Runtime Entrypoint
Provides semantic search and vector operations via BedrockAgentCoreApp
"""
import json
import logging
from bedrock_agentcore import BedrockAgentCoreApp
from agent_logic import VectorEmbeddingsAgent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create BedrockAgentCoreApp
app = BedrockAgentCoreApp()

# Initialize agent
agent = VectorEmbeddingsAgent()


@app.entrypoint
def invoke(payload: dict) -> dict:
    """
    Handle incoming requests to Vector Embeddings Agent

    Supported actions:
    - setup_index: Create OpenSearch index with vector support
    - index_document: Generate embedding and index document
    - semantic_search: Perform semantic search using vector similarity
    - hybrid_search: Hybrid search combining semantic and metadata filters
    - batch_index: Batch index multiple documents
    - index_s3_documents: Index all documents from S3 bucket
    - health_check: Service health status
    """
    try:
        logger.info(f"Received payload: {json.dumps(payload)}")

        # Get action from payload
        action = payload.get('action', 'semantic_search')

        # Route to appropriate action
        if action == 'setup_index':
            index_name = payload.get('index_name', 'semantic-documents')
            result = agent.setup_index(index_name)

        elif action == 'index_document':
            text = payload.get('text', '')
            metadata = payload.get('metadata', {})
            index_name = payload.get('index_name', 'semantic-documents')
            doc_id = payload.get('doc_id')
            result = agent.index_document(text, metadata, index_name, doc_id)

        elif action == 'semantic_search':
            query = payload.get('query', '')
            limit = payload.get('limit', 5)
            similarity_threshold = payload.get('similarity_threshold', 0.7)
            index_name = payload.get('index_name', 'semantic-documents')
            result = agent.semantic_search(query, limit, similarity_threshold, index_name)

        elif action == 'hybrid_search':
            query = payload.get('query', '')
            filters = payload.get('filters', {})
            limit = payload.get('limit', 10)
            index_name = payload.get('index_name', 'semantic-documents')
            result = agent.hybrid_search(query, filters, limit, index_name)

        elif action == 'batch_index':
            documents = payload.get('documents', [])
            index_name = payload.get('index_name', 'semantic-documents')
            result = agent.batch_index_documents(documents, index_name)

        elif action == 'index_s3_documents':
            prefix = payload.get('prefix', 'documents/')
            index_name = payload.get('index_name', 'semantic-documents')
            result = agent.index_s3_documents(prefix, index_name)

        elif action == 'health_check':
            result = agent.health_check()

        else:
            result = {
                'success': False,
                'error': f'Unknown action: {action}',
                'available_actions': [
                    'setup_index',
                    'index_document',
                    'semantic_search',
                    'hybrid_search',
                    'batch_index',
                    'index_s3_documents',
                    'health_check'
                ]
            }

        logger.info(f"Action {action} completed: success={result.get('success', False)}")
        return result

    except Exception as e:
        logger.error(f"Error in vector embeddings: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'action': payload.get('action', 'unknown')
        }
