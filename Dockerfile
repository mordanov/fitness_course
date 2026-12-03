FROM python:3.12-slim

WORKDIR /app

COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ ./server/

# offline/ is mounted as a volume at runtime; empty dir is a fallback
RUN mkdir -p offline

EXPOSE 8000

CMD ["uvicorn", "server.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
