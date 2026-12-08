import os
import sys
from pathlib import Path

# Tests never use real providers or the developer's local database.
os.environ.setdefault("LLM_PROVIDER", "none")
os.environ.setdefault("VOICE_PROVIDER_ORDER", "mock,browser")
os.environ.setdefault("APP_ENV", "test")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
