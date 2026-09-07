"""Tiny stdlib HTTP helper so vendor adapters need no extra dependencies."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

from .base import ProviderError


def request(method: str, url: str, *, headers: Optional[Dict[str, str]] = None,
            body: Optional[Dict[str, Any]] = None, raw: Optional[bytes] = None,
            timeout: float = 600, retries: int = 3) -> bytes:
    data = raw
    hdrs = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    last: Optional[Exception] = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            if e.code in (408, 409, 429) or e.code >= 500:
                last = ProviderError(f"{method} {url} -> {e.code}: {detail}")
                time.sleep(2 ** attempt)
                continue
            raise ProviderError(f"{method} {url} -> {e.code}: {detail}") from e
        except urllib.error.URLError as e:
            last = ProviderError(f"{method} {url} failed: {e.reason}")
            time.sleep(2 ** attempt)
    assert last is not None
    raise last


def request_json(method: str, url: str, **kw) -> Dict[str, Any]:
    return json.loads(request(method, url, **kw).decode())


def download(url: str, out_path: Path, *, headers: Optional[Dict[str, str]] = None) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(request("GET", url, headers=headers))
    return out_path
