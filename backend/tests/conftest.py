import os
import sys
import tempfile
from pathlib import Path

# Tests never use real providers or the developer's local database.
# tests must never read a developer's .env (it may hold live keys) or inherit keys from the shell
for _name in list(os.environ):
    if _name.endswith(("_API_KEY", "_USER_ID")) or _name in ("LLM_PROVIDER", "OPENAI_COMPAT_BASE_URL"):
        del os.environ[_name]
os.environ.setdefault("LLM_PROVIDER", "none")
os.environ.setdefault("VOICE_PROVIDER_ORDER", "mock,browser")
os.environ.setdefault("APP_ENV", "test")
os.environ["STARTUP_WAIT"] = "true"
_tmp = Path(tempfile.mkdtemp(prefix="poshan-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-use-0123456789")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from poshan.core.config import Settings  # noqa: E402

Settings.model_config["env_file"] = None

import pytest  # noqa: E402

from poshan.providers import registry  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_provider_state() -> None:
    registry.reset()  # circuit breakers and daily spend must not leak between tests
