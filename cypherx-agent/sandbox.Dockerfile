FROM python:3.11-slim
RUN pip install --no-cache-dir fastapi==0.115.6 httpx==0.28.1 requests==2.32.3
WORKDIR /workspace
CMD ["python", "-m", "unittest", "-v"]
