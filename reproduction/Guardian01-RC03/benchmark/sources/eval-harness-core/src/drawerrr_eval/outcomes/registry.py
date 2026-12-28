"""Load outcome plug-ins by name."""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path

from drawerrr_eval.outcomes.base import Outcome


def _load_entry_point(name: str) -> type[Outcome] | None:
    try:
        from importlib.metadata import entry_points
    except ImportError:
        return None

    eps = entry_points()
    group = "drawerrr_eval.outcomes"
    selected = None
    if hasattr(eps, "select"):
        selected = eps.select(group=group, name=name)
    else:
        selected = [ep for ep in eps.get(group, []) if ep.name == name]  # type: ignore[attr-defined]

    for ep in selected:
        loaded = ep.load()
        if isinstance(loaded, type) and issubclass(loaded, Outcome):
            return loaded
        if isinstance(loaded, Outcome):
            return type(loaded)
        if callable(loaded):
            inst = loaded()
            if isinstance(inst, Outcome):
                return type(inst)
        raise TypeError(f"Entry point {ep.name!r} is not a valid Outcome")

    return None


def _load_from_module(path: Path, name: str) -> type[Outcome]:
    spec = importlib.util.spec_from_file_location(f"drawerrr_outcome_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load outcome module from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    for attr in ("OUTCOME", "get_outcome", "Outcome"):
        if attr == "Outcome" and hasattr(mod, "Outcome"):
            obj = getattr(mod, "Outcome")
            if isinstance(obj, type) and issubclass(obj, Outcome):
                return obj
            continue
        if hasattr(mod, attr):
            obj = getattr(mod, attr)
            if callable(obj) and attr != "Outcome":
                instance = obj() if attr == "get_outcome" else obj()
                if isinstance(instance, Outcome):
                    return type(instance)
            elif isinstance(obj, Outcome):
                return type(obj)

    raise AttributeError(
        f"Outcome module {path} must expose OUTCOME, get_outcome(), or Outcome subclass"
    )


def load_outcome(name: str, *, module_path: Path | None = None) -> Outcome:
    if module_path is not None:
        cls = _load_from_module(module_path, name)
        inst = cls()
        if inst.name != name:
            raise ValueError(
                f"Outcome module declares name {inst.name!r}, expected {name!r}"
            )
        return inst

    cls = _load_entry_point(name)
    if cls is None:
        try:
            mod = importlib.import_module(f"drawerrr_eval.outcomes.{name}")
        except ModuleNotFoundError as e:
            raise LookupError(
                f"Unknown outcome {name!r}. Install a package that registers "
                f"entry point group 'drawerrr_eval.outcomes' or pass --outcome-module."
            ) from e
        for attr in ("OUTCOME", "get_outcome"):
            if hasattr(mod, attr):
                obj = getattr(mod, attr)
                return obj() if callable(obj) else obj
        raise LookupError(f"Module drawerrr_eval.outcomes.{name} has no OUTCOME")

    return cls()