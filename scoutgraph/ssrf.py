"""SSRF-guarded HTTPS document fetcher for optional custom source ingestion."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urlparse

import httpx

from scoutgraph.config import MAX_SOURCE_CHARS, MAX_URL_BYTES

METADATA_HOSTS = {"169.254.169.254", "metadata.google.internal", "metadata.goog"}
SCRIPT_STYLE_RE = re.compile(r"<(?:script|style|noscript)[^>]*>.*?</(?:script|style|noscript)>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_safe_https_url(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    if parsed.scheme.lower() != "https":
        raise ValueError("Only HTTPS URLs are permitted for document import.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in METADATA_HOSTS or host.endswith(".local") or host == "localhost":
        raise ValueError("URL host is blocked by SSRF policy.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve host: {host}") from exc
    if not infos:
        raise ValueError("Host resolved to zero addresses.")
    for info in infos:
        ip_str = info[4][0]
        if _is_forbidden_ip(ip_str):
            raise ValueError("Target IP address is blocked by SSRF policy.")
    return parsed.geturl()


def strip_html_to_text(raw: str) -> str:
    cleaned = SCRIPT_STYLE_RE.sub(" ", raw)
    cleaned = re.sub(r"</?(?:p|div|br|li|h[1-6]|tr)[^>]*>", "\n\n", cleaned, flags=re.I)
    cleaned = TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    paragraphs = [line for line in lines if line]
    return "\n\n".join(paragraphs)[:MAX_SOURCE_CHARS]


def fetch_safe_url_text(raw_url: str) -> tuple[str, str]:
    """Fetch HTTPS text content without redirects, capped at 512 KB, with post-connect peer IP check.

    Note: In public deployments without an egress proxy, keep SCOUTGRAPH_ENABLE_URL_INGEST=false.
    """
    safe_url = validate_safe_https_url(raw_url)
    chunks: list[bytes] = []
    total = 0
    with httpx.Client(timeout=8.0, follow_redirects=False) as client:
        with client.stream("GET", safe_url, headers={"User-Agent": "scoutgraph-reader/0.1"}) as resp:
            if 300 <= resp.status_code < 400:
                raise ValueError("Redirects are disabled for SSRF safety.")
            # Post-connect DNS rebinding guard: verify the actual socket peer IP before reading body
            network_stream = resp.extensions.get("network_stream")
            if network_stream is not None:
                server_addr = network_stream.get_extra_info("server_addr")
                if server_addr and isinstance(server_addr, tuple) and server_addr[0]:
                    if _is_forbidden_ip(str(server_addr[0])):
                        raise ValueError("Connected peer IP is blocked by SSRF policy.")
            content_length = resp.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > MAX_URL_BYTES:
                        raise ValueError("Remote document exceeds the 512 KB limit.")
                except ValueError as exc:
                    if "512 KB" in str(exc):
                        raise
            resp.raise_for_status()
            ctype = (resp.headers.get("content-type") or "").lower()
            if ctype and not any(t in ctype for t in ("text/", "application/json", "application/xml")):
                raise ValueError("Only text, HTML, or Markdown responses are supported.")
            for part in resp.iter_bytes():
                total += len(part)
                if total > MAX_URL_BYTES:
                    raise ValueError("Remote document exceeds the 512 KB limit.")
                chunks.append(part)
    decoded = b"".join(chunks).decode("utf-8", errors="replace")
    parsed_title = urlparse(safe_url).netloc
    title_match = re.search(r"<title[^>]*>(.*?)</title>", decoded, flags=re.I | re.S)
    if title_match:
        parsed_title = " ".join(html.unescape(TAG_RE.sub(" ", title_match.group(1))).split())[:140]
    body = strip_html_to_text(decoded) if "<" in decoded and ">" in decoded else decoded[:MAX_SOURCE_CHARS]
    if len(body) < 40:
        raise ValueError("Fetched document did not contain enough readable text.")
    return parsed_title or "Imported Source", body
