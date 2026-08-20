#!/usr/bin/env python3
"""Secure cninfo announcement download and PDF text extraction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import ipaddress
import json
import re
import socket
import time
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

CNINFO_QUERY_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
CNINFO_QUERY_HOSTS = {"www.cninfo.com.cn"}
CNINFO_PDF_HOSTS = {"static.cninfo.com.cn"}
DEFAULT_MAX_PDF_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_PAGES = 500
DEFAULT_MAX_CHARS = 700_000


@dataclass(frozen=True)
class DownloadedPdf:
    content: bytes
    content_type: str
    final_url: str


def _public_ip_addresses(hostname: str) -> list[str]:
    addresses = sorted({item[4][0] for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)})
    if not addresses:
        raise ValueError("域名未解析到地址")
    for address in addresses:
        parsed = ipaddress.ip_address(address)
        if not parsed.is_global:
            raise ValueError("远程地址不是公网地址")
    return addresses


def validate_remote_url(url: str, *, allowed_hosts: set[str]) -> str:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https":
        raise ValueError("仅允许 HTTPS 文档地址")
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("文档地址格式不安全")
    if parsed.port not in (None, 443):
        raise ValueError("文档地址端口不允许")
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if hostname not in allowed_hosts:
        raise ValueError("文档地址域名不在允许列表")
    _public_ip_addresses(hostname)
    return parsed.geturl()


def normalize_cninfo_pdf_url(adjunct_url: str) -> str:
    value = str(adjunct_url or "").strip()
    if not value:
        raise ValueError("公告缺少 PDF 地址")
    if value.startswith(("http://", "https://")):
        parsed = urlparse(value)
        value = parsed._replace(scheme="https", netloc="static.cninfo.com.cn").geturl() if parsed.hostname == "static.cninfo.com.cn" else value
    else:
        value = urljoin("https://static.cninfo.com.cn/", value.lstrip("/"))
    return validate_remote_url(value, allowed_hosts=CNINFO_PDF_HOSTS)


class _SafePdfRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Request | None:
        safe_url = validate_remote_url(urljoin(req.full_url, newurl), allowed_hosts=CNINFO_PDF_HOSTS)
        return super().redirect_request(req, fp, code, msg, headers, safe_url)


def download_pdf(url: str, *, max_bytes: int = DEFAULT_MAX_PDF_BYTES, timeout: float = 45.0) -> DownloadedPdf:
    safe_url = validate_remote_url(url, allowed_hosts=CNINFO_PDF_HOSTS)
    request = Request(
        safe_url,
        headers={"User-Agent": "Mozilla/5.0 (Investment OS; cninfo research)", "Accept": "application/pdf,application/octet-stream;q=0.8"},
    )
    opener = build_opener(_SafePdfRedirectHandler())
    with opener.open(request, timeout=timeout) as response:
        final_url = validate_remote_url(response.geturl(), allowed_hosts=CNINFO_PDF_HOSTS)
        content_type = str(response.headers.get_content_type() or "").lower()
        if content_type not in {"application/pdf", "application/octet-stream"}:
            raise ValueError(f"PDF MIME 类型不正确：{content_type or 'unknown'}")
        declared = response.headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            raise ValueError("PDF 文件超过大小限制")
        chunks: list[bytes] = []
        size = 0
        while True:
            chunk = response.read(min(64 * 1024, max_bytes - size + 1))
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                raise ValueError("PDF 文件超过大小限制")
            chunks.append(chunk)
    content = b"".join(chunks)
    if b"%PDF-" not in content[:1024]:
        raise ValueError("文件缺少 PDF 标识")
    return DownloadedPdf(content=content, content_type=content_type, final_url=final_url)


def extract_pdf_text(content: bytes, *, max_pages: int = DEFAULT_MAX_PAGES, max_chars: int = DEFAULT_MAX_CHARS) -> dict[str, Any]:
    digest = sha256(content).hexdigest()
    try:
        from pypdf import PdfReader
    except ImportError:
        return {"status": "extract_error", "sha256": digest, "page_count": None, "text": "", "error": "服务器未安装 pypdf"}
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            try:
                if reader.decrypt("") == 0:
                    return {"status": "encrypted_pdf", "sha256": digest, "page_count": len(reader.pages), "text": "", "error": "PDF 已加密"}
            except Exception:
                return {"status": "encrypted_pdf", "sha256": digest, "page_count": None, "text": "", "error": "PDF 已加密"}
        page_count = len(reader.pages)
        texts: list[str] = []
        remaining = max_chars
        for page in reader.pages[:max_pages]:
            text = (page.extract_text() or "").replace("\x00", "").strip()
            if text and remaining > 0:
                text = text[:remaining]
                texts.append(text)
                remaining -= len(text)
            if remaining <= 0:
                break
        combined = "\n\n".join(texts).strip()
        if not combined:
            status = "scanned_or_image_only" if page_count else "no_extractable_text"
        else:
            status = "text_extracted"
        return {
            "status": status,
            "sha256": digest,
            "page_count": page_count,
            "pages_processed": min(page_count, max_pages),
            "truncated": page_count > max_pages or remaining <= 0,
            "text": combined,
            "text_chars": len(combined),
            "error": None,
        }
    except Exception as exc:
        return {"status": "extract_error", "sha256": digest, "page_count": None, "text": "", "error": str(exc)}


def _cninfo_column(symbol: str) -> str:
    if symbol.startswith(("000", "001", "002", "003", "300", "301")):
        return "szse"
    if symbol.startswith(("5", "6", "9")):
        return "sse"
    return "bse"


def fetch_cninfo_announcements(symbol: str, *, page_size: int = 30, timeout: float = 15.0) -> dict[str, Any]:
    if not re.fullmatch(r"\d{6}", symbol):
        raise ValueError("A 股代码格式不正确")
    validate_remote_url(CNINFO_QUERY_URL, allowed_hosts=CNINFO_QUERY_HOSTS)
    form = urlencode({
        "pageNum": 1,
        "pageSize": max(1, min(page_size, 30)),
        "column": _cninfo_column(symbol),
        "tabName": "fulltext",
        "plate": "",
        "stock": "",
        "searchkey": symbol,
        "secid": "",
        "category": "",
        "trade": "",
        "seDate": "",
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
    }).encode("utf-8")
    request = Request(
        CNINFO_QUERY_URL,
        data=form,
        headers={
            "User-Agent": "Mozilla/5.0 (Investment OS; cninfo research)",
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Origin": "https://www.cninfo.com.cn",
            "Referer": "https://www.cninfo.com.cn/new/commonUrl/pageOfSearch?url=disclosure/list/search",
        },
        method="POST",
    )
    payload = json.loads(urlopen(request, timeout=timeout).read().decode("utf-8"))
    rows = payload.get("announcements") or []
    items: list[dict[str, Any]] = []
    matching_rows = [row for row in rows if str(row.get("secCode") or "") == symbol]
    for row in matching_rows[:page_size]:
        timestamp = row.get("announcementTime")
        try:
            date = datetime.fromtimestamp(float(timestamp) / 1000).astimezone().strftime("%Y-%m-%d") if timestamp else ""
        except (TypeError, ValueError, OSError):
            date = ""
        title = re.sub(r"<[^>]+>", "", str(row.get("announcementTitle") or "")).strip()
        try:
            pdf_url = normalize_cninfo_pdf_url(str(row.get("adjunctUrl") or ""))
        except ValueError:
            pdf_url = ""
        items.append({"date": date, "title": title, "announcement_id": row.get("announcementId"), "pdf_url": pdf_url})
    return {"provider": "cninfo", "items": items}


def prepare_cninfo_documents(symbol: str, *, max_documents: int = 3, max_total_chars: int = 2_000_000) -> dict[str, Any]:
    listing = fetch_cninfo_announcements(symbol)
    candidates = [item for item in listing["items"] if item.get("pdf_url")]
    preferred = [item for item in candidates if re.search(r"年度报告|半年度报告|季度报告|审计报告", str(item.get("title") or ""))]
    selected = (preferred or candidates)[:max_documents]
    prepared: list[dict[str, Any]] = []
    remaining_chars = max_total_chars
    for item in selected:
        document: dict[str, Any]
        try:
            downloaded = download_pdf(item["pdf_url"])
            document = extract_pdf_text(downloaded.content, max_chars=max(0, min(DEFAULT_MAX_CHARS, remaining_chars)))
            document.update({"url": downloaded.final_url, "content_type": downloaded.content_type, "bytes": len(downloaded.content)})
            remaining_chars -= int(document.get("text_chars") or 0)
        except Exception as exc:
            message = str(exc)
            status = "too_large" if "大小限制" in message else "invalid_mime" if "MIME" in message else "invalid_pdf_magic" if "PDF 标识" in message else "extract_error"
            document = {"status": status, "url": item["pdf_url"], "text": "", "error": message}
        prepared.append({**item, "document": document})
    statuses = [item["document"]["status"] for item in prepared]
    status = "ready" if statuses and all(value == "text_extracted" for value in statuses) else "partial" if any(value == "text_extracted" for value in statuses) else "missing"
    return {"provider": "cninfo", "fetched_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"), "status": status, "items": prepared, "available_count": len(candidates)}
