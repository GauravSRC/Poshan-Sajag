import os
import sys
import tempfile
from pathlib import Path

# Tests never use real providers or the developer's local database.
os.environ.setdefault("LLM_PROVIDER", "none")
os.environ.setdefault("VOICE_PROVIDER_ORDER", "mock,browser")
os.environ.setdefault("APP_ENV", "test")
_tmp = Path(tempfile.mkdtemp(prefix="poshan-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-use-0123456789")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
