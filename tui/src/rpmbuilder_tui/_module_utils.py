from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path
from types import ModuleType

__all__ = ["ensure_module_utils_path", "load_module_util"]

_logger = logging.getLogger(__name__)


def ensure_module_utils_path(collection_root: Path) -> Path:
    """Add ``<collection_root>/plugins/module_utils`` to ``sys.path`` if present.

    Args:
        collection_root: Root directory of the ``syncopated.rpmbuilder`` collection.

    Returns:
        Resolved path to the ``plugins/module_utils`` directory.
    """
    module_utils_dir = (collection_root / "plugins" / "module_utils").resolve()
    module_utils_str = str(module_utils_dir)
    if module_utils_dir.is_dir() and module_utils_str not in sys.path:
        sys.path.insert(0, module_utils_str)
        _logger.debug("Added %s to sys.path", module_utils_str)
    return module_utils_dir


def _exec_module_from_path(name: str, module_path: Path) -> ModuleType | None:
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        return None

    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(name, None)
        _logger.warning("Failed to load module util %s: %s", module_path, exc)
        return None
    return module


def load_module_util(name: str, collection_root: Path) -> ModuleType | None:
    """Load a module from ``<collection_root>/plugins/module_utils/<name>.py``.

    Args:
        name: Module stem name (e.g. ``"repo"``, ``"spec"``, ``"copr_api"``).
        collection_root: Root directory of the ``syncopated.rpmbuilder`` collection.

    Returns:
        Loaded module object, or ``None`` if the file does not exist or fails to load.
    """
    if name in sys.modules:
        return sys.modules[name]

    module_path = (collection_root / "plugins" / "module_utils" / f"{name}.py").resolve()
    if not module_path.is_file():
        _logger.debug("Module util not found: %s", module_path)
        return None

    return _exec_module_from_path(name, module_path)
