# The collector's runtime: a small Linux box with Python and two libraries.
# Code is mounted from ./collector at run time (see docker-compose.yml), so editing
# a .py file needs no rebuild; only a change to requirements.txt does.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY collector ./collector
ENTRYPOINT ["python", "-m", "collector"]
