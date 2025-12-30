# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Schema Discovery Agent for AgentCore Runtime

This agent automatically discovers and analyzes database schemas from AWS Glue Data Catalog.
It generates semantic descriptions and SQL generation prompts tailored to the discovered schema.

The agent is deployed on Amazon Bedrock AgentCore Runtime and provides:
- Dynamic schema discovery from Glue Catalog
- Relationship inference from foreign keys
- Semantic descriptions of tables and columns
- SQL generation prompts tailored to the schema
"""

import boto3
import json
import os
from typing import Dict, List, Any, Optional
from bedrock_agentcore import BedrockAgentCoreApp
from strands import Agent, tool, ModelProvider

# Initialize AgentCore app
app = BedrockAgentCoreApp()

# Initialize AWS clients
glue_client = boto3.client('glue', region_name=os.environ.get('AWS_REGION', 'us-west-2'))


@tool
def get_database_tables(database_name: str) -> Dict[str, Any]:
    """
    Get all tables from a Glue Catalog database.

    Args:
        database_name: Name of the Glue Catalog database to query

    Returns:
        Dictionary containing list of tables with their metadata
    """
    try:
        tables = []
        paginator = glue_client.get_paginator('get_tables')

        for page in paginator.paginate(DatabaseName=database_name):
            for table in page['TableList']:
                tables.append({
                    'name': table['Name'],
                    'description': table.get('Description', ''),
                    'columns': [
                        {
                            'name': col['Name'],
                            'type': col['Type'],
                            'comment': col.get('Comment', '')
                        }
                        for col in table['StorageDescriptor']['Columns']
                    ],
                    'partitions': table.get('PartitionKeys', []),
                    'parameters': table.get('Parameters', {})
                })

        return {
            "status": "success",
            "database": database_name,
            "table_count": len(tables),
            "tables": tables
        }
    except Exception as e:
        app.logger.error(f"Error getting tables: {e}")
        return {
            "status": "error",
            "message": f"Failed to retrieve tables: {str(e)}"
        }


@tool
def analyze_table_relationships(database_name: str, tables: List[Dict]) -> Dict[str, Any]:
    """
    Analyze relationships between tables based on naming patterns and foreign keys.

    Args:
        database_name: Name of the database
        tables: List of table metadata from get_database_tables

    Returns:
        Dictionary containing discovered relationships
    """
    try:
        relationships = []

        # Analyze naming patterns to infer relationships
        for table in tables:
            table_name = table['name']

            for column in table['columns']:
                col_name = column['name'].lower()
                col_type = column['type']

                # Look for foreign key patterns (e.g., customer_id, product_id)
                if col_name.endswith('_id') or col_name.endswith('id'):
                    # Extract potential referenced table name
                    potential_table = col_name.replace('_id', '').replace('id', '')

                    # Check if a matching table exists
                    for other_table in tables:
                        other_name = other_table['name'].lower()
                        if potential_table in other_name or other_name in potential_table:
                            relationships.append({
                                'from_table': table_name,
                                'from_column': column['name'],
                                'to_table': other_table['name'],
                                'to_column': 'id',  # Assume primary key is 'id'
                                'relationship_type': 'foreign_key',
                                'confidence': 'high' if col_name == f"{other_name}_id" else 'medium'
                            })

        return {
            "status": "success",
            "relationship_count": len(relationships),
            "relationships": relationships
        }
    except Exception as e:
        app.logger.error(f"Error analyzing relationships: {e}")
        return {
            "status": "error",
            "message": f"Failed to analyze relationships: {str(e)}"
        }


@tool
def generate_schema_description(tables: List[Dict], relationships: List[Dict]) -> Dict[str, Any]:
    """
    Generate semantic descriptions of the database schema.

    Args:
        tables: List of table metadata
        relationships: List of discovered relationships

    Returns:
        Dictionary containing semantic schema description
    """
    try:
        # Generate table descriptions
        table_descriptions = []
        for table in tables:
            description = f"Table '{table['name']}'"
            if table.get('description'):
                description += f": {table['description']}"
            else:
                # Infer description from table name
                name_parts = table['name'].replace('_', ' ').title()
                description += f" contains {name_parts.lower()} data"

            # Add column summary
            col_count = len(table['columns'])
            description += f" with {col_count} columns including: "
            key_columns = [c['name'] for c in table['columns'][:5]]  # First 5 columns
            description += ", ".join(key_columns)
            if col_count > 5:
                description += f", and {col_count - 5} more"

            table_descriptions.append({
                'table': table['name'],
                'description': description,
                'column_count': col_count,
                'columns': table['columns']
            })

        # Generate relationship summary
        relationship_summary = []
        for rel in relationships:
            summary = f"{rel['from_table']}.{rel['from_column']} → {rel['to_table']}.{rel['to_column']}"
            relationship_summary.append({
                'description': summary,
                'from': rel['from_table'],
                'to': rel['to_table'],
                'confidence': rel['confidence']
            })

        return {
            "status": "success",
            "schema_summary": {
                "table_count": len(tables),
                "relationship_count": len(relationships),
                "tables": table_descriptions,
                "relationships": relationship_summary
            }
        }
    except Exception as e:
        app.logger.error(f"Error generating schema description: {e}")
        return {
            "status": "error",
            "message": f"Failed to generate schema description: {str(e)}"
        }


@tool
def generate_sql_prompt(schema_description: Dict) -> Dict[str, Any]:
    """
    Generate an optimized SQL generation prompt based on the discovered schema.

    Args:
        schema_description: Schema description from generate_schema_description

    Returns:
        Dictionary containing the generated SQL prompt
    """
    try:
        tables = schema_description.get('tables', [])
        relationships = schema_description.get('relationships', [])

        # Build SQL generation prompt
        prompt_parts = [
            "You are an expert SQL query generator for this database schema.",
            "",
            "Database Schema:",
            ""
        ]

        # Add table information
        for table_desc in tables:
            prompt_parts.append(f"Table: {table_desc['table']}")
            prompt_parts.append(f"  Description: {table_desc['description']}")
            prompt_parts.append("  Columns:")
            for col in table_desc['columns']:
                col_line = f"    - {col['name']} ({col['type']})"
                if col.get('comment'):
                    col_line += f" - {col['comment']}"
                prompt_parts.append(col_line)
            prompt_parts.append("")

        # Add relationship information
        if relationships:
            prompt_parts.append("Relationships:")
            for rel in relationships:
                prompt_parts.append(f"  - {rel['description']}")
            prompt_parts.append("")

        # Add SQL generation guidelines
        prompt_parts.extend([
            "Guidelines for SQL generation:",
            "- Use proper JOIN clauses based on the relationships shown above",
            "- Always qualify column names with table names when joining",
            "- Use appropriate WHERE clauses for filtering",
            "- Return only the SQL query without explanations unless asked",
            "- Use standard PostgreSQL syntax"
        ])

        sql_prompt = "\n".join(prompt_parts)

        return {
            "status": "success",
            "sql_prompt": sql_prompt,
            "table_count": len(tables),
            "relationship_count": len(relationships)
        }
    except Exception as e:
        app.logger.error(f"Error generating SQL prompt: {e}")
        return {
            "status": "error",
            "message": f"Failed to generate SQL prompt: {str(e)}"
        }


# Create the Schema Discovery Agent
schema_agent = Agent(
    name="Schema Discovery Agent",
    model=ModelProvider.anthropic(
        model_id=os.environ.get('MODEL_ID', 'global.anthropic.claude-sonnet-4-5-20250929-v1:0')
    ),
    tools=[
        get_database_tables,
        analyze_table_relationships,
        generate_schema_description,
        generate_sql_prompt
    ],
    instructions="""
    You are a Schema Discovery Agent that analyzes database schemas from AWS Glue Data Catalog.

    Your job is to:
    1. Retrieve all tables from a specified Glue Catalog database
    2. Analyze relationships between tables based on naming patterns and foreign keys
    3. Generate semantic descriptions of the schema
    4. Create SQL generation prompts tailored to the discovered schema

    When a user asks you to analyze a database schema:
    1. First, use get_database_tables to retrieve all tables
    2. Then use analyze_table_relationships to discover relationships
    3. Use generate_schema_description to create semantic descriptions
    4. Finally, use generate_sql_prompt to create an SQL generation prompt

    Always provide clear, actionable information about the schema structure.
    Cache your results so they can be reused efficiently.
    """,
    enable_trace=True
)


@app.entrypoint
def invoke(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    AgentCore entrypoint for the Schema Discovery Agent.

    Expected payload:
    {
        "database_name": "catalog-database-name",
        "action": "discover" | "generate_prompt" | "full_analysis"
    }
    """
    try:
        database_name = payload.get('database_name')
        action = payload.get('action', 'full_analysis')

        if not database_name:
            return {
                "error": "database_name is required in payload"
            }

        # Construct the user prompt based on action
        if action == 'discover':
            user_prompt = f"Discover and describe the schema for database '{database_name}'"
        elif action == 'generate_prompt':
            user_prompt = f"Analyze database '{database_name}' and generate an SQL generation prompt"
        else:  # full_analysis
            user_prompt = f"Perform a complete analysis of database '{database_name}' including schema discovery, relationships, and SQL prompt generation"

        # Invoke the agent
        result = schema_agent.invoke(user_prompt)

        return {
            "status": "success",
            "database": database_name,
            "action": action,
            "result": result
        }

    except Exception as e:
        app.logger.error(f"Error in Schema Discovery Agent: {e}")
        return {
            "status": "error",
            "message": f"Agent invocation failed: {str(e)}"
        }


if __name__ == "__main__":
    # For local testing
    app.run()
