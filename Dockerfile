FROM python:3.11-slim

WORKDIR /app
RUN useradd --create-home --shell /bin/sh appuser

COPY compliance/ ./compliance/
COPY data/styles.json data/backlog_urls.json ./data/
COPY web/ ./web/
COPY server.py prompt_engine.py ingest_site.py starter_html.py studio_engine.py billing_store.py ./

RUN mkdir -p /app/data && chown -R appuser:appuser /app
USER appuser

EXPOSE 8766
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/api/health', timeout=3)"

CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8766"]
