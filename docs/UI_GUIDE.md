# Semantic Layer UI Guide

## Overview

The Semantic Layer UI is a modern React-based web application that provides a user-friendly interface to explore and interact with the semantic layer. It features:

- **Data Discovery**: Browse products, customers, and database tables
- **Semantic Search**: Search across products and documents using natural language
- **Knowledge Graph**: Visualize relationships between entities
- **Natural Language Query**: Ask questions in plain English and get SQL results

## Architecture

The UI is built with:
- **Frontend**: React 18 with TypeScript
- **UI Framework**: Material-UI (MUI) v5
- **State Management**: React Context API with TanStack React Query
- **Visualization**: D3.js for graphs
- **Build Tool**: Vite
- **Hosting**: EC2 instance in private subnet with nginx

## Deployment

### Prerequisites

1. Phase 2 and Phase 3 stacks must be deployed
2. AWS CLI configured with appropriate profile
3. Node.js 18+ installed locally

### Deploy the UI Stack

The UI stack creates an EC2 instance in a private subnet to host the application.

```bash
# Set AWS environment variables
export AWS_PROFILE=oregon
export CDK_DEFAULT_ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export CDK_DEFAULT_REGION=us-west-2

# Deploy the UI stack
cd infrastructure
npx cdk deploy SemanticLayerUIStack --require-approval never
```

**Resources Created:**
- EC2 t3.medium instance in private subnet
- Security group allowing HTTP (80) from VPC
- IAM role with Systems Manager and API Gateway access
- Nginx web server configured as reverse proxy
- User data script for initial setup

### Build and Deploy the UI Application

Once the UI stack is deployed, build and deploy the application:

```bash
# 1. Get API Gateway URL
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --profile your-profile \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text)

# 2. Build the React application
cd frontend
echo "VITE_API_BASE_URL=$API_URL" > .env
npm install
npm run build

# 3. Get UI instance ID
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerUIStack \
  --profile your-profile \
  --query 'Stacks[0].Outputs[?OutputKey==`UIInstanceId`].OutputValue' \
  --output text)

# 4. Package and upload build artifacts
cd dist
tar czf ui-build.tar.gz *
aws s3 cp ui-build.tar.gz s3://your-data-bucket/ui-build.tar.gz

# 5. Deploy to EC2 instance via Systems Manager
aws ssm send-command \
  --instance-ids $INSTANCE_ID \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=["
    aws s3 cp s3://your-data-bucket/ui-build.tar.gz /tmp/ui-build.tar.gz &&
    sudo mkdir -p /opt/semantic-layer-ui/dist &&
    sudo tar xzf /tmp/ui-build.tar.gz -C /opt/semantic-layer-ui/dist &&
    sudo systemctl restart nginx
  "]' \
  --profile your-profile
```

### Local Development Build

To build and preview the UI locally:

```bash
# Get API Gateway URL
API_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerStack \
  --profile your-profile \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`].OutputValue' \
  --output text)

# Build and preview
cd frontend
echo "VITE_API_BASE_URL=$API_URL" > .env
npm install
npm run build
npm run preview
```

The preview will be available at `http://localhost:4173`.

## Accessing the UI

### From Within the VPC

The UI is hosted on a private EC2 instance and is only accessible from within the VPC.

**Get the UI URL:**
```bash
UI_URL=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerUIStack \
  --profile oregon \
  --query 'Stacks[0].Outputs[?OutputKey==`UIUrl`].OutputValue' \
  --output text)

echo "UI URL: $UI_URL"
```

**Access Options:**

1. **From Another EC2 Instance in the VPC:**
   ```bash
   curl $UI_URL
   # Or open in browser if you have a desktop environment
   ```

2. **Using Session Manager Port Forwarding:**
   ```bash
   # Get instance ID
   INSTANCE_ID=$(aws cloudformation describe-stacks \
     --stack-name SemanticLayerUIStack \
     --profile oregon \
     --query 'Stacks[0].Outputs[?OutputKey==`UIInstanceId`].OutputValue' \
     --output text)

   # Forward port 80 to local port 8080
   aws ssm start-session \
     --target $INSTANCE_ID \
     --document-name AWS-StartPortForwardingSession \
     --parameters '{"portNumber":["80"],"localPortNumber":["8080"]}' \
     --profile oregon

   # Access at http://localhost:8080
   ```

3. **Via VPN or Direct Connect:**
   If you have a VPN or Direct Connect set up to your VPC, you can access the UI directly using the private IP address.

### Connect to the Instance

To troubleshoot or manage the UI instance:

```bash
# Get instance ID
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerUIStack \
  --profile oregon \
  --query 'Stacks[0].Outputs[?OutputKey==`UIInstanceId`].OutputValue' \
  --output text)

# Connect via Session Manager
aws ssm start-session \
  --target $INSTANCE_ID \
  --profile oregon
```

Once connected, useful commands:
```bash
# Check nginx status
sudo systemctl status nginx

# View nginx logs
sudo tail -f /var/log/nginx/error.log
sudo tail -f /var/log/nginx/access.log

# Check application files
ls -la /opt/semantic-layer-ui/dist

# Restart nginx
sudo systemctl restart nginx

# Redeploy application
sudo /opt/semantic-layer-ui/deploy.sh
```

## Features Guide

### 1. Dashboard

The dashboard provides an overview of the system with:
- Statistics cards showing counts of products, customers, orders, and documents
- Quick start guide
- System information

**Use Cases:**
- Get an overview of available data
- Navigate to other features
- Verify system connectivity

### 2. Data Discovery

Browse structured data from the Northwind database.

**Features:**
- **Products Tab**: View all products with details like price, stock, and category
- **Customers Tab**: Browse customer information including location
- **Tables Tab**: View database schema and table information
- Search and filter capabilities
- Pagination for large datasets

**Use Cases:**
- Explore the product catalog
- Find customer information
- Understand database structure
- Export product or customer lists

### 3. Semantic Search

Search across products and documents using natural language queries.

**Features:**
- Natural language search input
- Index selection (products or documents)
- Adjustable similarity threshold
- Result ranking by relevance score
- Metadata display

**Example Queries:**
- "dairy products from Europe"
- "cheese"
- "customer complaints"
- "quality issues"

**Use Cases:**
- Find products semantically similar to a description
- Search unstructured documents by content
- Discover related items
- Research product information

### 4. Knowledge Graph

Visualize relationships between entities in the Neptune graph database.

**Features:**
- Interactive D3.js force-directed graph
- Entity selection and depth control
- Relationship type filtering
- Zoom and pan capabilities
- Drag nodes to reposition
- Color-coded node types

**Example Entities:**
- "Queso Cabrales"
- "Maria Anders"
- "Tokyo Traders"

**Use Cases:**
- Discover relationships between products and suppliers
- Trace customer order history
- Visualize supply chain connections
- Understand document relationships

### 5. Natural Language Query

Ask questions about your data in plain English.

**Features:**
- Large text input for complex questions
- Example queries for guidance
- Results displayed in formatted table
- Query history (session-based)
- Export results as CSV or JSON

**Example Questions:**
- "Show me all products with low stock"
- "Which customers are from Germany?"
- "What are the top 5 most expensive products?"
- "List all orders from the last 6 months"

**Use Cases:**
- Explore data without writing SQL
- Generate reports
- Answer business questions
- Export query results

## Configuration

### Environment Variables

The UI application uses environment variables for configuration:

```bash
# frontend/.env
VITE_API_BASE_URL=https://your-api-id.execute-api.us-west-2.amazonaws.com/prod
```

This is automatically configured during deployment.

### Updating the API Endpoint

If the API Gateway URL changes:

1. Get the new API URL from CloudFormation
2. Rebuild the UI with the new endpoint:
   ```bash
   cd frontend
   echo "VITE_API_BASE_URL=$NEW_API_URL" > .env
   npm run build
   ```
3. Redeploy following the steps in "Build and Deploy the UI Application" above

## Troubleshooting

### UI Returns 404 or Shows Placeholder

The UI hasn't been deployed yet. Follow the steps in "Build and Deploy the UI Application" section above to build and deploy the UI.

### API Requests Fail

1. Check API Gateway URL is correct:
   ```bash
   aws cloudformation describe-stacks \
     --stack-name SemanticLayerStack \
     --profile your-profile \
     --query 'Stacks[0].Outputs[?OutputKey==`ApiUrl`]'
   ```

2. Verify API Gateway is deployed:
   ```bash
   aws cloudformation describe-stacks \
     --stack-name SemanticLayerStack \
     --profile your-profile \
     --query 'Stacks[0].Outputs[?contains(OutputKey, `Api`)]'
   ```

3. Check Lambda function logs for errors in CloudWatch

### Nginx Errors

Connect to the instance and check logs:
```bash
aws ssm start-session --target $INSTANCE_ID --profile oregon

# On the instance
sudo systemctl status nginx
sudo tail -f /var/log/nginx/error.log
```

### Build Failures

1. Ensure Node.js 18+ is installed: `node --version`
2. Clear node_modules and reinstall:
   ```bash
   cd frontend
   rm -rf node_modules package-lock.json
   npm install
   ```
3. Check for TypeScript errors: `npm run build`

## Development

### Local Development

Run the UI in development mode on your local machine:

```bash
cd frontend

# Create .env file with API URL
echo "VITE_API_BASE_URL=https://your-api.execute-api.us-west-2.amazonaws.com/prod" > .env

# Install dependencies
npm install

# Start dev server
npm run dev
```

The application will be available at `http://localhost:5173`.

### Making Changes

1. Edit components in `frontend/src/components/`
2. Test locally with `npm run dev`
3. Build and deploy following the steps in "Build and Deploy the UI Application" section above

## Cleanup

To remove the UI stack:

```bash
aws cloudformation delete-stack \
  --stack-name SemanticLayerUIStack \
  --profile oregon
```

## Future Enhancements

Planned features:
- Amazon Cognito authentication
- HTTPS with Application Load Balancer
- Real-time updates via WebSocket
- User preferences and saved queries
- Admin panel for data management
- Export and reporting features
- Advanced filtering and sorting
- Collaborative features

## Support

For issues or questions:
1. Check the logs on the EC2 instance
2. Verify all prerequisite stacks are deployed
3. Ensure API Gateway endpoints are accessible
4. Review CloudWatch logs for Lambda functions
5. Refer to the main README.md and CLAUDE.md for architecture details
