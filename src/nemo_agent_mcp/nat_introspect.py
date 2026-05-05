"""Introspection helpers around the NVIDIA NeMo Agent Toolkit (`nvidia-nat`).

Loads the global NAT type registry once and exposes it as JSON-friendly data
structures for an MCP tool surface.
"""
from __future__ import annotations

import json
from typing import Any

from nat.cli.type_registry import GlobalTypeRegistry
from nat.data_models.component import ComponentEnum
from nat.runtime.loader import PluginTypes, discover_and_register_plugins
from pydantic.json_schema import GenerateJsonSchema


class _TolerantSchemaGen(GenerateJsonSchema):
    """Render NAT custom Ref types (LLMRef, FunctionRef, ...) as plain strings
    instead of raising ``PydanticInvalidForJsonSchema``."""

    def handle_invalid_for_json_schema(self, schema, error_info):  # type: ignore[override]
        return {"type": "string", "description": f"NAT reference: {error_info}"}

_INITIALIZED = False


def ensure_plugins_loaded() -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    discover_and_register_plugins(PluginTypes.ALL)
    _INITIALIZED = True


def list_component_types() -> list[str]:
    return [ct.value for ct in ComponentEnum]


def _registry_buckets():
    """Yield (component_type_value, iterable_of_config_classes) for every
    bucket the registry exposes. The internal attribute names follow the
    ``_registered_<x>`` convention used by ``TypeRegistry``."""
    ensure_plugins_loaded()
    reg = GlobalTypeRegistry.get()
    yield "function", reg._registered_functions
    yield "function_group", reg._registered_function_groups
    yield "llm_provider", reg._registered_llm_provider_infos
    yield "embedder_provider", getattr(reg, "_registered_embedder_provider_infos", [])
    yield "evaluator", [
        i for i in getattr(reg, "_registered_evaluators", [])
    ]
    yield "ttc_strategy", [
        i for i in getattr(reg, "_registered_ttc_strategies", [])
    ]
    yield "memory", getattr(reg, "_registered_memory", [])
    yield "object_store", getattr(reg, "_registered_object_stores", [])
    yield "auth_provider", getattr(reg, "_registered_auth_providers", [])
    yield "logging", getattr(reg, "_registered_logging_methods", [])
    yield "tracing", getattr(reg, "_registered_telemetry_exporters", [])
    yield "registry_handler", getattr(reg, "_registered_registry_handlers", [])
    yield "front_end", getattr(reg, "_registered_front_ends", [])
    yield "retriever_provider", getattr(reg, "_registered_retriever_provider_infos", [])


def _name_of(info: Any) -> str | None:
    """Best-effort name extraction from a registered config class or info."""
    if hasattr(info, "static_type") and callable(info.static_type):
        try:
            return info.static_type()
        except Exception:
            pass
    name = getattr(info, "name", None) or getattr(info, "type_name", None)
    if name:
        return str(name)
    return None


def _config_class_of(info: Any) -> type | None:
    """If `info` is itself a pydantic model class with model_json_schema, return it.
    Otherwise look for a `config_type`/`config_class` attribute pointing at one.
    """
    if isinstance(info, type) and hasattr(info, "model_json_schema"):
        return info
    for attr in ("config_type", "config_class", "config"):
        cfg = getattr(info, attr, None)
        if isinstance(cfg, type) and hasattr(cfg, "model_json_schema"):
            return cfg
    return None


def list_components(component_type: str | None = None) -> dict[str, list[str]]:
    """List registered NAT component names, optionally filtered by component type."""
    out: dict[str, list[str]] = {}
    for ct_value, bucket in _registry_buckets():
        if component_type and ct_value != component_type:
            continue
        names: list[str] = []
        for info in bucket:
            n = _name_of(info)
            if n:
                names.append(n)
        out[ct_value] = sorted(set(names))

    # llm_client and tool_wrapper need special handling (nested dicts)
    if component_type in (None, "llm_client"):
        try:
            entries = GlobalTypeRegistry.get().get_registered_types_by_component_type(
                ComponentEnum.LLM_CLIENT
            )
            cleaned = []
            for e in entries:
                if isinstance(e, list):
                    cleaned.extend(str(x) for x in e)
                else:
                    cleaned.append(str(e))
            out["llm_client"] = sorted(set(cleaned))
        except Exception:
            out.setdefault("llm_client", [])

    if component_type in (None, "tool_wrapper"):
        try:
            wrappers = list(GlobalTypeRegistry.get()._registered_tool_wrappers)
            out["tool_wrapper"] = sorted(str(w) for w in wrappers)
        except Exception:
            out.setdefault("tool_wrapper", [])

    return out


def _strip_unserializable(schema: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(schema, default=str))


def _find_config_class(component_type: str, name: str) -> type | None:
    for ct_value, bucket in _registry_buckets():
        if ct_value != component_type:
            continue
        for info in bucket:
            if _name_of(info) == name:
                cls = _config_class_of(info)
                if cls is not None:
                    return cls
    return None


def get_component_schema(component_type: str, name: str) -> dict[str, Any]:
    """Return a JSON-schema-style description of a component's YAML config block.

    The schema reflects the pydantic model that backs the component's `_type`
    discriminator, so all fields, defaults, and constraints are exposed.
    """
    cls = _find_config_class(component_type, name)
    if cls is None:
        raise ValueError(
            f"Could not resolve config class for {component_type}/{name}. "
            "Check `list_components` for the registered name."
        )
    schema = cls.model_json_schema(schema_generator=_TolerantSchemaGen)
    return {
        "component_type": component_type,
        "name": name,
        "config_class": f"{cls.__module__}.{cls.__name__}",
        "schema": _strip_unserializable(schema),
    }


def summarize_registry() -> dict[str, Any]:
    """High-level summary tailored for agent design."""
    components = list_components()
    summary = {ct: len(items) for ct, items in components.items()}

    function_names = components.get("function", [])
    agents = sorted(
        n for n in function_names
        if n.endswith("_agent") or n in {
            "react_agent", "tool_calling_agent", "rewoo_agent",
            "reasoning_agent", "responses_api_agent", "router_agent",
            "auto_memory_agent", "per_user_react_agent",
        }
    )
    tools = sorted(set(function_names) - set(agents))
    return {
        "counts": summary,
        "agents": agents,
        "tools_and_functions": tools,
        "llm_providers": components.get("llm_provider", []),
        "evaluators": components.get("evaluator", []),
        "ttc_strategies": components.get("ttc_strategy", []),
        "tracing_exporters": components.get("tracing", []),
        "tool_wrappers": components.get("tool_wrapper", []),
        "function_groups": components.get("function_group", []),
    }
