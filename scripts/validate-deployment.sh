#!/bin/bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

# Deployment Validation Script
# This script validates that the AI-Ready Semantic Layer is deployed correctly

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Counters
PASSED=0
FAILED=0
WARNINGS=0

# Function to print section headers
print_header() {
    echo -e "\n${BLUE}========================================${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}========================================${NC}\n"
}

# Function to print success
print_success() {
    echo -e "${GREEN}✓${NC} $1"
    ((PASSED++))
}

# Function to print failure
print_failure() {
    echo -e "${RED}✗${NC} $1"
    ((FAILED++))
}

# Function to print warning
print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
    ((WARNINGS++))
}

# Function to print info
print_info() {
    echo -e "${BLUE}ℹ${NC} $1"
}

# Check if AWS profile is set
check_aws_profile() {
    print_header "1. AWS Profile Validation"

    if [ -z "$AWS_PROFILE" ]; then
        print_failure "AWS_PROFILE environment variable not set"
        print_info "Set it with: export AWS_PROFILE=your-profile-name"
        return 1
    fi

    print_success "AWS_PROFILE is set to: $AWS_PROFILE"

    # Verify credentials
    if aws sts get-caller-identity &>/dev/null; then
        ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
        REGION=$(aws configure get region --profile $AWS_PROFILE)
        print_success "AWS credentials valid (Account: $ACCOUNT_ID, Region: $REGION)"
    else
        print_failure "AWS credentials are invalid or expired"
        return 1
    fi
}

# Check if stack exists
check_stack_exists() {
    print_header "2. CloudFormation Stack Validation"

    STACK_NAME="SemanticLayerStack"

    if aws cloudformation describe-stacks --stack-name $STACK_NAME &>/dev/null; then
        STACK_STATUS=$(aws cloudformation describe-stacks --stack-name $STACK_NAME --query 'Stacks[0].StackStatus' --output text)

        if [ "$STACK_STATUS" == "CREATE_COMPLETE" ] || [ "$STACK_STATUS" == "UPDATE_COMPLETE" ]; then
            print_success "Stack exists and is in good state: $STACK_STATUS"
        else
            print_failure "Stack exists but is in unexpected state: $STACK_STATUS"
            return 1
        fi
    else
        print_failure "Stack '$STACK_NAME' does not exist"
        print_info "Deploy with: cd infrastructure && cdk deploy --all"
        return 1
    fi
}

# Get stack outputs
get_stack_outputs() {
    print_header "3. Stack Outputs Retrieval"

    STACK_NAME="SemanticLayerStack"

    # Get API URL
    API_URL=$(aws cloudformation describe-stacks --stack-name $STACK_NAME \
        --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' --output text 2>/dev/null)

    if [ -n "$API_URL" ]; then
        print_success "API Gateway URL: $API_URL"
    else
        print_failure "Could not retrieve API Gateway URL"
    fi

    # Get Data Bucket
    DATA_BUCKET=$(aws cloudformation describe-stacks --stack-name $STACK_NAME \
        --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' --output text 2>/dev/null)

    if [ -n "$DATA_BUCKET" ]; then
        print_success "Data Bucket: $DATA_BUCKET"
    else
        print_failure "Could not retrieve Data Bucket name"
    fi

    # Get RDS Endpoint
    RDS_ENDPOINT=$(aws cloudformation describe-stacks --stack-name $STACK_NAME \
        --query 'Stacks[0].Outputs[?OutputKey==`RdsEndpoint`].OutputValue' --output text 2>/dev/null)

    if [ -n "$RDS_ENDPOINT" ]; then
        print_success "RDS Endpoint: $RDS_ENDPOINT"
    else
        print_warning "Could not retrieve RDS Endpoint (may not be exposed)"
    fi

    # Get Neptune Endpoint
    NEPTUNE_ENDPOINT=$(aws cloudformation describe-stacks --stack-name $STACK_NAME \
        --query 'Stacks[0].Outputs[?OutputKey==`NeptuneEndpoint`].OutputValue' --output text 2>/dev/null)

    if [ -n "$NEPTUNE_ENDPOINT" ]; then
        print_success "Neptune Endpoint: $NEPTUNE_ENDPOINT"
    else
        print_warning "Could not retrieve Neptune Endpoint"
    fi
}

# Check RDS cluster
check_rds() {
    print_header "4. RDS Aurora Cluster Validation"

    # Find RDS cluster
    CLUSTER_ID=$(aws rds describe-db-clusters --query 'DBClusters[?contains(DBClusterIdentifier, `semantic`)].DBClusterIdentifier' --output text | head -1)

    if [ -n "$CLUSTER_ID" ]; then
        print_success "RDS Cluster found: $CLUSTER_ID"

        # Check status
        CLUSTER_STATUS=$(aws rds describe-db-clusters --db-cluster-identifier $CLUSTER_ID \
            --query 'DBClusters[0].Status' --output text)

        if [ "$CLUSTER_STATUS" == "available" ]; then
            print_success "RDS Cluster is available"
        else
            print_warning "RDS Cluster status: $CLUSTER_STATUS (expected: available)"
        fi

        # Check engine version
        ENGINE_VERSION=$(aws rds describe-db-clusters --db-cluster-identifier $CLUSTER_ID \
            --query 'DBClusters[0].EngineVersion' --output text)
        print_info "PostgreSQL Engine Version: $ENGINE_VERSION"

    else
        print_failure "No RDS cluster found"
    fi
}

# Check Neptune cluster
check_neptune() {
    print_header "5. Neptune Cluster Validation"

    # Find Neptune cluster
    CLUSTER_ID=$(aws neptune describe-db-clusters --query 'DBClusters[?contains(DBClusterIdentifier, `semantic`)].DBClusterIdentifier' --output text | head -1)

    if [ -n "$CLUSTER_ID" ]; then
        print_success "Neptune Cluster found: $CLUSTER_ID"

        # Check status
        CLUSTER_STATUS=$(aws neptune describe-db-clusters --db-cluster-identifier $CLUSTER_ID \
            --query 'DBClusters[0].Status' --output text)

        if [ "$CLUSTER_STATUS" == "available" ]; then
            print_success "Neptune Cluster is available"
        else
            print_warning "Neptune Cluster status: $CLUSTER_STATUS (expected: available)"
        fi

    else
        print_failure "No Neptune cluster found"
    fi
}

# Check OpenSearch domain
check_opensearch() {
    print_header "6. OpenSearch Domain Validation"

    # Find OpenSearch domain
    DOMAIN_NAME=$(aws opensearch list-domain-names --query 'DomainNames[?contains(DomainName, `semantic`)].DomainName' --output text | head -1)

    if [ -n "$DOMAIN_NAME" ]; then
        print_success "OpenSearch Domain found: $DOMAIN_NAME"

        # Check status
        DOMAIN_STATUS=$(aws opensearch describe-domain --domain-name $DOMAIN_NAME \
            --query 'DomainStatus.Processing' --output text)

        if [ "$DOMAIN_STATUS" == "False" ]; then
            print_success "OpenSearch Domain is ready"
        else
            print_warning "OpenSearch Domain is processing"
        fi

    else
        print_failure "No OpenSearch domain found"
    fi
}

# Check Lambda functions
check_lambda_functions() {
    print_header "7. Lambda Functions Validation"

    # List all Lambda functions with 'semantic' in name
    FUNCTIONS=$(aws lambda list-functions --query 'Functions[?contains(FunctionName, `Semantic`)].FunctionName' --output text)

    if [ -n "$FUNCTIONS" ]; then
        FUNCTION_COUNT=$(echo "$FUNCTIONS" | wc -w | tr -d ' ')
        print_success "Found $FUNCTION_COUNT Lambda functions"

        # Check a few key functions
        for FUNC in "SchemaDiscoveryProxy" "EntityDiscoveryProxy" "EntityResolutionProxy"; do
            if echo "$FUNCTIONS" | grep -q "$FUNC"; then
                print_success "  ✓ $FUNC exists"
            else
                print_warning "  ⚠ $FUNC not found"
            fi
        done
    else
        print_failure "No Lambda functions found"
    fi
}

# Check DynamoDB tables
check_dynamodb_tables() {
    print_header "8. DynamoDB Tables Validation"

    # List all DynamoDB tables with 'semantic' or 'schema' or specific names
    TABLES=$(aws dynamodb list-tables --query 'TableNames[?contains(@, `schema`) || contains(@, `entity`) || contains(@, `execution`)]' --output text)

    if [ -n "$TABLES" ]; then
        TABLE_COUNT=$(echo "$TABLES" | wc -w | tr -d ' ')
        print_success "Found $TABLE_COUNT DynamoDB tables"

        # Check cache tables
        for TABLE in "schema-discovery-cache" "entity-discovery-cache" "entity-resolution-cache"; do
            if echo "$TABLES" | grep -q "$TABLE"; then
                print_success "  ✓ $TABLE exists"
            else
                print_warning "  ⚠ $TABLE not found"
            fi
        done
    else
        print_warning "No DynamoDB tables found (tables may have different naming)"
    fi
}

# Check S3 buckets
check_s3_buckets() {
    print_header "9. S3 Buckets Validation"

    # Find S3 buckets
    BUCKETS=$(aws s3 ls | grep -i semantic | awk '{print $3}')

    if [ -n "$BUCKETS" ]; then
        BUCKET_COUNT=$(echo "$BUCKETS" | wc -l | tr -d ' ')
        print_success "Found $BUCKET_COUNT S3 buckets"

        for BUCKET in $BUCKETS; do
            print_info "  • $BUCKET"
        done
    else
        print_failure "No S3 buckets found"
    fi
}

# Check Glue crawler
check_glue_crawler() {
    print_header "10. AWS Glue Crawler Validation"

    # Find crawler
    CRAWLER_NAME=$(aws glue list-crawlers --query 'CrawlerNames[?contains(@, `northwind`) || contains(@, `schema`)]' --output text | head -1)

    if [ -n "$CRAWLER_NAME" ]; then
        print_success "Glue Crawler found: $CRAWLER_NAME"

        # Check state
        CRAWLER_STATE=$(aws glue get-crawler --name $CRAWLER_NAME --query 'Crawler.State' --output text)
        print_info "  State: $CRAWLER_STATE"

        # Check last crawl
        LAST_CRAWL=$(aws glue get-crawler --name $CRAWLER_NAME --query 'Crawler.LastCrawl.Status' --output text)
        if [ "$LAST_CRAWL" == "SUCCEEDED" ]; then
            print_success "  Last crawl succeeded"
        elif [ "$LAST_CRAWL" == "None" ]; then
            print_warning "  Crawler has not run yet"
        else
            print_warning "  Last crawl status: $LAST_CRAWL"
        fi
    else
        print_failure "No Glue crawler found"
    fi
}

# Check API Gateway health
check_api_gateway() {
    print_header "11. API Gateway Health Check"

    if [ -z "$API_URL" ]; then
        print_failure "API URL not available - skipping health checks"
        return 1
    fi

    # Test v3/query health check
    print_info "Testing /v3/query endpoint..."
    RESPONSE=$(curl -s -X POST "${API_URL}v3/query" \
        -H "Content-Type: application/json" \
        --aws-sigv4 "aws:amz:${AWS_REGION}:execute-api" \
        -d '{"action": "health_check"}' 2>/dev/null)

    if echo "$RESPONSE" | grep -q "success\|healthy\|ok"; then
        print_success "Query endpoint is healthy"
    else
        print_warning "Query endpoint health check failed or returned unexpected response"
    fi
}

# Check AgentCore runtimes
check_agentcore_runtimes() {
    print_header "12. AgentCore Runtimes Validation"

    # Check CloudFormation resources for AgentCore
    AGENTCORE_RESOURCES=$(aws cloudformation describe-stack-resources \
        --stack-name SemanticLayerStack \
        --query 'StackResources[?contains(ResourceType, `AgentCore`) || contains(LogicalResourceId, `Discovery`)]' \
        --output text 2>/dev/null)

    if [ -n "$AGENTCORE_RESOURCES" ]; then
        print_success "AgentCore resources found in stack"

        # Count resources
        RESOURCE_COUNT=$(echo "$AGENTCORE_RESOURCES" | wc -l | tr -d ' ')
        print_info "  Found $RESOURCE_COUNT AgentCore-related resources"
    else
        print_warning "No AgentCore resources found (may not be exposed in stack resources)"
    fi
}

# Test discovery endpoints
test_discovery_endpoints() {
    print_header "13. Discovery Endpoints Testing"

    if [ -z "$API_URL" ]; then
        print_failure "API URL not available - skipping endpoint tests"
        return 1
    fi

    # Get database name from context or use default
    DATABASE_NAME=$(cat infrastructure/cdk.context.json 2>/dev/null | grep databaseName | cut -d'"' -f4)
    if [ -z "$DATABASE_NAME" ]; then
        DATABASE_NAME="northwind"
    fi

    print_info "Using database name: ${DATABASE_NAME}-catalog"

    # Test schema discovery endpoint (without actually calling it)
    print_info "Schema Discovery endpoint: ${API_URL}v3/discover/schema"
    print_info "Entity Discovery endpoint: ${API_URL}v3/discover/entities"
    print_info "Entity Resolution endpoint: ${API_URL}v3/discover/resolve"

    print_warning "Note: Actual endpoint testing requires proper IAM permissions and data"
}

# Final summary
print_summary() {
    print_header "Validation Summary"

    TOTAL=$((PASSED + FAILED + WARNINGS))

    echo -e "${GREEN}Passed:${NC}   $PASSED"
    echo -e "${RED}Failed:${NC}   $FAILED"
    echo -e "${YELLOW}Warnings:${NC} $WARNINGS"
    echo -e "Total:    $TOTAL"

    if [ $FAILED -eq 0 ]; then
        echo -e "\n${GREEN}✓ Deployment validation completed successfully!${NC}"
        echo -e "${GREEN}  Your AI-Ready Semantic Layer is ready to use.${NC}\n"
        return 0
    else
        echo -e "\n${RED}✗ Deployment validation failed with $FAILED error(s).${NC}"
        echo -e "${RED}  Please review the failures above and fix them.${NC}\n"
        return 1
    fi
}

# Main execution
main() {
    echo -e "${BLUE}"
    echo "╔═══════════════════════════════════════════════════════════════╗"
    echo "║   AI-Ready Semantic Layer - Deployment Validation Script     ║"
    echo "╚═══════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"

    # Store AWS region for later use
    export AWS_REGION=$(aws configure get region --profile $AWS_PROFILE 2>/dev/null || echo "us-west-2")

    # Run all checks
    check_aws_profile || true
    check_stack_exists || true
    get_stack_outputs || true
    check_rds || true
    check_neptune || true
    check_opensearch || true
    check_lambda_functions || true
    check_dynamodb_tables || true
    check_s3_buckets || true
    check_glue_crawler || true
    check_api_gateway || true
    check_agentcore_runtimes || true
    test_discovery_endpoints || true

    # Print summary
    print_summary
}

# Run main function
main
