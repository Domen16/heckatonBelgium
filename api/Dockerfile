# The REST API's runtime: a long-running web server (unlike the collector/agent jobs).
# Code for api, agent, collector and common is mounted at run time (see docker-compose.yml).
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
