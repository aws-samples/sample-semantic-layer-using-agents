#checkov:skip=CKV_DOCKER_2: AgentCore Runtime manages health checks at service level
#checkov:skip=CKV_DOCKER_3: AgentCore Runtime manages container execution
FROM public.ecr.aws/docker/library/python:3.12-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy agent code
COPY agent.py .

# Set the entrypoint
ENV BEDROCK_AGENTCORE_ENTRYPOINT="agent.py"

# Default environment variables (can be overridden at runtime)
ENV MODEL_ID="global.anthropic.claude-sonnet-4-5-20250929-v1:0"

# Expose port for AgentCore Runtime
EXPOSE 8080

# Run the agent
# Suppressed: Following AWS Bedrock AgentCore documentation which does not specify USER directive.
# AgentCore Runtime manages container execution context.
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["python", "-m", "bedrock_agentcore"]
