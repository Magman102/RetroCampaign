"""Serializes plain Python data to a Lua 5.1 table literal.

Only data: dict, list/tuple, str, int, float, bool. `None` values in dicts are dropped
(Lua has no nil fields); `None` inside a list is an error because it would make a hole.
Output is deterministic: dict keys keep insertion order, so build dicts in a stable
order.
"""

from __future__ import annotations

import math
import re
from typing import Any

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LUA_KEYWORDS = frozenset(
    "and break do else elseif end false for function if in local nil not or repeat "
    "return then true until while".split()
)

# Lua 5.1 allows 2^18 constants per function (opcode operand Bx). The data file is one
# chunk, so every distinct number and string in it counts against that limit.
LUA51_MAX_CONSTANTS = 262143


def _string(s: str) -> str:
    out = ['"']
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\%03d" % ord(ch))
        else:
            out.append(ch)  # written as UTF-8 bytes; Lua strings are byte strings
    out.append('"')
    return "".join(out)


def _number(n: float | int) -> str:
    if isinstance(n, bool):
        raise TypeError("bool is not a number")
    if isinstance(n, int):
        return str(n)
    if math.isnan(n) or math.isinf(n):
        raise ValueError(f"cannot serialize {n!r} to Lua data")
    if n == int(n) and abs(n) < 1e15:
        return str(int(n))
    return repr(n)


def _key(k: Any) -> str:
    if isinstance(k, bool):
        raise TypeError("bool keys are not supported")
    if isinstance(k, int):
        return f"[{k}]"
    if isinstance(k, str):
        if _IDENT.match(k) and k not in _LUA_KEYWORDS:
            return k
        return f"[{_string(k)}]"
    raise TypeError(f"unsupported Lua table key type: {type(k).__name__}")


class _Writer:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.constants: set[Any] = set()

    def value(self, v: Any, indent: int, path: str) -> None:
        if isinstance(v, bool):
            self.parts.append("true" if v else "false")
        elif isinstance(v, (int, float)):
            text = _number(v)
            self.constants.add(("n", text))
            self.parts.append(text)
        elif isinstance(v, str):
            self.constants.add(("s", v))
            self.parts.append(_string(v))
        elif isinstance(v, dict):
            self.table_from_dict(v, indent, path)
        elif isinstance(v, (list, tuple)):
            self.table_from_list(v, indent, path)
        elif v is None:
            raise ValueError(f"None inside a list at {path}")
        else:
            raise TypeError(f"unsupported type {type(v).__name__} at {path}")

    def _is_flat(self, values: Any) -> bool:
        return all(isinstance(x, (bool, int, float, str)) for x in values)

    def table_from_dict(self, d: dict[Any, Any], indent: int, path: str) -> None:
        items = [(k, v) for k, v in d.items() if v is not None]
        if not items:
            self.parts.append("{}")
            return
        flat = len(items) <= 6 and self._is_flat(v for _, v in items)
        pad = "\t" * (indent + 1)
        self.parts.append("{ " if flat else "{\n")
        for i, (k, v) in enumerate(items):
            if isinstance(k, str):
                self.constants.add(("s", k))
            else:
                self.constants.add(("n", str(k)))
            if not flat:
                self.parts.append(pad)
            self.parts.append(_key(k) + " = ")
            self.value(v, indent + 1, f"{path}.{k}")
            if flat:
                self.parts.append(", " if i < len(items) - 1 else " ")
            else:
                self.parts.append(",\n")
        self.parts.append("}" if flat else "\t" * indent + "}")

    def table_from_list(self, values: Any, indent: int, path: str) -> None:
        values = list(values)
        if not values:
            self.parts.append("{}")
            return
        if self._is_flat(values) and len(values) <= 16:
            self.parts.append("{ ")
            for i, v in enumerate(values):
                self.value(v, indent + 1, f"{path}[{i + 1}]")
                self.parts.append(", " if i < len(values) - 1 else " ")
            self.parts.append("}")
            return
        pad = "\t" * (indent + 1)
        self.parts.append("{\n")
        for i, v in enumerate(values):
            self.parts.append(pad)
            self.value(v, indent + 1, f"{path}[{i + 1}]")
            self.parts.append(",\n")
        self.parts.append("\t" * indent + "}")


def dumps(name: str, data: dict[str, Any], header: str = "") -> tuple[str, int]:
    """Returns (`<name> = { ... }` source text, number of distinct constants)."""
    if not _IDENT.match(name):
        raise ValueError(f"{name!r} is not a Lua identifier")
    w = _Writer()
    w.table_from_dict(data, 0, name)
    head = "".join(f"-- {line}\n" for line in header.splitlines())
    text = f"{head}{name} = " + "".join(w.parts) + "\n"
    return text, len(w.constants)
