#!/usr/bin/env node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

/**
 * Test script for the API proxy server
 * Tests health check and basic API forwarding
 */

const axios = require('axios');

const PROXY_URL = process.env.PROXY_URL || 'http://localhost:3001';

async function testHealthCheck() {
  console.log('\n📋 Test 1: Health Check');
  console.log('='.repeat(60));

  try {
    const response = await axios.get(`${PROXY_URL}/health`);
    console.log('✓ Health check passed');
    console.log('Response:', JSON.stringify(response.data, null, 2));
    return true;
  } catch (error) {
    console.error('✗ Health check failed:', error.message);
    return false;
  }
}

async function testApiForwarding() {
  console.log('\n📋 Test 2: API Forwarding (Orchestrator Health Check)');
  console.log('='.repeat(60));

  try {
    const response = await axios.post(`${PROXY_URL}/v3/orchestrate`, {
      operation: 'health_check',
    });
    console.log('✓ API forwarding passed');
    console.log('Response:', JSON.stringify(response.data, null, 2));
    return true;
  } catch (error) {
    console.error('✗ API forwarding failed');
    if (error.response) {
      console.error('Status:', error.response.status);
      console.error('Response:', JSON.stringify(error.response.data, null, 2));
    } else {
      console.error('Error:', error.message);
    }
    return false;
  }
}

async function testSemanticSearch() {
  console.log('\n📋 Test 3: Semantic Search');
  console.log('='.repeat(60));

  try {
    const response = await axios.post(`${PROXY_URL}/v3/embeddings`, {
      action: 'semantic_search',
      query: 'dairy products',
      index_name: 'products',
      limit: 5,
      similarity_threshold: 0.5,
    });
    console.log('✓ Semantic search passed');
    console.log('Response:', JSON.stringify(response.data, null, 2));
    return true;
  } catch (error) {
    console.error('✗ Semantic search failed');
    if (error.response) {
      console.error('Status:', error.response.status);
      console.error('Response:', JSON.stringify(error.response.data, null, 2));
    } else {
      console.error('Error:', error.message);
    }
    return false;
  }
}

async function testQuery() {
  console.log('\n📋 Test 4: SQL Query');
  console.log('='.repeat(60));

  try {
    const response = await axios.post(`${PROXY_URL}/v3/query`, {
      action: 'query_structured_data',
      query: 'SELECT product_name, unit_price FROM products LIMIT 5',
    });
    console.log('✓ SQL query passed');
    console.log('Response:', JSON.stringify(response.data, null, 2));
    return true;
  } catch (error) {
    console.error('✗ SQL query failed');
    if (error.response) {
      console.error('Status:', error.response.status);
      console.error('Response:', JSON.stringify(error.response.data, null, 2));
    } else {
      console.error('Error:', error.message);
    }
    return false;
  }
}

async function runTests() {
  console.log('\n' + '='.repeat(60));
  console.log('API Proxy Server Test Suite');
  console.log('='.repeat(60));
  console.log(`Proxy URL: ${PROXY_URL}`);

  const results = {
    healthCheck: await testHealthCheck(),
    apiForwarding: await testApiForwarding(),
    semanticSearch: await testSemanticSearch(),
    query: await testQuery(),
  };

  console.log('\n' + '='.repeat(60));
  console.log('Test Results Summary');
  console.log('='.repeat(60));

  const passed = Object.values(results).filter(r => r).length;
  const total = Object.values(results).length;

  Object.entries(results).forEach(([test, result]) => {
    console.log(`${result ? '✓' : '✗'} ${test}`);
  });

  console.log('\n' + '='.repeat(60));
  console.log(`Passed: ${passed}/${total}`);
  console.log('='.repeat(60) + '\n');

  process.exit(passed === total ? 0 : 1);
}

// Run tests
runTests().catch(error => {
  console.error('Fatal error:', error);
  process.exit(1);
});
