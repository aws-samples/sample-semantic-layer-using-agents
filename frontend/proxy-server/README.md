# API Gateway Proxy Server

This Node.js proxy server provides IAM-authenticated access to the Semantic Layer API Gateway. It runs on the EC2 instance hosting the UI and uses the instance's IAM role to sign requests with AWS Signature Version 4.

## Features

- **IAM Authentication**: Automatically signs all requests using EC2 instance credentials
- **CORS Support**: Handles cross-origin requests from the frontend
- **Health Checks**: Built-in health check endpoint for monitoring
- **Request Logging**: Uses Morgan for access logging
- **Error Handling**: Comprehensive error handling with detailed error messages
- **Credential Caching**: Caches and refreshes AWS credentials automatically

## Architecture

```
Frontend (Browser)  →  Proxy Server (EC2)  →  API Gateway
                        ↓
                    IAM Role
                    (SigV4 Signing)
```

## Prerequisites

- Node.js 18.x or later
- EC2 instance with IAM role attached
- IAM role must have `execute-api:Invoke` permission

## Installation

```bash
cd frontend/proxy-server
npm install
```

## Configuration

Set the following environment variables:

```bash
# Required: API Gateway URL
export API_GATEWAY_URL=https://your-api-id.execute-api.us-west-2.amazonaws.com/prod

# Optional: AWS Region (defaults to us-west-2)
export AWS_REGION=us-west-2

# Optional: Port (defaults to 3001)
export PORT=3001
```

## Usage

### Start the server

```bash
npm start
```

### Development mode (with auto-restart)

```bash
npm run dev
```

### Run tests

```bash
npm test
```

## Health Check

The proxy server provides a health check endpoint:

```bash
curl http://localhost:3001/health
```

Response:
```json
{
  "status": "healthy",
  "timestamp": "2025-01-10T12:00:00.000Z",
  "uptime": 123.456,
  "apiGateway": "https://your-api.execute-api.us-west-2.amazonaws.com/prod",
  "region": "us-west-2"
}
```

## API Endpoints

All API Gateway endpoints are available through the proxy:

- `POST /v3/query` - Execute queries
- `POST /v3/embeddings` - Semantic search
- `POST /v3/reasoning` - Graph queries
- `POST /v3/orchestrate` - Agent orchestration
- `GET /v3/orchestrate/status/:id` - Check execution status
- And all other API Gateway endpoints...

## Example Requests

### Health check

```bash
curl http://localhost:3001/health
```

### Query structured data

```bash
curl -X POST http://localhost:3001/v3/query \
  -H "Content-Type: application/json" \
  -d '{
    "action": "query_structured_data",
    "query": "SELECT * FROM products LIMIT 5"
  }'
```

### Semantic search

```bash
curl -X POST http://localhost:3001/v3/embeddings \
  -H "Content-Type: application/json" \
  -d '{
    "action": "semantic_search",
    "query": "dairy products",
    "index_name": "products",
    "limit": 5
  }'
```

## Systemd Service

The proxy server is managed by systemd when deployed to EC2. See `semantic-layer-proxy.service` for the service configuration.

### Service Commands

```bash
# Start the service
sudo systemctl start semantic-layer-proxy

# Stop the service
sudo systemctl stop semantic-layer-proxy

# Restart the service
sudo systemctl restart semantic-layer-proxy

# Check status
sudo systemctl status semantic-layer-proxy

# View logs
sudo journalctl -u semantic-layer-proxy -f
```

## Troubleshooting

### Proxy won't start

1. Check that Node.js is installed: `node --version`
2. Verify dependencies are installed: `npm install`
3. Check environment variables are set: `echo $API_GATEWAY_URL`
4. Check logs: `sudo journalctl -u semantic-layer-proxy`

### 403 Forbidden errors

1. Verify the EC2 instance has an IAM role attached
2. Check the IAM role has `execute-api:Invoke` permission
3. Verify the API Gateway ID in the IAM policy matches your API
4. Check CloudWatch Logs for detailed error messages

### Connection refused

1. Verify the API Gateway URL is correct
2. Check network connectivity from EC2 to API Gateway
3. Ensure security groups allow outbound HTTPS traffic

### Credential errors

1. Verify EC2 instance metadata service is accessible:
   ```bash
   curl http://169.254.169.254/latest/meta-data/iam/security-credentials/
   ```
2. Check the instance has an IAM role attached in EC2 console
3. Verify the role has the necessary permissions

## Security

- The proxy server uses the EC2 instance IAM role for authentication
- AWS credentials are never exposed to the browser
- All requests to API Gateway are signed with SigV4
- CORS is configured to only allow requests from the UI
- Credentials are cached and refreshed automatically before expiration

## Monitoring

Monitor the proxy server using:

- **Health checks**: `GET /health`
- **Systemd status**: `systemctl status semantic-layer-proxy`
- **Logs**: `journalctl -u semantic-layer-proxy`
- **CloudWatch**: Application logs can be sent to CloudWatch Logs

## Performance

- Request timeout: 30 seconds
- Credentials are cached and refreshed automatically
- Uses connection pooling via axios
- Supports concurrent requests

## Development

### Project Structure

```
proxy-server/
├── server.js                    # Main server application
├── package.json                 # Dependencies and scripts
├── test-proxy.js               # Test suite
├── semantic-layer-proxy.service # Systemd service file
└── README.md                    # This file
```

### Adding New Features

1. Modify `server.js`
2. Add tests to `test-proxy.js`
3. Test locally with `npm run dev`
4. Deploy to EC2 and restart service

## License

MIT
