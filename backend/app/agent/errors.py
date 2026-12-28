from typing import Any


def make_tool_error(code: str, message: str, recoverable: bool = True) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {
            "code": code,
            "message": message,
            "recoverable": recoverable,
        },
    }


def make_tool_success(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}
