"""The workbench's features. Each is one module in this package exporting any of:

    register(admin, services)     add its reads, commands and streams
    picture(root, snap) -> dict   what it adds to a notebook's picture, under story[<module name>]
    desk(ctx, services) -> dict   what it adds to GET /api/desk, under features[<module name>]

Modules are discovered, so adding a feature adds a file and edits nothing shared.
"""
from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from typing import Any


def modules() -> list[Any]:
    return [importlib.import_module(f"{__name__}.{m.name}") for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name)
            if not m.name.startswith("_")]


def register_all(admin: Any, services: Any) -> None:
    from ..agent import routes as agent_routes

    agent_routes.register(admin, services)
    for module in modules():
        register: Callable[..., None] | None = getattr(module, "register", None)
        if register is not None:
            register(admin, services)


def pictures() -> dict[str, Callable[..., Any]]:
    """Feature name -> its picture function, for the hub to call (each under its own try/except)."""
    return {m.__name__.rsplit(".", 1)[1]: m.picture for m in modules() if hasattr(m, "picture")}
