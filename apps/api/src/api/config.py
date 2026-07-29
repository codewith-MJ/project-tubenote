from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_API_ROOT = Path(__file__).resolve().parents[2]  # apps/api
ENV_FILE = _API_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    # 빈 값 허용(앱 기동·테스트는 키 없이도 import 가능). 실제 인덱싱 워커가 LLM 을
    # 호출할 때 비어 있으면 OpenAI 클라이언트 생성에서 명시적으로 실패한다(사일런트 아님).
    OPENAI_API_KEY: str = ""
    # chapter_split 이 쓰는 모델. 코드 수정 없이 교체·비교가 가능하도록 설정값으로 노출.
    # 정량 비교(golden set)는 Phase 2 eval 에서. 기본은 비용 효율적인 mini.
    OPENAI_CHAT_MODEL: str = "gpt-4o-mini"
    # Ask answer 노드 전용 temperature(#66 U6 실험용). None = 제공자 기본값(현행 동작).
    # 빈 문자열은 float 파싱 오류로 기동이 실패하므로 .env 에는 값을 주거나 키 자체를 빼야 한다.
    OPENAI_ANSWER_TEMPERATURE: float | None = None
    FRONTEND_ORIGIN: str = "http://localhost:3000"
    # Postgres 직접 연결(postgres 역할 = RLS 우회). 기본값은 로컬 Supabase(supabase start).
    # psycopg3 드라이버 명시(+psycopg) — psycopg2 미설치.
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@127.0.0.1:54322/postgres"
    # 임베딩 런타임(Ollama)·모델·차원. 코드 수정 없이 교체·비교가 가능하도록 설정값으로 노출.
    # bge-m3 = 1024 고정(ADR/PRD). 모델 교체는 별도 마이그레이션 PR + ADR.
    OLLAMA_URL: str = "http://localhost:11434"
    EMBEDDING_MODEL: str = "bge-m3"
    EMBEDDING_DIM: int = 1024
    # 임베딩 런타임 선택(ADR 0014): "ollama"(로컬 dev 기본) | "huggingface"(배포 호스팅 추론).
    # 배포는 무거운 로컬 모델 대신 HF Inference API 로 임베딩을 보내 박스를 얇게 유지한다.
    EMBEDDING_RUNTIME: str = "ollama"
    # Hugging Face Inference API(배포 임베딩). 빈 값이면 호출 시점에 명시적으로 실패(사일런트 아님).
    HF_API_KEY: str = ""
    # HF 모델 id 는 repo 형식(BAAI/bge-m3) — Ollama 의 "bge-m3" 와 표기가 달라 별도 노출.
    # 차원은 EMBEDDING_DIM(1024) 공유.
    HF_EMBEDDING_MODEL: str = "BAAI/bge-m3"
    # Qdrant 벡터 DB(docker). 단일 collection + payload source 로 구분(ADR 0003).
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_COLLECTION: str = "chunks"
    # Qdrant Cloud 인증 키(ADR 0014). 로컬 docker 는 빈 값 → 배선에서 None 으로 떨궈 키 없이 연결.
    QDRANT_API_KEY: str = ""
    # 재정렬(factual Route Retrieve→Rerank). 인프로세스 실행(ADR 0001). 코드 수정 없이
    # 교체·비교가 가능하도록 설정값으로 노출. bge-reranker-v2-m3 = 다국어 cross-encoder.
    RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"
    # 실행 디바이스. auto = mac(MPS)·배포(CPU) 자동 선택. MPS 문제 시 "cpu" 강제. 해석은 어댑터.
    RERANKER_DEVICE: str = "auto"
    # 재정렬 런타임 선택(ADR 0014): "sentence_transformers"(로컬 dev 기본, 인프로세스) |
    # "cohere"(배포 호스팅 추론). 배포는 무거운 로컬 cross-encoder 대신 Cohere Rerank 로 보낸다.
    RERANKER_RUNTIME: str = "sentence_transformers"
    # Cohere Rerank(배포 재정렬). 빈 값이면 호출 시점에 명시적으로 실패(사일런트 아님).
    COHERE_API_KEY: str = ""
    # Cohere 재정렬 모델 id. 코드 수정 없이 교체·비교가 가능하도록 설정값으로 노출.
    COHERE_RERANK_MODEL: str = "rerank-v3.5"
    # LangSmith 트레이싱(ADR 0013). 기본 빈 값 = 꺼짐(키 없는 로컬·테스트는 무영향). 실제 활성화는
    # init_tracing 이 이 값을 os.environ 으로 옮겨야 동작한다(LangSmith SDK 는 os.environ 을 읽음).
    LANGSMITH_TRACING: str = ""
    LANGSMITH_API_KEY: str = ""
    LANGSMITH_PROJECT: str = "tubenote"
    LANGSMITH_ENDPOINT: str = ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
