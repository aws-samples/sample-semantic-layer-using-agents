# Semantic Layer Frontend UI

React + TypeScript + Vite frontend application for the Semantic Layer system.

## Features

- **Dashboard**: Overview of semantic layer capabilities and recent activity
- **Data Discovery**: Explore tables, products, customers, orders, and suppliers
- **Semantic Search**: Vector-based semantic search across products and documents
- **Knowledge Graph**: Visualize entity relationships in Neptune graph database
- **Natural Language Query**: Query structured data using natural language (text-to-SQL)
- **Agent Orchestrator**: Complex multi-source queries with real-time progress tracking

## Development

### Prerequisites

- Node.js 18+ and npm
- AWS credentials configured (for API access)

### Setup

```bash
# Install dependencies
npm install

# Configure environment
cp .env.example .env
# Edit .env and set VITE_API_BASE_URL to your API Gateway URL

# Start development server
npm run dev
```

The app will be available at http://localhost:5173/

### Build

```bash
npm run build
```

## Deployment

### Deploy to UI Instance

The frontend is deployed to an EC2 instance in the VPC that serves the UI via nginx.

**Automated Deployment:**

```bash
# Set AWS profile (if not using default)
export AWS_PROFILE=oregon

# Run deployment script
./deploy.sh
```

**Manual Deployment:**

```bash
# 1. Build the frontend
npm run build

# 2. Create archive
tar -czf dist.tar.gz -C dist .

# 3. Upload to S3
aws s3 cp dist.tar.gz s3://semantic-layer-data-<YOUR_AWS_ACCOUNT_ID>-us-west-2/ui/dist.tar.gz

# 4. Get instance ID
INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name SemanticLayerUIStack \
  --query 'Stacks[0].Outputs[?OutputKey==`UIInstanceId`].OutputValue' \
  --output text)

# 5. Deploy via SSM
aws ssm send-command \
  --instance-ids $INSTANCE_ID \
  --document-name "AWS-RunShellScript" \
  --parameters 'commands=[
    "aws s3 cp s3://semantic-layer-data-<YOUR_AWS_ACCOUNT_ID>-us-west-2/ui/dist.tar.gz /tmp/dist.tar.gz",
    "rm -rf /opt/semantic-layer-ui/dist/*",
    "tar -xzf /tmp/dist.tar.gz -C /opt/semantic-layer-ui/dist/",
    "chown -R nginx:nginx /opt/semantic-layer-ui/dist",
    "chmod -R 755 /opt/semantic-layer-ui/dist",
    "systemctl reload nginx",
    "rm /tmp/dist.tar.gz"
  ]'
```

### Access

The UI is accessible at **http://10.0.3.99** from within the VPC only. To access from your local machine:

1. Connect to the Neptune jump host or use SSM Session Manager
2. Access the UI URL from within the VPC

## Project Structure

```
frontend/
├── src/
│   ├── components/          # React components
│   │   ├── Dashboard/
│   │   ├── DataDiscovery/
│   │   ├── SemanticSearch/
│   │   ├── GraphVisualization/
│   │   ├── NaturalLanguageQuery/
│   │   ├── AgentOrchestrator/  # NEW: Complex agent queries
│   │   ├── layout/
│   │   └── common/
│   ├── services/            # API service layer
│   │   └── api.ts
│   ├── types/               # TypeScript types
│   │   └── index.ts
│   ├── App.tsx              # Main app component
│   └── main.tsx             # Entry point
├── dist/                    # Build output (generated)
├── .env                     # Environment configuration
├── deploy.sh                # Deployment script
└── README.md
```

## Technology Stack

- **React 19**: UI framework
- **TypeScript**: Type safety
- **Vite**: Build tool and dev server
- **Material-UI (MUI)**: Component library
- **React Router**: Navigation
- **TanStack Query**: Data fetching and caching
- **Axios**: HTTP client
- **D3.js**: Graph visualizations
- **Recharts**: Charts and analytics
- **React Markdown**: Markdown rendering (for agent results)

## API Integration

The frontend connects to the Semantic Layer API Gateway endpoints:

- `/v3/query` - Text-to-SQL queries
- `/v3/embeddings` - Vector search
- `/v3/reasoning` - Graph reasoning
- `/v3/agents` - MCP agent suite
- `/v3/orchestrate` - Agent orchestrator (direct)
- `/v3/orchestrate/start` - Start async execution
- `/v3/orchestrate/status/{id}` - Poll execution status
- `/v3/orchestrate/result/{id}` - Get execution result

Configure the API URL in `.env`:

```bash
VITE_API_BASE_URL=https://your-api-gateway-url.com/prod
```

## Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Babel](https://babeljs.io/) (or [oxc](https://oxc.rs) when used in [rolldown-vite](https://vite.dev/guide/rolldown)) for Fast Refresh
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/) for Fast Refresh

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend updating the configuration to enable type-aware lint rules:

```js
export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...

      // Remove tseslint.configs.recommended and replace with this
      tseslint.configs.recommendedTypeChecked,
      // Alternatively, use this for stricter rules
      tseslint.configs.strictTypeChecked,
      // Optionally, add this for stylistic rules
      tseslint.configs.stylisticTypeChecked,

      // Other configs...
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])
```

You can also install [eslint-plugin-react-x](https://github.com/Rel1cx/eslint-react/tree/main/packages/plugins/eslint-plugin-react-x) and [eslint-plugin-react-dom](https://github.com/Rel1cx/eslint-react/tree/main/packages/plugins/eslint-plugin-react-dom) for React-specific lint rules:

```js
// eslint.config.js
import reactX from 'eslint-plugin-react-x'
import reactDom from 'eslint-plugin-react-dom'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...
      // Enable lint rules for React
      reactX.configs['recommended-typescript'],
      // Enable lint rules for React DOM
      reactDom.configs.recommended,
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])
```
