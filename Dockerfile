FROM python:3.11-slim

WORKDIR /app

# Install dependencies safely
COPY orchestrator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy orchestrator source
COPY orchestrator ./orchestrator

EXPOSE 8080 8000

# Run orchestrator as a module
CMD ["python", "-m", "orchestrator.orchestrator"]
