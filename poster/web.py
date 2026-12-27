"""Small HTTP client for the plug-ins."""
import json
import mimetypes
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from .instagram import ApiError


def multipart(fields, files):
    """files: {field name: path}. Returns the body and its content type."""
    mark, out = uuid.uuid4().hex, []
    for k, v in fields.items():
        out.append(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, f in files.items():
        kind = mimetypes.guess_type(Path(f).name)[0] or "application/octet-stream"
        out.append(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"; filename="{k}{Path(f).suffix}"\r\n'
                   f"Content-Type: {kind}\r\n\r\n".encode() + Path(f).read_bytes() + b"\r\n")
    return b"".join(out) + f"--{mark}--\r\n".encode(), f"multipart/form-data; boundary={mark}"


def request(url, data=None, *, method=None, headers=None, files=None, as_json=False, final=False, hide=(), timeout=120):
    """Returns the JSON answer. Raises ApiError with every text in `hide` removed.

    data is sent as a form, or as JSON with as_json, or as it is when it is bytes. Set final for the call
    that makes a post public: if its answer gets lost, the error says that the post may be out already.
    """
    headers = dict(headers or {})
    if files or (data is not None and as_json == "multipart"):
        data, headers["Content-Type"] = multipart(data or {}, files or {})
    elif as_json:
        data, headers["Content-Type"] = json.dumps(data).encode(), "application/json"
    elif isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()

    def error(text, unsure):
        for secret in filter(None, hide):
            text = text.replace(secret, "***").replace(urllib.parse.quote(secret, safe=""), "***")
        e = ApiError(text)
        e.maybe_sent = final and unsure
        return e

    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        raise error(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:400]}", e.code >= 500) from None
    except (OSError, ValueError) as e:
        raise error(f"network problem: {e}", True) from None
    try:
        return json.loads(body)
    except ValueError:
        return {"text": body.decode("utf-8", "replace")[:400]}
