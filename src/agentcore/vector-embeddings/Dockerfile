# checkov:skip=CKV_DOCKER_2:AgentCore Runtime manages health checks at service level
# checkov:skip=CKV_DOCKER_3:Following AWS Bedrock AgentCore documentation - runtime manages container execution context
FROM public.ecr.aws/amazonlinux/amazonlinux:2023

# Install Python 3.11
RUN yum update -y && \
    yum install -y python3.11 python3.11-pip && \
    yum clean all

# Set Python 3.11 as default
RUN ln -sf /usr/bin/python3.11 /usr/bin/python3 && \
    ln -sf /usr/bin/python3.11 /usr/bin/python && \
    ln -sf /usr/bin/pip3.11 /usr/bin/pip3 && \
    ln -sf /usr/bin/pip3.11 /usr/bin/pip

# Set working directory
WORKDIR /app

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY entrypoint.py agent_logic.py ./

# AgentCore will set the Python path and invoke the app
ENV PYTHONUNBUFFERED=1

# The entrypoint is handled by AgentCore Runtime
# Suppressed: Following AWS Bedrock AgentCore documentation which does not specify USER directive.
# AgentCore Runtime manages container execution context.
# Reference: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["python", "-c", "from entrypoint import app; app.run()"]
