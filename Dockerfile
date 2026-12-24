# One recipe, two images: the web app and the worker. They run the same code and only start differently.
FROM python:3.13-slim AS base
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 DATA_DIR=/app/data
# Libraries first: they change rarely, so Docker can reuse this layer when only our code changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra aws --extra openai --extra langfuse --extra llamaparse --no-install-project
COPY README.md ./
COPY src ./src
COPY data/evals ./data/evals
RUN uv sync --frozen --no-dev --extra aws --extra openai --extra langfuse --extra llamaparse --no-editable

# The web app. The adapter turns Lambda events into normal HTTP, so FastAPI needs no change and answers can stream.
FROM base AS api
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 /lambda-adapter /opt/extensions/lambda-adapter
ENV PORT=8080 AWS_LWA_INVOKE_MODE=response_stream AWS_LWA_READINESS_CHECK_PATH=/healthz
EXPOSE 8080
CMD ["uvicorn", "docintel.api.app:app", "--host", "0.0.0.0", "--port", "8080"]

# The worker. Lambda calls the handler once per message.
FROM base AS worker
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["docintel.lambda_worker.handler"]
