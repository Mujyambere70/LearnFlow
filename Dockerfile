FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN --mount=type=bind,source=requirements.lock,target=/app/requirements.lock \
    --mount=type=secret,id=build_ca \
    apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi && pip install --no-cache-dir --require-hashes -r requirements.lock \
    && useradd --create-home --uid 10001 learnflow \
    && mkdir -p instance && chown learnflow instance
RUN --mount=type=bind,source=tools/speech_assets.py,target=/tmp/speech_assets.py python /tmp/speech_assets.py
COPY --chown=learnflow:learnflow . ./
USER learnflow
EXPOSE 8080
CMD ["gunicorn","--bind","0.0.0.0:8080","--workers","2","--threads","2","--timeout","120","app:create_app()"]
