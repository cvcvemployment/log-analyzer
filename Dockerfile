FROM python:3.12-slim
WORKDIR /app
RUN pip install requests --no-cache-dir
