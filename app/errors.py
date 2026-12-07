"""HTTP error responses shared by routes and services."""
from flask import g, has_request_context, jsonify


def _json_error(message, status=400, code=None, headers=None):
    payload = {"error": message}
    if code:
        payload["code"] = code
    if has_request_context():
        rid = getattr(g, "request_id", None)
        if rid:
            payload["request_id"] = rid
    resp = jsonify(payload)
    resp.status_code = status
    for k, v in (headers or {}).items():
        resp.headers[k] = v
    return resp
