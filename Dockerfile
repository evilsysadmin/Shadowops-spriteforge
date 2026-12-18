FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 forge && mkdir /data && chown forge /data
COPY forge.py image_export.py live_progress.py ./
COPY web/ web/
USER forge
ENV FORGE_DB=/data/forge.sqlite3
EXPOSE 8080
CMD ["uvicorn","forge:create_app","--factory","--host","0.0.0.0","--port","8080"]
