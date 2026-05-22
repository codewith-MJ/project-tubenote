from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config import get_settings

settings = get_settings()

app = FastAPI(title="TubeNote API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
