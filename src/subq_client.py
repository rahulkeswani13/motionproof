#!/usr/bin/env python3
"""Minimal zero-dependency client for the SubQ API (Files, Responses, Chat Completions)."""
from __future__ import annotations

import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

API_BASE = os.environ.get("SUBQ_API_BASE", "https://api.subq.ai/v1").rstrip("/")


def load_api_key(key_file: str | Path | None = None) -> str:
    env = os.environ.get("SUBQ_API_KEY", "").strip()
    if env:
        return env
    if key_file:
        val = Path(key_file).read_text(encoding="utf-8").strip()
        if val:
            return val
    raise RuntimeError("Missing SubQ API key: set SUBQ_API_KEY or pass --key-file")


def _json_req(method: str, url: str, key: str, body: dict[str, Any] | None = None, timeout: int = 600) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {
        "Authorization": f"Bearer {key}",
        "User-Agent": "motionproof/1.0",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} {method} {url}: {detail[:1500]}") from e


def upload_file(path: Path, key: str, purpose: str = "assistants") -> dict[str, Any]:
    boundary = "----motionproof-" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(path.name)[0] or "application/pdf"
    file_bytes = path.read_bytes()
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\n{purpose}\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n"
        ).encode("utf-8") + file_bytes + b"\r\n",
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{API_BASE}/files",
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "motionproof/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Upload failed HTTP {e.code} for {path.name}: {detail[:1000]}") from e


def wait_file_processed(file_id: str, key: str, timeout_s: int = 300) -> dict[str, Any]:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        info = _json_req("GET", f"{API_BASE}/files/{file_id}", key, timeout=30)
        st = info.get("status")
        if st in ("processed", "ready", "completed"):
            return info
        if st in ("error", "failed"):
            raise RuntimeError(f"File {file_id} failed processing: {info}")
        time.sleep(2.5)
    raise TimeoutError(f"File {file_id} not processed after {timeout_s}s")


def upload_and_cache_specs(specs_dir: Path, cache_path: Path, key: str) -> dict[str, dict[str, Any]]:
    manifest = json.loads((specs_dir / "manifest.json").read_text(encoding="utf-8"))
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    for doc in manifest["documents"]:
        fn = doc["filename"]
        if fn in cache and cache[fn].get("sha256") == doc["sha256"] and cache[fn].get("file_id"):
            print(f"[cached] {fn} -> {cache[fn]['file_id']}")
            continue
        p = specs_dir / fn
        print(f"[upload] {fn} ({doc['bytes']/1e6:.2f} MB, {doc['pages']} pp)...")
        up = upload_file(p, key)
        fid = up["id"]
        st = up.get("status")
        if st not in ("processed", "ready", "completed"):
            up = wait_file_processed(fid, key)
        cache[fn] = {
            "file_id": fid,
            "sha256": doc["sha256"],
            "pages": doc["pages"],
            "bytes": doc["bytes"],
            "status": up.get("status"),
            "title": doc["title"],
        }
        cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        print(f"   -> {fid} ({up.get('status')})")
    return cache


def create_response_stream(
    key: str,
    model: str,
    input_parts: list[dict[str, Any]],
    reasoning_effort: str = "high",
    max_output_tokens: int = 65536,
    timeout: int = 900,
) -> dict[str, Any]:
    """Stream /v1/responses via SSE to prevent proxy idle disconnects on 1M+ token calls."""
    body: dict[str, Any] = {
        "model": model,
        "input": [{"role": "user", "content": input_parts}],
        "reasoning": {"effort": reasoning_effort},
        "max_output_tokens": max_output_tokens,
        "stream": True,
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/responses",
        data=data,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "User-Agent": "motionproof/1.0",
        },
        method="POST",
    )
    text_chunks: list[str] = []
    final_resp: dict[str, Any] | None = None
    event_count = 0
    reasoning_chars = 0
    t0 = time.time()
    last_log = t0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            if "text/event-stream" not in ctype.lower():
                return json.loads(resp.read().decode("utf-8"))
            cur_event = ""
            data_lines: list[str] = []
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                if not line:
                    if data_lines:
                        payload = "\n".join(data_lines)
                        data_lines = []
                        if payload == "[DONE]":
                            break
                        try:
                            ev = json.loads(payload)
                        except json.JSONDecodeError:
                            cur_event = ""
                            continue
                        etype = ev.get("type") or cur_event
                        event_count += 1
                        if etype == "response.output_text.delta":
                            text_chunks.append(ev.get("delta", ""))
                        elif "reasoning" in etype and "delta" in ev:
                            reasoning_chars += len(str(ev.get("delta", "")))
                        elif etype in ("response.completed", "response.incomplete", "response.failed"):
                            final_resp = ev.get("response") or ev
                            if etype == "response.failed":
                                raise RuntimeError(f"Response failed: {json.dumps(final_resp)[:1200]}")
                        elif etype == "error":
                            raise RuntimeError(f"Stream error: {json.dumps(ev)[:1200]}")
                        now = time.time()
                        if now - last_log >= 20:
                            last_log = now
                            print(f"  [stream] +{now-t0:.0f}s | events={event_count} | text_chars={sum(len(c) for c in text_chunks)} | reasoning_chars={reasoning_chars}", flush=True)
                    cur_event = ""
                elif line.startswith("event:"):
                    cur_event = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} POST {API_BASE}/responses (stream): {detail[:1500]}") from e

    if final_resp is None:
        raise RuntimeError(f"Stream ended without response.completed (events={event_count}, text_chars={sum(len(c) for c in text_chunks)})")
    if text_chunks and not extract_response_text(final_resp):
        final_resp["output_text"] = "".join(text_chunks)
    return final_resp


def create_response(
    key: str,
    model: str,
    input_parts: list[dict[str, Any]],
    reasoning_effort: str = "high",
    max_output_tokens: int = 32768,
    timeout: int = 600,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "input": [{"role": "user", "content": input_parts}],
        "reasoning": {"effort": reasoning_effort},
        "max_output_tokens": max_output_tokens,
    }
    return _json_req("POST", f"{API_BASE}/responses", key, body=body, timeout=timeout)


def extract_response_text(resp: dict[str, Any]) -> str:
    if isinstance(resp.get("output_text"), str) and resp["output_text"]:
        return resp["output_text"]
    chunks: list[str] = []
    for item in resp.get("output", []):
        if item.get("type") == "message":
            for c in item.get("content", []):
                if c.get("type") in ("output_text", "text") and c.get("text"):
                    chunks.append(c["text"])
    return "\n".join(chunks)


def chat_completion(
    key: str,
    model: str,
    content_parts: list[dict[str, Any]] | str,
    reasoning_effort: str = "high",
    max_tokens: int = 32768,
    timeout: int = 600,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": content_parts}],
        "reasoning_effort": reasoning_effort,
        "max_tokens": max_tokens,
    }
    return _json_req("POST", f"{API_BASE}/chat/completions", key, body=body, timeout=timeout)
