# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim
WORKDIR /app

# 1) 의존성만 먼저 설치(레이어 캐싱). 프로젝트 자체는 PYTHONPATH 로 노출하므로 설치 생략.
#    배포는 무거운 local 그룹(torch·ollama·sentence-transformers)·dev 그룹을 제외해 얇은 이미지로 만든다(ADR 0014).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-group local --no-install-project

# 2) 소스 복사(소스 변경이 의존성 레이어를 무효화하지 않도록 분리).
COPY apps/api/src ./apps/api/src

ENV PATH="/app/.venv/bin:$PATH"
# 최상위 import(adapters·application·domain·ports·graph·api) 해석을 위해 src 를 경로에 명시한다(src-layout 핵심).
ENV PYTHONPATH=/app/apps/api/src

EXPOSE 8000
# Railway 가 $PORT 를 주입한다. 단일 프로세스 전제(InMemoryProgressBroker 인메모리) — --workers 미지정=기본 1.
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
