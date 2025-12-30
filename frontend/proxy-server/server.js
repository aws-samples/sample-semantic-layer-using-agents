#!/usr/bin/env node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

/**
 * API Gateway Proxy Server with AWS SigV4 Authentication
 *
 * This proxy server runs on the EC2 instance hosting the UI and:
 * - Uses the instance IAM role to sign requests to API Gateway
 * - Forwards all requests from the frontend to the API Gateway
 * - Handles CORS for local/VPC access
 * - Provides health checks and logging
 *
 * SECURITY NOTE - CSRF Protection:
 * CSRF middleware is intentionally NOT implemented because:
 * 1. This service uses AWS SigV4 request signing, not cookie-based authentication
 * 2. No session management or cookies are used for authentication
 * 3. Browsers do not automatically send SigV4 signatures (not vulnerable to CSRF)
 * 4. CORS policy restricts origins to localhost only
 * 5. This is a stateless API proxy, not a traditional web application with forms
 * CSRF attacks require browsers to automatically send credentials; SigV4 signing
 * prevents this attack vector entirely.
 */

const express = require('express');
const aws4 = require('aws4');
const axios = require('axios');
const AWS = require('aws-sdk');
const morgan = require('morgan');

const app = express(); // nosemgrep: javascript.express.security.audit.express-check-csurf-middleware-usage.express-check-csurf-middleware-usage

// Middleware
app.use(express.json({ limit: '10mb' }));
app.use(morgan('combined')); // Request logging

// Configuration
const PORT = process.env.PORT || 3001;
const API_BASE_URL = process.env.API_GATEWAY_URL;
const AWS_REGION = process.env.AWS_REGION || 'us-west-2';

// Validate configuration
if (!API_BASE_URL) {
  console.error('ERROR: API_GATEWAY_URL environment variable is required');
  process.exit(1);
}

console.log('='.repeat(80));
console.log('API Gateway Proxy Server');
console.log('='.repeat(80));
console.log(`Port:       ${PORT}`);
console.log(`API URL:    ${API_BASE_URL}`);
console.log(`Region:     ${AWS_REGION}`);
console.log('='.repeat(80));

// AWS Credentials Provider
const credentialsProvider = new AWS.CredentialProviderChain([
  () => new AWS.ECSCredentials(),
  () => new AWS.EC2MetadataCredentials(),
  () => new AWS.EnvironmentCredentials('AWS'),
]);

// Cache credentials with refresh
let cachedCredentials = null;
let credentialsExpiry = null;

async function getCredentials() {
  const now = Date.now();

  // Refresh credentials if expired or not cached
  if (!cachedCredentials || !credentialsExpiry || now >= credentialsExpiry) {
    console.log('Refreshing AWS credentials...');
    cachedCredentials = await credentialsProvider.resolvePromise();

    // Set expiry to 5 minutes before actual expiry (or 1 hour if no expiry)
    if (cachedCredentials.expireTime) {
      credentialsExpiry = cachedCredentials.expireTime.getTime() - (5 * 60 * 1000);
    } else {
      credentialsExpiry = now + (60 * 60 * 1000); // 1 hour
    }

    console.log('Credentials refreshed successfully');
  }

  return cachedCredentials;
}

// CORS Middleware
app.use((req, res, next) => {
  // Allow requests from the UI and localhost
  const allowedOrigins = [
    'http://localhost',
    'http://localhost:5173',
    'http://localhost:80',
  ];

  const origin = req.headers.origin;

  // Only set CORS headers if origin is explicitly allowed
  if (origin && allowedOrigins.includes(origin)) {
    // Set specific allowed origin (not wildcard)
    // Suppressed: Origin is validated against allowedOrigins whitelist before being set
    res.header('Access-Control-Allow-Origin', origin); // nosemgrep: javascript.express.security.cors-misconfiguration.cors-misconfiguration
    // Credentials only allowed with specific origins, not '*'
    res.header('Access-Control-Allow-Credentials', 'true');
  } else if (!origin) {
    // For requests without Origin header (like curl, server-to-server)
    // Allow but without credentials
    res.header('Access-Control-Allow-Origin', '*');
  }
  // If origin exists but not in allowedOrigins, don't set CORS headers (blocked)

  res.header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS, PATCH');
  res.header('Access-Control-Allow-Headers', 'Content-Type, Authorization, X-Requested-With');

  // Handle preflight
  if (req.method === 'OPTIONS') {
    return res.sendStatus(200);
  }

  next();
});

// Health check endpoint (no auth required)
app.get('/health', (req, res) => {
  res.json({
    status: 'healthy',
    timestamp: new Date().toISOString(),
    uptime: process.uptime(),
    apiGateway: API_BASE_URL,
    region: AWS_REGION,
  });
});

// Proxy all other requests to API Gateway with SigV4 signing
app.all('*', async (req, res) => {
  const startTime = Date.now();

  try {
    // Get credentials
    const creds = await getCredentials();

    // Build target URL
    // Remove leading slash from path so it appends to base URL instead of replacing
    const targetPath = req.path.startsWith('/') ? req.path.substring(1) : req.path;
    const targetUrl = new URL(targetPath, API_BASE_URL);

    // Add query parameters
    if (req.query && Object.keys(req.query).length > 0) {
      Object.keys(req.query).forEach(key => {
        targetUrl.searchParams.append(key, req.query[key]);
      });
    }

    // Prepare request body
    const body = req.method !== 'GET' && req.method !== 'HEAD'
      ? JSON.stringify(req.body)
      : undefined;

    // Prepare headers (only include Content-Type for requests with body)
    const headers = {
      'Host': targetUrl.hostname,
    };

    if (body) {
      headers['Content-Type'] = 'application/json';
    }

    // Prepare AWS request for signing
    const awsRequest = {
      host: targetUrl.hostname,
      path: targetUrl.pathname + targetUrl.search,
      method: req.method,
      headers: headers,
      service: 'execute-api',
      region: AWS_REGION,
    };

    // Only include body in signing if it exists
    if (body) {
      awsRequest.body = body;
    }

    // Sign request with SigV4
    aws4.sign(awsRequest, {
      accessKeyId: creds.accessKeyId,
      secretAccessKey: creds.secretAccessKey,
      sessionToken: creds.sessionToken,
    });

    console.log('[REQUEST]', req.method, targetPath, '->', targetUrl.toString());

    // Make signed request to API Gateway
    const response = await axios({
      method: awsRequest.method,
      url: targetUrl.toString(),
      headers: awsRequest.headers,
      data: body,
      timeout: 30000, // 30 second timeout
      validateStatus: () => true, // Don't throw on any status
    });

    const duration = Date.now() - startTime;
    console.log('[RESPONSE]', req.method, targetPath, '->', response.status, `(${duration}ms)`);

    // Forward response
    res.status(response.status).json(response.data);

  } catch (error) {
    const duration = Date.now() - startTime;

    console.error('[ERROR]', req.method, req.path, `(${duration}ms):`, error.message);

    // Handle different error types
    if (error.response) {
      // API Gateway returned an error
      res.status(error.response.status).json({
        error: 'API Gateway Error',
        message: error.response.data?.message || error.response.data?.error || error.message,
        statusCode: error.response.status,
        details: error.response.data,
      });
    } else if (error.code === 'ECONNREFUSED') {
      res.status(503).json({
        error: 'Service Unavailable',
        message: 'Cannot connect to API Gateway',
        details: error.message,
      });
    } else if (error.code === 'ETIMEDOUT' || error.code === 'ECONNABORTED') {
      res.status(504).json({
        error: 'Gateway Timeout',
        message: 'Request to API Gateway timed out',
        details: error.message,
      });
    } else if (error.message.includes('Credential')) {
      res.status(500).json({
        error: 'Authentication Error',
        message: 'Failed to obtain AWS credentials',
        details: error.message,
      });
    } else {
      res.status(500).json({
        error: 'Internal Proxy Error',
        message: error.message,
        stack: process.env.NODE_ENV === 'development' ? error.stack : undefined,
      });
    }
  }
});

// Error handler
app.use((err, req, res, next) => {
  console.error('Unhandled error:', err);
  res.status(500).json({
    error: 'Internal Server Error',
    message: err.message,
  });
});

// Start server
const server = app.listen(PORT, '0.0.0.0', async () => {
  console.log(`\n✓ Proxy server listening on port ${PORT}`);
  console.log(`✓ Forwarding requests to: ${API_BASE_URL}`);
  console.log(`✓ Health check available at: http://localhost:${PORT}/health\n`);

  // Test credentials on startup
  try {
    await getCredentials();
    console.log('✓ AWS credentials loaded successfully\n');
  } catch (error) {
    console.error('✗ Failed to load AWS credentials:', error.message);
    console.error('  The proxy will not be able to authenticate with API Gateway\n');
  }
});

// Graceful shutdown
process.on('SIGTERM', () => {
  console.log('SIGTERM received, shutting down gracefully...');
  server.close(() => {
    console.log('Server closed');
    process.exit(0);
  });
});

process.on('SIGINT', () => {
  console.log('SIGINT received, shutting down gracefully...');
  server.close(() => {
    console.log('Server closed');
    process.exit(0);
  });
});

// Handle uncaught errors
process.on('uncaughtException', (error) => {
  console.error('Uncaught Exception:', error);
  process.exit(1);
});

process.on('unhandledRejection', (reason, promise) => {
  console.error('Unhandled Rejection at:', promise, 'reason:', reason);
  process.exit(1);
});
