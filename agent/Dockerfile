# The agent's runtime. Same idea as the collector: a short-lived job, code mounted live.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agent ./agent
ENTRYPOINT ["python", "-m", "agent"]
