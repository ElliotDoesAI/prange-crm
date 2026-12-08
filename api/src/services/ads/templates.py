from __future__ import annotations
import copy
import re
from typing import Any

_TOKEN_RE = re.compile("\\{\\{\\s*([a-zA-Z0-9_.]+)\\s*\\}\\}")


def render_tokens(value: Any, answers: dict[str, Any]) -> Any:
    if isinstance(value, str):

        def _sub(m: re.Match[str]) -> str:
            key = m.group(1)
            if key in answers and answers[key] is not None:
                return str(answers[key])
            return m.group(0)

        return _TOKEN_RE.sub(_sub, value)
    if isinstance(value, dict):
        return {k: render_tokens(v, answers) for k, v in value.items()}
    if isinstance(value, list):
        return [render_tokens(v, answers) for v in value]
    return value


def render_template(structure: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    return render_tokens(copy.deepcopy(structure or {}), answers or {})


def has_unresolved_tokens(value: Any) -> bool:
    if isinstance(value, str):
        return bool(_TOKEN_RE.search(value))
    if isinstance(value, dict):
        return any((has_unresolved_tokens(v) for v in value.values()))
    if isinstance(value, list):
        return any((has_unresolved_tokens(v) for v in value))
    return False


SEED_TEMPLATES: list[dict[str, Any]] = []
