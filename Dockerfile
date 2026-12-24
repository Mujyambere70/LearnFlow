FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 learnflow && mkdir -p instance && chown learnflow instance
COPY --chown=learnflow:learnflow *.py ./
COPY --chown=learnflow:learnflow study_words.json ./
COPY --chown=learnflow:learnflow templates templates
COPY --chown=learnflow:learnflow static static
COPY --chown=learnflow:learnflow translations translations
USER learnflow
EXPOSE 8080
CMD ["gunicorn","--bind","0.0.0.0:8080","--workers","2","--threads","2","--timeout","120","app:create_app()"]
