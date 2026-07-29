FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=4174 \
    DATABASE_PATH=/data/reputation_mvp.db \
    UPLOAD_DIR=/data/uploads

WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir -r requirements.txt
RUN mkdir -p /data/uploads

EXPOSE 4174
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4174/api/voc/health', timeout=3)"

CMD ["python", "integration_server.py"]
