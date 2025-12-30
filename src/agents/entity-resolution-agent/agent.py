# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Entity Resolution Agent

This agent resolves entity mentions from unstructured documents to canonical entities
in the structured database. It handles:
- Entity matching and disambiguation
- Similarity scoring
- Confidence-based resolution
- Neptune graph link creation

The agent:
1. Gets discovered entity types from Entity Discovery Agent
2. Searches structured database for potential matches
3. Calculates similarity scores using multiple signals
4. Makes resolution decisions with confidence scores
5. Creates resolved entity links in Neptune

Deployed on Amazon Bedrock AgentCore Runtime
Framework: Strands
Model: Claude Sonnet 4.5
"""

import boto3
import json
import os
import logging
import re
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from strands import Agent, tool

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def validate_sql_identifier(identifier: str) -> str:
    """
    Validate SQL identifiers (table/column names) to prevent SQL injection.
    Only allows alphanumeric characters and underscores, starting with letter or underscore.
    """
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', identifier):
        raise ValueError(f"Invalid SQL identifier: {identifier}")
    return identifier


class EntityResolutionAgent:
    """Agent for resolving entity mentions to canonical entities"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION', 'us-west-2'))

        self.lambda_client = boto3.client('lambda', region_name=region)
        self.rds_data = boto3.client('rds-data', region_name=region)
        self.secretsmanager = boto3.client('secretsmanager', region_name=region)

        # Configuration from environment
        self.entity_discovery_function = os.environ.get('ENTITY_DISCOVERY_FUNCTION', '')
        self.glue_catalog_database = os.environ.get('GLUE_CATALOG_DATABASE', '')
        self.data_bucket = os.environ.get('DATA_BUCKET', '')
        self.rds_cluster_arn = os.environ.get('RDS_CLUSTER_ARN', '')
        self.rds_secret_arn = os.environ.get('RDS_SECRET_ARN', '')
        self.database_name = os.environ.get('DATABASE_NAME', 'postgres')

    @tool
    def get_entity_catalog(self, database_name: str, data_bucket: str) -> dict:
        """Get the entity catalog from Entity Discovery Agent.

        Retrieves the list of discovered entity types and their extraction specifications.

        Args:
            database_name: Name of the Glue Catalog database
            data_bucket: S3 bucket containing unstructured data

        Returns:
            Dictionary containing:
            - entity_types: List of discovered entity types
            - extractors: Extraction specifications for each type
            - structured_entities: Entities from structured schema
        """
        try:
            logger.info(f"Fetching entity catalog from Entity Discovery Agent")

            payload = {
                'database_name': database_name,
                'data_bucket': data_bucket,
                'unstructured_prefix': 'unstructured/'
            }

            response = self.lambda_client.invoke(
                FunctionName=self.entity_discovery_function,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            result = json.loads(response['Payload'].read())

            if result.get('statusCode') != 200:
                return {
                    "status": "error",
                    "content": [{"text": f"Failed to fetch entity catalog: {result}"}]
                }

            body = json.loads(result['body'])
            entity_info = body.get('result', {})

            # Extract structured entity types
            extractors = entity_info.get('entity_extractors', [])
            structured_entities = [e for e in extractors if e.get('source') == 'structured_schema']

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "entity_extractors": extractors,
                        "structured_entities": structured_entities,
                        "total_types": len(extractors)
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error fetching entity catalog: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    @tool
    def search_structured_entities(self, entity_type: str, search_text: str, limit: int = 10) -> dict:
        """Search for entities in the structured database.

        Searches the database for entities matching the search text.

        Args:
            entity_type: Type of entity to search for (table name)
            search_text: Text to search for in entity names/attributes
            limit: Maximum number of results (default 10)

        Returns:
            Dictionary containing:
            - matches: List of matching entities with attributes
            - match_count: Number of matches found
        """
        try:
            logger.info(f"Searching for {entity_type} entities matching: {search_text}")

            # Build search query
            # Try common name columns
            name_columns = ['name', 'company_name', 'product_name', 'title', 'full_name']

            # Get table schema first
            # Validate entity type to prevent SQL injection
            validated_entity_type = validate_sql_identifier(entity_type.lower())
            schema_query = f"""
                SELECT column_name
                FROM information_schema.columns
                WHERE table_name = '{validated_entity_type}'
            """  # nosec B608

            schema_response = self.rds_data.execute_statement(
                resourceArn=self.rds_cluster_arn,
                secretArn=self.rds_secret_arn,
                database=self.database_name,
                sql=schema_query
            )

            columns = []
            for record in schema_response.get('records', []):
                if record and 'stringValue' in record[0]:
                    columns.append(record[0]['stringValue'])

            # Find name-like column
            name_col = None
            for col in columns:
                if any(pattern in col.lower() for pattern in name_columns):
                    name_col = col
                    break

            if not name_col:
                # Use first column as fallback
                name_col = columns[0] if columns else 'id'

            # Validate column name and limit to prevent SQL injection
            validated_name_col = validate_sql_identifier(name_col)
            validated_limit = int(limit)  # Ensure limit is an integer

            # Build search query with ILIKE for case-insensitive partial matching
            # Use parameterized query for search_text to prevent SQL injection
            search_query = f"""
                SELECT *
                FROM {validated_entity_type}
                WHERE {validated_name_col} ILIKE :search_pattern
                LIMIT {validated_limit}
            """  # nosec B608

            response = self.rds_data.execute_statement(
                resourceArn=self.rds_cluster_arn,
                secretArn=self.rds_secret_arn,
                database=self.database_name,
                sql=search_query,
                parameters=[
                    {'name': 'search_pattern', 'value': {'stringValue': f'%{search_text}%'}}
                ]
            )

            # Parse results
            matches = []
            for record in response.get('records', []):
                entity_data = {}
                for i, col in enumerate(columns):
                    if i < len(record):
                        field = record[i]
                        if 'stringValue' in field:
                            entity_data[col] = field['stringValue']
                        elif 'longValue' in field:
                            entity_data[col] = field['longValue']
                        elif 'isNull' in field:
                            entity_data[col] = None

                matches.append(entity_data)

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "matches": matches,
                        "match_count": len(matches),
                        "entity_type": entity_type,
                        "search_text": search_text
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error searching structured entities: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    @tool
    def calculate_similarity(self, mention: str, candidates: List[Dict[str, Any]]) -> dict:
        """Calculate similarity scores between an entity mention and candidate entities.

        Uses multiple signals:
        - String similarity (exact, partial, fuzzy)
        - Attribute matching
        - Context similarity

        Args:
            mention: Entity mention text from document
            candidates: List of candidate entities from structured database

        Returns:
            Dictionary containing:
            - scored_candidates: Candidates with similarity scores
            - best_match: Highest scoring candidate
            - confidence: Confidence in best match (0-1)
        """
        try:
            logger.info(f"Calculating similarity for mention: {mention}")

            mention_lower = mention.lower().strip()
            scored_candidates = []

            for candidate in candidates:
                score = 0.0
                matching_signals = []

                # Get candidate name (try common name fields)
                candidate_name = None
                for name_field in ['name', 'company_name', 'product_name', 'title']:
                    if name_field in candidate:
                        candidate_name = str(candidate[name_field])
                        break

                if not candidate_name:
                    continue

                candidate_name_lower = candidate_name.lower().strip()

                # Signal 1: Exact match
                if mention_lower == candidate_name_lower:
                    score += 100
                    matching_signals.append("exact_match")

                # Signal 2: Partial match (mention in candidate or vice versa)
                elif mention_lower in candidate_name_lower:
                    score += 80
                    matching_signals.append("mention_in_candidate")
                elif candidate_name_lower in mention_lower:
                    score += 70
                    matching_signals.append("candidate_in_mention")

                # Signal 3: Word overlap
                mention_words = set(mention_lower.split())
                candidate_words = set(candidate_name_lower.split())
                common_words = mention_words & candidate_words

                if common_words:
                    overlap_ratio = len(common_words) / max(len(mention_words), len(candidate_words))
                    score += overlap_ratio * 50
                    matching_signals.append(f"word_overlap_{len(common_words)}")

                # Signal 4: Character similarity (simple Levenshtein-like)
                max_len = max(len(mention_lower), len(candidate_name_lower))
                if max_len > 0:
                    # Simple character difference ratio
                    common_prefix_len = 0
                    for i in range(min(len(mention_lower), len(candidate_name_lower))):
                        if mention_lower[i] == candidate_name_lower[i]:
                            common_prefix_len += 1
                        else:
                            break

                    if common_prefix_len > 0:
                        score += (common_prefix_len / max_len) * 30
                        matching_signals.append(f"prefix_match_{common_prefix_len}")

                scored_candidates.append({
                    'candidate': candidate,
                    'candidate_name': candidate_name,
                    'score': score,
                    'matching_signals': matching_signals
                })

            # Sort by score
            scored_candidates.sort(key=lambda x: x['score'], reverse=True)

            # Calculate confidence based on score distribution
            if not scored_candidates:
                confidence = 0.0
                best_match = None
            elif len(scored_candidates) == 1:
                confidence = min(scored_candidates[0]['score'] / 100, 1.0)
                best_match = scored_candidates[0]
            else:
                # Confidence is higher when there's a clear winner
                top_score = scored_candidates[0]['score']
                second_score = scored_candidates[1]['score']

                if top_score > 90:
                    confidence = 0.95
                elif top_score > 70 and (top_score - second_score) > 20:
                    confidence = 0.85
                elif top_score > 50:
                    confidence = 0.70
                else:
                    confidence = 0.50

                best_match = scored_candidates[0]

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "mention": mention,
                        "scored_candidates": scored_candidates[:5],  # Top 5
                        "best_match": best_match,
                        "confidence": confidence,
                        "total_candidates": len(scored_candidates)
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error calculating similarity: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    @tool
    def resolve_entities_batch(self, entity_mentions: List[Dict[str, str]], confidence_threshold: float = 0.7) -> dict:
        """Resolve a batch of entity mentions to canonical entities.

        For each mention:
        1. Search structured database for candidates
        2. Calculate similarity scores
        3. Make resolution decision based on confidence
        4. Return resolved entities with confidence scores

        Args:
            entity_mentions: List of entity mentions with type and text
                [{"type": "Product", "text": "Chai", "source": "doc_123"}, ...]
            confidence_threshold: Minimum confidence for automatic resolution (default 0.7)

        Returns:
            Dictionary containing:
            - resolutions: List of resolved entities
            - unresolved: Mentions that couldn't be resolved automatically
            - stats: Resolution statistics
        """
        try:
            logger.info(f"Resolving batch of {len(entity_mentions)} entity mentions")

            resolutions = []
            unresolved = []

            for mention_item in entity_mentions:
                entity_type = mention_item.get('type', '')
                mention_text = mention_item.get('text', '')
                source = mention_item.get('source', '')

                # Search for candidates
                search_result = self.search_structured_entities(entity_type, mention_text, limit=10)

                if search_result.get('status') != 'success':
                    unresolved.append({
                        'mention': mention_item,
                        'reason': 'search_failed'
                    })
                    continue

                candidates = search_result['content'][0]['json'].get('matches', [])

                if not candidates:
                    unresolved.append({
                        'mention': mention_item,
                        'reason': 'no_candidates'
                    })
                    continue

                # Calculate similarity
                similarity_result = self.calculate_similarity(mention_text, candidates)

                if similarity_result.get('status') != 'success':
                    unresolved.append({
                        'mention': mention_item,
                        'reason': 'similarity_calculation_failed'
                    })
                    continue

                best_match = similarity_result['content'][0]['json'].get('best_match')
                confidence = similarity_result['content'][0]['json'].get('confidence', 0.0)

                if confidence >= confidence_threshold:
                    resolutions.append({
                        'mention': mention_item,
                        'resolved_entity': best_match['candidate'],
                        'resolved_entity_name': best_match['candidate_name'],
                        'confidence': confidence,
                        'score': best_match['score'],
                        'matching_signals': best_match['matching_signals']
                    })
                else:
                    unresolved.append({
                        'mention': mention_item,
                        'reason': 'low_confidence',
                        'confidence': confidence,
                        'best_candidate': best_match
                    })

            stats = {
                'total_mentions': len(entity_mentions),
                'resolved_count': len(resolutions),
                'unresolved_count': len(unresolved),
                'resolution_rate': len(resolutions) / len(entity_mentions) if entity_mentions else 0
            }

            return {
                "status": "success",
                "content": [{
                    "json": {
                        "resolutions": resolutions,
                        "unresolved": unresolved,
                        "stats": stats
                    }
                }]
            }

        except Exception as e:
            logger.error(f"Error resolving entity batch: {e}")
            return {
                "status": "error",
                "content": [{"text": f"Error: {str(e)}"}]
            }

    def create_agent(self) -> Agent:
        """Create the Entity Resolution Strands agent"""

        system_prompt = """You are an intelligent Entity Resolution agent.

Your role is to match entity mentions from unstructured documents to canonical entities in the structured database.

**Your Process:**
1. Get the entity catalog to understand what entity types exist
2. For each entity mention, search the structured database for potential matches
3. Calculate similarity scores using multiple signals (exact match, partial match, word overlap, etc.)
4. Make resolution decisions based on confidence scores
5. Return resolved entities with confidence scores and unresolved mentions for human review

**Key Capabilities:**
- You can handle ambiguous mentions by scoring multiple candidates
- You understand different matching signals (exact, partial, fuzzy)
- You provide confidence scores for all resolutions
- You flag low-confidence matches for human review

**Best Practices:**
- Always search with reasonable limits (5-10 candidates)
- Consider multiple matching signals, not just exact matches
- Use confidence thresholds appropriately (0.7+ for automatic resolution)
- Provide clear reasoning for resolution decisions

Think step-by-step and use your tools systematically."""

        agent = Agent(
            system_prompt=system_prompt,
            tools=[
                self.get_entity_catalog,
                self.search_structured_entities,
                self.calculate_similarity,
                self.resolve_entities_batch
            ],
            name="EntityResolutionAgent"
        )

        return agent


def handler(event: Dict[str, Any]) -> Dict[str, Any]:
    """AgentCore Runtime handler"""
    try:
        # Parse input
        if isinstance(event, str):
            event = json.loads(event)

        logger.info(f"Entity Resolution Agent invoked with event: {json.dumps(event)[:200]}")

        # Create agent
        resolution_agent = EntityResolutionAgent()
        agent = resolution_agent.create_agent()

        # Parse parameters
        database_name = event.get('database_name', event.get('glue_catalog_database', ''))
        data_bucket = event.get('data_bucket', resolution_agent.data_bucket)
        entity_mentions = event.get('entity_mentions', [])
        confidence_threshold = event.get('confidence_threshold', 0.7)

        # Build query
        query = f"""Resolve entity mentions to canonical entities.

Database: {database_name}
Data Bucket: {data_bucket}
Entity Mentions: {len(entity_mentions)} mentions to resolve
Confidence Threshold: {confidence_threshold}

Entity Mentions:
{json.dumps(entity_mentions[:10], indent=2)}  # Show first 10

Follow this process:
1. Get the entity catalog to understand entity types
2. For each entity mention, search for candidates in the structured database
3. Calculate similarity scores for candidates
4. Resolve entities with confidence >= {confidence_threshold}
5. Flag low-confidence matches for human review

Provide a comprehensive entity resolution report."""

        # Invoke agent
        response = agent(query)

        return {
            'success': True,
            'result': str(response),
            'timestamp': datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error in Entity Resolution Agent: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'timestamp': datetime.utcnow().isoformat()
        }


# For AgentCore Runtime
if __name__ == "__main__":
    pass
