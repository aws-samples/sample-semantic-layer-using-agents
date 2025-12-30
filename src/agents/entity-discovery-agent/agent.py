# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Entity Type Discovery Agent

This agent automatically discovers entity types from unstructured documents.
It analyzes sample documents to identify what kinds of entities appear in the data,
then generates extraction prompts for each discovered entity type.

The agent:
1. Samples documents from S3 to understand content
2. Queries structured schema to understand existing entity types
3. Extracts entity patterns from unstructured content
4. Generates custom extraction prompts for each entity type
5. Creates a unified entity type catalog

Deployed on Amazon Bedrock AgentCore Runtime
Framework: Strands
Model: Claude Sonnet 4.5
"""

import boto3
import json
import os
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
from strands import Agent, tool

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class EntityDiscoveryAgent:
    """Agent for discovering entity types from unstructured documents"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION', 'us-west-2'))

        self.s3_client = boto3.client('s3', region_name=region)
        self.glue_client = boto3.client('glue', region_name=region)
        self.lambda_client = boto3.client('lambda', region_name=region)

        # Configuration from environment
        self.data_bucket = os.environ.get('DATA_BUCKET', '')
        self.unstructured_prefix = os.environ.get('UNSTRUCTURED_PREFIX', 'unstructured/')
        self.schema_discovery_function = os.environ.get('SCHEMA_DISCOVERY_FUNCTION', '')
        self.glue_catalog_database = os.environ.get('GLUE_CATALOG_DATABASE', '')

    @tool
    def get_structured_entity_types(self, database_name: str) -> dict:
        """Get entity types from the structured database schema.

        This provides context about what entities already exist in structured data,
        helping identify corresponding entities in unstructured content.

        Args:
            database_name: Name of the Glue Catalog database

        Returns:
            Dictionary containing:
            - entity_types: List of entity types (table names)
            - attributes: Key attributes for each entity type
            - relationships: How entities relate to each other
        """
        try:
            logger.info(f"Fetching structured entity types from database: {database_name}")

            # Invoke Schema Discovery Proxy to get structured schema
            payload = {
                'database_name': database_name,
                'action': 'full_analysis'
            }

            response = self.lambda_client.invoke(
                FunctionName=self.schema_discovery_function,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            result = json.loads(response['Payload'].read())

            if result.get('statusCode') != 200:
                return {
                    "status": "error",
                    "content": [{"text": f"Failed to fetch schema: {result}"}]
                }

            body = json.loads(result['body'])
            schema_result = body.get('result', {})

            # Extract entity types from schema
            entity_types = []
            if 'tables' in schema_result:
                for table in schema_result['tables']:
                    entity_type = {
                        'name': table.get('table_name', ''),
                        'attributes': [col.get('column_name') for col in table.get('columns', [])],
                        'primary_key': table.get('primary_key'),
                        'description': table.get('description', '')
                    }
                    entity_types.append(entity_type)

            relationships = schema_result.get('relationships', [])

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "entity_types": entity_types,
                        "relationships": relationships,
                        "total_entities": len(entity_types)
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error fetching structured entity types: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    @tool
    def sample_unstructured_documents(self, bucket: str, prefix: str, sample_size: int = 10) -> dict:
        """Sample documents from S3 to understand unstructured content.

        Reads a sample of documents to analyze what content exists and what
        entity types might be present.

        Args:
            bucket: S3 bucket name
            prefix: S3 prefix/folder path
            sample_size: Number of documents to sample (default 10)

        Returns:
            Dictionary containing:
            - documents: List of sampled document metadata and snippets
            - total_documents: Total number of documents available
            - file_types: Types of files found
        """
        try:
            logger.info(f"Sampling documents from s3://{bucket}/{prefix}")

            # List objects in the bucket
            response = self.s3_client.list_objects_v2(
                Bucket=bucket,
                Prefix=prefix,
                MaxKeys=100
            )

            if 'Contents' not in response:
                return {
                    "status": "success",
                    "content": [{
                        "json": {
                            "documents": [],
                            "total_documents": 0,
                            "message": "No documents found"
                        }
                    }]
                }

            all_objects = response['Contents']
            total_documents = len(all_objects)

            # Filter out directories and select sample
            files = [obj for obj in all_objects if not obj['Key'].endswith('/')]
            sample_files = files[:sample_size]

            documents = []
            file_types = set()

            for obj in sample_files:
                key = obj['Key']
                file_extension = key.split('.')[-1].lower() if '.' in key else 'unknown'
                file_types.add(file_extension)

                # Get file metadata and first 2000 characters
                try:
                    file_obj = self.s3_client.get_object(Bucket=bucket, Key=key)
                    content = file_obj['Body'].read()

                    # Try to decode as text
                    try:
                        text_content = content.decode('utf-8')
                        snippet = text_content[:2000]
                    except UnicodeDecodeError:
                        snippet = f"[Binary file: {file_extension}]"

                    documents.append({
                        'key': key,
                        'size': obj['Size'],
                        'file_type': file_extension,
                        'snippet': snippet,
                        'last_modified': obj['LastModified'].isoformat()
                    })

                except Exception as e:
                    logger.warning(f"Could not read {key}: {e}")
                    continue

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "documents": documents,
                        "total_documents": total_documents,
                        "sampled_documents": len(documents),
                        "file_types": list(file_types)
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error sampling documents: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    @tool
    def extract_entity_patterns(self, document_samples: List[Dict], structured_entities: List[Dict]) -> dict:
        """Analyze document samples to identify entity patterns.

        Uses the document content and structured entity knowledge to identify:
        - What entity types appear in unstructured content
        - Common attributes and patterns for each entity type
        - Relationships between entities mentioned in documents

        Args:
            document_samples: List of document samples with content snippets
            structured_entities: Entity types from structured database

        Returns:
            Dictionary containing:
            - discovered_entities: Entity types found in documents
            - entity_attributes: Common attributes for each entity type
            - entity_patterns: Patterns and examples for each entity type
            - cross_references: How document entities relate to structured entities
        """
        try:
            logger.info(f"Analyzing {len(document_samples)} document samples for entity patterns")

            # Build analysis prompt
            structured_entity_names = [e.get('name', '') for e in structured_entities]

            analysis = {
                'structured_entities': structured_entity_names,
                'document_analysis': []
            }

            # Analyze each document sample
            for doc in document_samples:
                snippet = doc.get('snippet', '')

                # Look for entity mentions
                # This is a simplified pattern matching - in production would use NER
                doc_analysis = {
                    'file': doc.get('key', ''),
                    'file_type': doc.get('file_type', ''),
                    'entity_mentions': [],
                    'potential_new_entities': []
                }

                # Check for mentions of structured entities
                for entity_name in structured_entity_names:
                    # Simple case-insensitive search
                    if entity_name.lower() in snippet.lower():
                        doc_analysis['entity_mentions'].append(entity_name)

                # Look for potential entity patterns (capitalized words, IDs, etc.)
                # This is simplified - real implementation would use NLP
                words = snippet.split()
                capitalized = [w for w in words if w and w[0].isupper() and len(w) > 2]
                if capitalized:
                    doc_analysis['potential_new_entities'] = list(set(capitalized))[:10]

                analysis['document_analysis'].append(doc_analysis)

            # Aggregate findings
            all_mentions = set()
            all_potential = set()

            for doc_analysis in analysis['document_analysis']:
                all_mentions.update(doc_analysis['entity_mentions'])
                all_potential.update(doc_analysis['potential_new_entities'])

            discovered_entities = {
                'confirmed_entities': list(all_mentions),
                'potential_entities': list(all_potential)[:20],  # Limit to top 20
                'total_documents_analyzed': len(document_samples),
                'entity_coverage': {
                    entity: sum(1 for d in analysis['document_analysis'] if entity in d['entity_mentions'])
                    for entity in all_mentions
                }
            }

            return {
                "status": "success",
                "content": [{
                    "json": discovered_entities
                }]
            }

        except Exception as e:
            logger.error(f"Error extracting entity patterns: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    @tool
    def generate_extraction_prompts(self, entity_patterns: Dict, structured_entities: List[Dict]) -> dict:
        """Generate custom entity extraction prompts for each discovered entity type.

        Creates specialized prompts that can be used to extract entities from
        unstructured documents, leveraging both the document patterns and
        structured schema knowledge.

        Args:
            entity_patterns: Discovered entity patterns from documents
            structured_entities: Entity types from structured database

        Returns:
            Dictionary containing:
            - extraction_prompts: Custom prompts for each entity type
            - entity_schemas: Expected attributes for each entity type
            - relationship_patterns: How to identify relationships
        """
        try:
            logger.info("Generating extraction prompts for discovered entities")

            extraction_config = {
                'entity_extractors': [],
                'relationship_extractors': [],
                'metadata': {
                    'generated_at': datetime.utcnow().isoformat(),
                    'total_entity_types': 0
                }
            }

            # Create extractors for confirmed entities
            confirmed = entity_patterns.get('confirmed_entities', [])

            for entity_type in confirmed:
                # Find corresponding structured entity
                structured_entity = next(
                    (e for e in structured_entities if e.get('name', '').lower() == entity_type.lower()),
                    None
                )

                if structured_entity:
                    attributes = structured_entity.get('attributes', [])

                    extractor = {
                        'entity_type': entity_type,
                        'source': 'structured_schema',
                        'attributes': attributes,
                        'extraction_prompt': f"""Extract all {entity_type} entities from the document.

For each {entity_type}, extract the following attributes:
{chr(10).join(f"- {attr}" for attr in attributes)}

Return results as a JSON array of objects with these attributes.
If an attribute is not found, use null.

Example format:
[
  {{{chr(10).join(f'    "{attr}": "value"' for attr in attributes[:3])}
  }}
]
""",
                        'validation_rules': {
                            'required_attributes': [attributes[0]] if attributes else [],
                            'unique_key': structured_entity.get('primary_key')
                        }
                    }

                    extraction_config['entity_extractors'].append(extractor)

            # Create extractors for potential new entities
            potential = entity_patterns.get('potential_entities', [])[:5]  # Limit to top 5

            for entity_type in potential:
                extractor = {
                    'entity_type': entity_type,
                    'source': 'document_discovery',
                    'attributes': ['name', 'context', 'mentions'],
                    'extraction_prompt': f"""Extract all mentions of {entity_type} from the document.

For each mention, extract:
- name: The entity name or identifier
- context: Surrounding text providing context
- mentions: Other related entities or attributes mentioned nearby

Return as JSON array.
"""
                }

                extraction_config['entity_extractors'].append(extractor)

            extraction_config['metadata']['total_entity_types'] = len(extraction_config['entity_extractors'])

            return {
                "status": "success",
                "content": [{
                    "json": extraction_config
                }]
            }

        except Exception as e:
            logger.error(f"Error generating extraction prompts: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    def create_agent(self) -> Agent:
        """Create the Entity Discovery Strands agent"""

        system_prompt = """You are an intelligent Entity Type Discovery agent.

Your role is to analyze unstructured documents and discover what entity types exist in the data.

**Your Process:**
1. First, understand what entity types exist in the structured database
2. Sample unstructured documents to see what content is available
3. Analyze documents to identify entity patterns and types
4. Generate extraction prompts for each discovered entity type

**Key Capabilities:**
- You can identify both entities that match structured schema AND new entity types
- You understand relationships between entities across structured and unstructured data
- You generate practical extraction prompts that can be used by downstream systems

**Best Practices:**
- Always start by understanding the structured schema context
- Sample enough documents to get a representative view
- Look for entity patterns, not just keywords
- Generate clear, actionable extraction prompts

Think step-by-step and use your tools systematically."""

        agent = Agent(
            system_prompt=system_prompt,
            tools=[
                self.get_structured_entity_types,
                self.sample_unstructured_documents,
                self.extract_entity_patterns,
                self.generate_extraction_prompts
            ],
            name="EntityDiscoveryAgent"
        )

        return agent


def handler(event: Dict[str, Any]) -> Dict[str, Any]:
    """AgentCore Runtime handler"""
    try:
        # Parse input
        if isinstance(event, str):
            event = json.loads(event)

        logger.info(f"Entity Discovery Agent invoked with event: {json.dumps(event)[:200]}")

        # Create agent
        discovery_agent = EntityDiscoveryAgent()
        agent = discovery_agent.create_agent()

        # Build query from event
        database_name = event.get('database_name', event.get('glue_catalog_database', ''))
        bucket = event.get('data_bucket', discovery_agent.data_bucket)
        prefix = event.get('unstructured_prefix', discovery_agent.unstructured_prefix)
        action = event.get('action', 'discover_entities')

        if action == 'discover_entities':
            query = f"""Discover entity types from unstructured documents.

Database: {database_name}
S3 Bucket: {bucket}
S3 Prefix: {prefix}

Follow this process:
1. Get structured entity types from the database schema
2. Sample documents from S3 to understand what content exists
3. Analyze the documents to identify entity patterns
4. Generate extraction prompts for each entity type

Provide a comprehensive entity discovery report."""
        else:
            query = event.get('query', 'Discover entity types from the data.')

        # Invoke agent
        response = agent(query)

        return {
            'success': True,
            'result': str(response),
            'timestamp': datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in Entity Discovery Agent: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'timestamp': datetime.utcnow().isoformat()
        }


# For AgentCore Runtime
if __name__ == "__main__":
    import os
    # AgentCore will call the handler function
    pass
