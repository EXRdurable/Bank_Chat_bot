"""FastAPI application entrypoint and startup hooks."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import init_database
from routers.chat import router as chat_router
from routers.users import auth_router, policy_router, router as users_router
from services.intent_classifier import get_model


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prepare shared runtime state before the API starts serving requests."""
    init_database()
    get_model()
    yield


app = FastAPI(title="BankChatbot API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(chat_router)
app.include_router(policy_router)


@app.get("/health")
def health():
    """Small healthcheck used by local tooling and deployment probes."""
    return {"status": "ok"}
