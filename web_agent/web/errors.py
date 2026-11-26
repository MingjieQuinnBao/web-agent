"""Serialize language-neutral errors for both JSON and NDJSON responses."""


def error_payload(error=None, *, code="internalError") -> dict:
    if error is not None:
        code = getattr(error, "code", "notFound" if isinstance(error, FileNotFoundError) else "invalidRequest")
    return {"error": code, "code": code, "params": getattr(error, "params", {})}