import os
from pathlib import Path
from urllib.parse import urlsplit


def _load_dotenv():
    # minimal .env loader (no extra dep)
    for p in [Path.cwd() / ".env", Path(__file__).resolve().parent.parent / ".env"]:
        if p.exists():
            for line in p.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                os.environ.setdefault(k, v)
            break


_load_dotenv()


def get_default_base_url() -> str:
    return os.environ.get(
        "OPENAI_BASE_URL", os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    )


def get_default_api_key() -> str:
    return os.environ.get("OPENAI_API_KEY", os.environ.get("OLLAMA_API_KEY", "ollama"))


def get_default_model() -> str:
    if os.environ.get("MODEL", "").strip():
        return os.environ["MODEL"].strip()
    if urlsplit(get_default_base_url()).hostname == "openrouter.ai":
        return "openrouter/free"
    return "gemma3:4b"


def has_api_key() -> bool:
    k = get_default_api_key()
    return bool(k and k != "ollama")
