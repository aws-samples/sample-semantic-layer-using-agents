#checkov:skip=CKV_DOCKER_2: AgentCore Runtime manages health checks at service level
#checkov:skip=CKV_DOCKER_3: AgentCore Runtime manages container execution
FROM public.ecr.aws/docker/library/python:3.11-slim

WORKDIR /app

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install AWS OpenTelemetry for observability
RUN pip install --no-cache-dir aws-opentelemetry-distro==0.10.1

# AWS region will be set by AgentCore Runtime or CDK stack at deployment time

# Create non-root user for security
RUN useradd -m -u 1000 bedrock_agentcore
USER bedrock_agentcore

# Expose port 8080 for HTTP protocol (AgentCore default)
EXPOSE 8080

# Copy application code
COPY --chown=bedrock_agentcore:bedrock_agentcore . .

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import http.client; conn = http.client.HTTPConnection('localhost', 8080); conn.request('GET', '/ping'); r = conn.getresponse(); exit(0 if r.status == 200 else 1)" || exit 1

# Run with OpenTelemetry instrumentation
CMD ["opentelemetry-instrument", "python", "entrypoint.py"]
