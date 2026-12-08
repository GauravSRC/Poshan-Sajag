"""Keep the API process lean.

LightGBM imports pandas, scikit-learn, dask and others opportunistically when they happen to be
installed (they are, in a development environment with the pipeline extras). The API only needs the
booster, so it imports LightGBM with those optional modules hidden. In a runtime-only install they are
absent anyway; this makes a dev run behave the same and keeps peak memory down.
"""

from __future__ import annotations

import sys
from types import ModuleType

OPTIONAL = ("pandas", "sklearn", "dask", "pyarrow", "matplotlib", "graphviz")


def import_lightgbm() -> ModuleType:
    if "lightgbm" in sys.modules:
        return sys.modules["lightgbm"]
    hidden = [m for m in OPTIONAL if m not in sys.modules]
    for m in hidden:
        sys.modules[m] = None  # type: ignore[assignment]  # makes `import m` raise ImportError
    try:
        import lightgbm
    finally:
        for m in hidden:
            if sys.modules.get(m, 0) is None:
                del sys.modules[m]
    return lightgbm


def heavy_modules_loaded() -> list[str]:
    return sorted(m for m in ("pandas", "sklearn", "splink", "duckdb", "pyarrow", "matplotlib", "shap")
                  if sys.modules.get(m) is not None)
