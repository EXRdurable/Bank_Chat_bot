import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


BASE_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BASE_DIR.parent


def env_flag(name: str, default: str = 'false') -> bool:
    return os.getenv(name, default).strip().lower() in {'1', 'true', 'yes', 'on'}

if load_dotenv is not None:
    for env_path in (BASE_DIR / '.env', PROJECT_ROOT / '.env'):
        if env_path.exists():
            load_dotenv(env_path, override=False)

ML_DIR = PROJECT_ROOT / 'ml'
SECRET_KEY = os.getenv('BANKBOT_SECRET_KEY', 'bankbot-dev-secret-change-me')
TOKEN_TTL_SECONDS = 60 * 60 * 24
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://localhost:11434/api/generate')
OLLAMA_MODEL = os.getenv('OLLAMA_MODEL', 'llama2:7b')
REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
TRANSFER_ENTITY_MODEL_NAME = os.getenv('TRANSFER_ENTITY_MODEL_NAME', 'primel/transactor-aiba')
TRANSFER_ENTITY_MODEL_ONLY = env_flag('TRANSFER_ENTITY_MODEL_ONLY', 'false')

POSTGRES_CONFIG = {
    'dbname': os.getenv('POSTGRES_DB', 'bankchatbot'),
    'user': os.getenv('POSTGRES_USER', 'postgres'),
    'password': os.getenv('POSTGRES_PASSWORD', '2044'),
    'host': os.getenv('POSTGRES_HOST', 'localhost'),
    'port': int(os.getenv('POSTGRES_PORT', '5432')),
}

INTENT_MODEL_PATH = ML_DIR / 'bank_intent_model.pkl'
