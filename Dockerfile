FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
COPY src /app/src
COPY data /app/data
EXPOSE 21360
CMD ["sh", "-c", "python3 -m roundkey --db /state/index.db load && exec python3 -m roundkey --db /state/index.db serve --host 0.0.0.0 --port 21360"]
