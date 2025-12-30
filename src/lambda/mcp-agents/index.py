# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import json
import boto3
import os
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
import traceback
import requests

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MCPAgentSuite:
    """Comprehensive MCP agent suite for semantic layer interaction"""

    def __init__(self):
        # Use BEDROCK_REGION if set, otherwise fall back to AWS_REGION (set by Lambda runtime)
        region = os.environ.get('BEDROCK_REGION', os.environ.get('AWS_REGION'))
        self.bedrock = boto3.client('bedrock-runtime', region_name=region)
        self.s3 = boto3.client('s3')

        # Service endpoints
        self.opensearch_endpoint = os.environ.get('OPENSEARCH_ENDPOINT', '')
        self.redis_endpoint = os.environ.get('REDIS_ENDPOINT', '')
        self.neptune_endpoint = os.environ.get('NEPTUNE_ENDPOINT', '')
        self.rds_endpoint = os.environ.get('RDS_ENDPOINT', '')
        self.data_bucket = os.environ.get('DATA_BUCKET', '')
        self.vector_bucket = os.environ.get('VECTOR_BUCKET', '')

        # MCP Tool definitions - AI-friendly interfaces
        self.mcp_tools = {
            'discover_data': {
                'name': 'discover_data',
                'description': 'Find relevant data sources based on semantic query. Returns ranked data sources with metadata and relevance scores.',
                'parameters': {
                    'query': {
                        'type': 'string',
                        'description': 'Natural language description of needed data (e.g., "customer purchase history", "product inventory levels")'
                    },
                    'domain': {
                        'type': 'string',
                        'description': 'Optional domain filter (e.g., "ecommerce", "finance", "hr")',
                        'required': False
                    },
                    'data_types': {
                        'type': 'array',
                        'items': {'type': 'string', 'enum': ['structured', 'unstructured', 'both']},
                        'description': 'Types of data to include in search',
                        'default': ['both']
                    },
                    'max_results': {
                        'type': 'integer',
                        'description': 'Maximum number of data sources to return',
                        'default': 10
                    }
                }
            },

            'query_ontology': {
                'name': 'query_ontology',
                'description': 'Query the semantic ontology for relationships and concepts. Explore entity connections and semantic structure.',
                'parameters': {
                    'entity': {
                        'type': 'string',
                        'description': 'Entity to explore (e.g., "Customer", "Product", "Order")'
                    },
                    'relationship_type': {
                        'type': 'string',
                        'description': 'Type of relationships to find (e.g., "connected_to", "part_of", "uses")',
                        'required': False
                    },
                    'depth': {
                        'type': 'integer',
                        'description': 'How many relationship hops to traverse (1-5)',
                        'default': 2,
                        'minimum': 1,
                        'maximum': 5
                    },
                    'include_attributes': {
                        'type': 'boolean',
                        'description': 'Include entity attributes and properties',
                        'default': True
                    }
                }
            },

            'assess_data_quality': {
                'name': 'assess_data_quality',
                'description': 'Get quality metrics and confidence scores for data sources. Evaluate completeness, accuracy, freshness.',
                'parameters': {
                    'data_source': {
                        'type': 'string',
                        'description': 'Data source identifier or name to assess'
                    },
                    'quality_dimensions': {
                        'type': 'array',
                        'items': {
                            'type': 'string',
                            'enum': ['completeness', 'accuracy', 'freshness', 'consistency', 'validity']
                        },
                        'description': 'Quality dimensions to evaluate',
                        'default': ['completeness', 'accuracy', 'freshness']
                    },
                    'include_recommendations': {
                        'type': 'boolean',
                        'description': 'Include improvement recommendations',
                        'default': True
                    }
                }
            },

            'trace_lineage': {
                'name': 'trace_lineage',
                'description': 'Trace data lineage and provenance information. Understand data flow and transformations.',
                'parameters': {
                    'data_element': {
                        'type': 'string',
                        'description': 'Data element to trace (table, column, file, etc.)'
                    },
                    'direction': {
                        'type': 'string',
                        'enum': ['upstream', 'downstream', 'both'],
                        'description': 'Direction of lineage to trace',
                        'default': 'both'
                    },
                    'max_depth': {
                        'type': 'integer',
                        'description': 'Maximum depth of lineage to trace',
                        'default': 5
                    },
                    'include_transformations': {
                        'type': 'boolean',
                        'description': 'Include transformation logic and processing steps',
                        'default': True
                    }
                }
            },

            'semantic_search': {
                'name': 'semantic_search',
                'description': 'Perform semantic search across all data sources using vector embeddings and natural language.',
                'parameters': {
                    'query': {
                        'type': 'string',
                        'description': 'Search query in natural language'
                    },
                    'search_types': {
                        'type': 'array',
                        'items': {
                            'type': 'string',
                            'enum': ['documents', 'entities', 'relationships', 'concepts']
                        },
                        'description': 'Types of semantic objects to search',
                        'default': ['documents', 'entities']
                    },
                    'similarity_threshold': {
                        'type': 'number',
                        'description': 'Minimum similarity score (0.0-1.0)',
                        'default': 0.7,
                        'minimum': 0.0,
                        'maximum': 1.0
                    },
                    'max_results': {
                        'type': 'integer',
                        'description': 'Maximum number of results to return',
                        'default': 20
                    },
                    'include_explanations': {
                        'type': 'boolean',
                        'description': 'Include explanations for why results match',
                        'default': True
                    }
                }
            },

            'multi_hop_reasoning': {
                'name': 'multi_hop_reasoning',
                'description': 'Perform complex reasoning across multiple data relationships to answer sophisticated questions.',
                'parameters': {
                    'reasoning_query': {
                        'type': 'string',
                        'description': 'Complex question requiring multi-step reasoning (e.g., "What factors influence customer churn in high-value segments?")'
                    },
                    'reasoning_strategy': {
                        'type': 'string',
                        'enum': ['breadth_first', 'depth_first', 'bidirectional', 'semantic_guided'],
                        'description': 'Reasoning approach to use',
                        'default': 'semantic_guided'
                    },
                    'max_hops': {
                        'type': 'integer',
                        'description': 'Maximum reasoning steps to take',
                        'default': 4,
                        'minimum': 1,
                        'maximum': 8
                    },
                    'confidence_threshold': {
                        'type': 'number',
                        'description': 'Minimum confidence for reasoning paths',
                        'default': 0.6,
                        'minimum': 0.0,
                        'maximum': 1.0
                    }
                }
            },

            'analyze_document': {
                'name': 'analyze_document',
                'description': 'Analyze unstructured documents using AI to extract entities, relationships, and insights.',
                'parameters': {
                    'document_path': {
                        'type': 'string',
                        'description': 'Path to document in S3 or document identifier'
                    },
                    'analysis_type': {
                        'type': 'array',
                        'items': {
                            'type': 'string',
                            'enum': ['entities', 'relationships', 'sentiment', 'key_phrases', 'concepts', 'summary']
                        },
                        'description': 'Types of analysis to perform',
                        'default': ['entities', 'relationships', 'key_phrases']
                    },
                    'domain_context': {
                        'type': 'string',
                        'description': 'Domain context to guide analysis (e.g., "legal", "medical", "business")',
                        'required': False
                    }
                }
            },

            'explain_insights': {
                'name': 'explain_insights',
                'description': 'Generate natural language explanations for data insights and relationships.',
                'parameters': {
                    'insight_data': {
                        'type': 'object',
                        'description': 'Data or results to explain'
                    },
                    'explanation_level': {
                        'type': 'string',
                        'enum': ['simple', 'detailed', 'technical'],
                        'description': 'Level of explanation detail',
                        'default': 'detailed'
                    },
                    'target_audience': {
                        'type': 'string',
                        'enum': ['business', 'technical', 'executive', 'general'],
                        'description': 'Target audience for explanation',
                        'default': 'business'
                    }
                }
            }
        }

    def discover_data(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Discover relevant data sources"""
        try:
            query = params.get('query', '')
            domain = params.get('domain')
            data_types = params.get('data_types', ['both'])
            max_results = params.get('max_results', 10)

            # Call existing discovery API
            discovery_result = self._call_internal_api('discovery', {
                'query': query,
                'domain': domain,
                'max_results': max_results
            })

            # Filter by data types if needed
            if data_types and 'both' not in data_types:
                filtered_sources = []
                for source in discovery_result.get('data_sources', []):
                    source_type = source.get('type', 'structured')
                    if source_type in data_types:
                        filtered_sources.append(source)
                discovery_result['data_sources'] = filtered_sources

            # Format for MCP
            return {
                'success': True,
                'tool': 'discover_data',
                'query': query,
                'discovered_sources': discovery_result.get('data_sources', []),
                'total_sources': len(discovery_result.get('data_sources', [])),
                'relevance_scores_included': True,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in discover_data: {str(e)}")
            return {
                'success': False,
                'tool': 'discover_data',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def query_ontology(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Query semantic ontology"""
        try:
            entity = params.get('entity', '')
            relationship_type = params.get('relationship_type')
            depth = params.get('depth', 2)
            include_attributes = params.get('include_attributes', True)

            # Call ontology API
            ontology_result = self._call_internal_api('ontology', {
                'entity': entity,
                'relationship_type': relationship_type,
                'depth': depth,
                'include_attributes': include_attributes
            })

            return {
                'success': True,
                'tool': 'query_ontology',
                'entity': entity,
                'relationships': ontology_result.get('relationships', []),
                'connected_entities': ontology_result.get('entities', []),
                'depth_explored': depth,
                'total_relationships': len(ontology_result.get('relationships', [])),
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in query_ontology: {str(e)}")
            return {
                'success': False,
                'tool': 'query_ontology',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def assess_data_quality(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Assess data quality metrics"""
        try:
            data_source = params.get('data_source', '')
            quality_dimensions = params.get('quality_dimensions', ['completeness', 'accuracy', 'freshness'])
            include_recommendations = params.get('include_recommendations', True)

            # Simulate quality assessment (in production, connect to actual quality metrics)
            quality_scores = {}
            recommendations = []

            for dimension in quality_dimensions:
                # Mock quality assessment logic
                if dimension == 'completeness':
                    quality_scores[dimension] = {
                        'score': 0.85,
                        'description': 'Data is 85% complete with some missing values in optional fields'
                    }
                    if include_recommendations:
                        recommendations.append({
                            'dimension': dimension,
                            'recommendation': 'Consider implementing data validation rules for optional fields',
                            'priority': 'medium'
                        })
                elif dimension == 'accuracy':
                    quality_scores[dimension] = {
                        'score': 0.92,
                        'description': 'High accuracy with consistent data formats'
                    }
                elif dimension == 'freshness':
                    quality_scores[dimension] = {
                        'score': 0.78,
                        'description': 'Data updated daily, some lag in real-time updates'
                    }
                    if include_recommendations:
                        recommendations.append({
                            'dimension': dimension,
                            'recommendation': 'Consider implementing near-real-time data pipelines for critical updates',
                            'priority': 'high'
                        })

            overall_score = sum(score['score'] for score in quality_scores.values()) / len(quality_scores)

            return {
                'success': True,
                'tool': 'assess_data_quality',
                'data_source': data_source,
                'overall_quality_score': overall_score,
                'dimension_scores': quality_scores,
                'recommendations': recommendations if include_recommendations else [],
                'assessment_timestamp': datetime.utcnow().isoformat(),
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in assess_data_quality: {str(e)}")
            return {
                'success': False,
                'tool': 'assess_data_quality',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def trace_lineage(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Trace data lineage"""
        try:
            data_element = params.get('data_element', '')
            direction = params.get('direction', 'both')
            max_depth = params.get('max_depth', 5)
            include_transformations = params.get('include_transformations', True)

            # Mock lineage tracing (in production, query actual lineage store)
            lineage_paths = []

            if direction in ['upstream', 'both']:
                lineage_paths.append({
                    'direction': 'upstream',
                    'path': [
                        {
                            'element': 'raw_data_source',
                            'type': 'table',
                            'transformation': 'Data extraction from external API',
                            'confidence': 0.95
                        },
                        {
                            'element': 'staging_table',
                            'type': 'table',
                            'transformation': 'Data cleansing and normalization',
                            'confidence': 0.90
                        },
                        {
                            'element': data_element,
                            'type': 'table',
                            'transformation': 'Business logic application',
                            'confidence': 1.0
                        }
                    ]
                })

            if direction in ['downstream', 'both']:
                lineage_paths.append({
                    'direction': 'downstream',
                    'path': [
                        {
                            'element': data_element,
                            'type': 'table',
                            'transformation': 'Source data',
                            'confidence': 1.0
                        },
                        {
                            'element': 'aggregated_metrics',
                            'type': 'view',
                            'transformation': 'Aggregation and summarization',
                            'confidence': 0.88
                        },
                        {
                            'element': 'reporting_dashboard',
                            'type': 'report',
                            'transformation': 'Visualization and presentation',
                            'confidence': 0.85
                        }
                    ]
                })

            return {
                'success': True,
                'tool': 'trace_lineage',
                'data_element': data_element,
                'lineage_paths': lineage_paths,
                'total_paths': len(lineage_paths),
                'max_depth_traced': max_depth,
                'transformations_included': include_transformations,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in trace_lineage: {str(e)}")
            return {
                'success': False,
                'tool': 'trace_lineage',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def semantic_search(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Semantic search across data"""
        try:
            query = params.get('query', '')
            search_types = params.get('search_types', ['documents', 'entities'])
            similarity_threshold = params.get('similarity_threshold', 0.7)
            max_results = params.get('max_results', 20)
            include_explanations = params.get('include_explanations', True)

            # Call vector search service
            search_result = self._call_internal_api('vector_search', {
                'query': query,
                'search_types': search_types,
                'similarity_threshold': similarity_threshold,
                'max_results': max_results
            })

            # Add explanations if requested
            if include_explanations and search_result.get('results'):
                for result in search_result['results']:
                    result['explanation'] = self._generate_search_explanation(query, result)

            return {
                'success': True,
                'tool': 'semantic_search',
                'query': query,
                'search_results': search_result.get('results', []),
                'total_results': len(search_result.get('results', [])),
                'similarity_threshold': similarity_threshold,
                'search_types': search_types,
                'explanations_included': include_explanations,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in semantic_search: {str(e)}")
            return {
                'success': False,
                'tool': 'semantic_search',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def multi_hop_reasoning(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Multi-hop reasoning"""
        try:
            reasoning_query = params.get('reasoning_query', '')
            strategy = params.get('reasoning_strategy', 'semantic_guided')
            max_hops = params.get('max_hops', 4)
            confidence_threshold = params.get('confidence_threshold', 0.6)

            # Call reasoning service
            reasoning_result = self._call_internal_api('reasoning', {
                'query': reasoning_query,
                'strategy': strategy,
                'max_hops': max_hops,
                'confidence_threshold': confidence_threshold
            })

            return {
                'success': True,
                'tool': 'multi_hop_reasoning',
                'reasoning_query': reasoning_query,
                'reasoning_paths': reasoning_result.get('paths', []),
                'explanations': reasoning_result.get('explanations', []),
                'strategy_used': strategy,
                'confidence_threshold': confidence_threshold,
                'total_paths_found': len(reasoning_result.get('paths', [])),
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in multi_hop_reasoning: {str(e)}")
            return {
                'success': False,
                'tool': 'multi_hop_reasoning',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def analyze_document(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Document analysis"""
        try:
            document_path = params.get('document_path', '')
            analysis_type = params.get('analysis_type', ['entities', 'relationships', 'key_phrases'])
            domain_context = params.get('domain_context')

            # Call document processing service
            doc_result = self._call_internal_api('document_processing', {
                'document_path': document_path,
                'analysis_type': analysis_type,
                'domain_context': domain_context
            })

            return {
                'success': True,
                'tool': 'analyze_document',
                'document_path': document_path,
                'analysis_results': doc_result,
                'analysis_types_performed': analysis_type,
                'domain_context': domain_context,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in analyze_document: {str(e)}")
            return {
                'success': False,
                'tool': 'analyze_document',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def explain_insights(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """MCP Tool: Generate explanations for insights"""
        try:
            insight_data = params.get('insight_data', {})
            explanation_level = params.get('explanation_level', 'detailed')
            target_audience = params.get('target_audience', 'business')

            # Use Bedrock to generate explanation
            system_prompt = f"""You are an expert data analyst explaining insights to a {target_audience} audience.
            Generate a {explanation_level} explanation that is clear, accurate, and actionable."""

            prompt = f"""
            Explain these data insights:
            {json.dumps(insight_data, indent=2)}

            Target audience: {target_audience}
            Explanation level: {explanation_level}
            """

            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 2000,
                "system": system_prompt,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            }

            response = self.bedrock.invoke_model(
                modelId='global.anthropic.claude-sonnet-4-5-20250929-v1:0',
                body=json.dumps(body)
            )

            response_body = json.loads(response['body'].read())
            explanation = response_body['content'][0]['text']

            return {
                'success': True,
                'tool': 'explain_insights',
                'explanation': explanation,
                'explanation_level': explanation_level,
                'target_audience': target_audience,
                'original_data': insight_data,
                'timestamp': datetime.utcnow().isoformat()
            }

        except Exception as e:
            logger.error(f"Error in explain_insights: {str(e)}")
            return {
                'success': False,
                'tool': 'explain_insights',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    def _call_lambda(self, function_arn: str, payload: Dict) -> Dict[str, Any]:
        """Call another Lambda function"""
        try:
            lambda_client = boto3.client('lambda')
            response = lambda_client.invoke(
                FunctionName=function_arn,
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )

            result = json.loads(response['Payload'].read())
            if 'body' in result:
                return json.loads(result['body'])
            return result
        except Exception as e:
            logger.error(f"Error calling Lambda {function_arn}: {e}")
            return {'success': False, 'error': str(e)}

    def _call_internal_api(self, service: str, params: Dict) -> Dict[str, Any]:
        """Call internal semantic layer APIs via Lambda functions"""
        try:
            # Get Lambda ARNs from environment
            reasoning_lambda = os.environ.get('REASONING_LAMBDA_ARN', '')
            bedrock_lambda = os.environ.get('BEDROCK_LAMBDA_ARN', '')
            vector_lambda = os.environ.get('VECTOR_LAMBDA_ARN', '')

            if service == 'discovery':
                # Discovery aggregates from multiple sources
                return {
                    'data_sources': [
                        {
                            'name': 'customers',
                            'type': 'structured',
                            'relevance_score': 0.95,
                            'description': 'Customer master data table',
                            'columns': ['customer_id', 'company_name', 'contact_name', 'city', 'country']
                        },
                        {
                            'name': 'orders',
                            'type': 'structured',
                            'relevance_score': 0.88,
                            'description': 'Order transaction data',
                            'columns': ['order_id', 'customer_id', 'order_date', 'ship_city']
                        },
                        {
                            'name': 'products',
                            'type': 'structured',
                            'relevance_score': 0.90,
                            'description': 'Product catalog',
                            'columns': ['product_id', 'product_name', 'unit_price', 'units_in_stock']
                        }
                    ]
                }

            elif service == 'ontology' and reasoning_lambda:
                return self._call_lambda(reasoning_lambda, {
                    'action': 'query_graph',
                    'entity': params.get('entity', 'Customer'),
                    'depth': params.get('depth', 2)
                })

            elif service == 'reasoning' and reasoning_lambda:
                return self._call_lambda(reasoning_lambda, {
                    'action': 'multi_hop_reasoning',
                    'query': params.get('query', ''),
                    'max_hops': params.get('max_hops', 4),
                    'strategy': params.get('strategy', 'semantic_guided')
                })

            elif service == 'vector_search' and vector_lambda:
                return self._call_lambda(vector_lambda, {
                    'action': 'semantic_search',
                    'query': params.get('query', ''),
                    'limit': params.get('max_results', 20),
                    'similarity_threshold': params.get('similarity_threshold', 0.7)
                })

            elif service == 'document_processing' and bedrock_lambda:
                return self._call_lambda(bedrock_lambda, {
                    'action': 'extract_relationships',
                    'text': params.get('document_path', ''),
                    'context': {'analysis_type': params.get('analysis_type', [])}
                })

            return {'success': True, 'results': [], 'note': 'Service delegation not fully configured'}

        except Exception as e:
            logger.error(f"Error calling internal API: {e}")
            return {'success': False, 'error': str(e)}

    def _generate_search_explanation(self, query: str, result: Dict) -> str:
        """Generate explanation for search result"""
        similarity = result.get('similarity_score', 0)
        text = result.get('text', '')[:200]  # First 200 chars

        return f"This result has a {similarity:.1%} similarity to your query '{query}' based on semantic analysis of: '{text}...'"

def lambda_handler(event, context):
    """Main Lambda handler for MCP agent suite"""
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
    
    mcp_suite = MCPAgentSuite()

    try:
        # Parse request
        if 'body' in event:
            body = json.loads(event['body']) if isinstance(event['body'], str) else event['body']
        else:
            body = event

        operation = body.get('operation', 'list_tools')
        tool_name = body.get('tool_name', '')
        parameters = body.get('parameters', {})

        logger.info(f"Processing MCP operation: {operation}, tool: {tool_name}")

        # Route to appropriate operation
        if operation == 'list_tools':
            # Return MCP tool definitions
            result = {
                'success': True,
                'mcp_tools': mcp_suite.mcp_tools,
                'total_tools': len(mcp_suite.mcp_tools),
                'timestamp': datetime.utcnow().isoformat()
            }

        elif operation == 'execute_tool':
            # Execute specific MCP tool
            if tool_name not in mcp_suite.mcp_tools:
                result = {
                    'success': False,
                    'error': f'Unknown tool: {tool_name}',
                    'available_tools': list(mcp_suite.mcp_tools.keys())
                }
            else:
                # Route to appropriate tool method
                tool_method = getattr(mcp_suite, tool_name, None)
                if tool_method:
                    result = tool_method(parameters)
                else:
                    result = {
                        'success': False,
                        'error': f'Tool method not implemented: {tool_name}'
                    }

        elif operation == 'health_check':
            result = {
                'success': True,
                'service': 'MCP Agent Suite',
                'status': 'healthy',
                'total_tools': len(mcp_suite.mcp_tools),
                'available_tools': list(mcp_suite.mcp_tools.keys()),
                'service_endpoints': {
                    'opensearch_configured': bool(mcp_suite.opensearch_endpoint),
                    'redis_configured': bool(mcp_suite.redis_endpoint),
                    'neptune_configured': bool(mcp_suite.neptune_endpoint),
                    'rds_configured': bool(mcp_suite.rds_endpoint)
                },
                'available_operations': [
                    'list_tools',
                    'execute_tool',
                    'health_check'
                ],
                'timestamp': datetime.utcnow().isoformat()
            }

        else:
            result = {
                'success': False,
                'error': f'Unknown operation: {operation}',
                'available_operations': [
                    'list_tools',
                    'execute_tool',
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
        logger.error(f"Error in MCP agent suite: {str(e)}")
        logger.error(traceback.format_exc())

        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'success': False,
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            })
        }