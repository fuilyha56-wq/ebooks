"""ebooks 通用工具。"""

from __future__ import annotations

import base64
import io
import os
import re
from typing import Union

import aiohttp
from aiohttp import ClientPayloadError
from bs4 import BeautifulSoup
from PIL import Image as PILImage


async def is_url_accessible(url: str, proxy: str | None = None, timeout: int = 10) -> bool:
    """用短超时 HEAD 请求检查 URL 是否可访问。"""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
            async with session.head(url, proxy=proxy, allow_redirects=True) as response:
                return response.status == 200
    except Exception:
        return False


async def download_and_convert_to_base64(cover_url: str, proxy: str | None = None) -> str | None:
    """下载图片并转换为 base64。"""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(cover_url, proxy=proxy) as response:
                if response.status != 200:
                    return None
                content_type = response.headers.get("Content-Type", "").lower()
                if "html" in content_type:
                    html_content = await response.text()
                    soup = BeautifulSoup(html_content, "html.parser")
                    img_tag = soup.find("meta", attrs={"property": "og:image"})
                    if img_tag:
                        return await download_and_convert_to_base64(img_tag.get("content"), proxy=proxy)
                    return None
                content = await response.read()
                return base64.b64encode(content).decode("utf-8")
    except ClientPayloadError:
        if "content" in locals():
            base64_data = base64.b64encode(content).decode("utf-8")
            if is_base64_image(base64_data):
                return base64_data
        return None
    except Exception:
        return None


def is_base64_image(base64_data: str | None) -> bool:
    """检查 base64 数据是否是图片。"""
    if not base64_data:
        return False
    try:
        image_data = base64.b64decode(base64_data)
        image = PILImage.open(io.BytesIO(image_data))
        image.verify()
        return True
    except Exception:
        return False


def truncate_filename(filename: str, max_length: int = 100) -> str:
    """截断过长文件名并保留扩展名。"""
    base, ext = os.path.splitext(filename)
    if len(filename.encode("utf-8")) > max_length:
        truncated = base[: max_length - len(ext.encode("utf-8")) - 7] + " <省略>"
        return f"{truncated}{ext}"
    return filename


def is_valid_calibre_book_url(book_url: str | None) -> bool:
    """检测 Calibre-Web 下载链接。"""
    if not book_url:
        return False
    pattern = re.compile(r"^https?://.+/.+$")
    return bool(pattern.match(book_url)) and "/opds/download/" in book_url


def is_html(content: object) -> bool:
    """判断内容是否为 HTML。"""
    if not isinstance(content, str):
        return False
    return bool(re.search(r"<[^>]+>", content))


def parse_html_to_text(html_content: str) -> str:
    """将 HTML 转为纯文本。"""
    soup = BeautifulSoup(html_content, "html.parser")
    return soup.get_text().strip()


def is_valid_zlib_book_id(book_id: str | None) -> bool:
    """检测 Z-Library ID。"""
    return bool(book_id) and str(book_id).isdigit()


def is_valid_zlib_book_hash(book_hash: Union[str, int, None]) -> bool:
    """检测 Z-Library Hash。"""
    if not book_hash:
        return False
    value = str(book_hash)
    pattern = re.compile(r"^[a-f0-9]{6}$", re.IGNORECASE)
    return bool(pattern.match(value))


def is_valid_liber3_book_id(book_id: str | None) -> bool:
    """检测 Liber3 ID。"""
    if not book_id:
        return False
    pattern = re.compile(r"^L[a-fA-F0-9]{32}$")
    return bool(pattern.match(book_id))


def is_valid_annas_book_id(book_id: str | None) -> bool:
    """检测 Anna's Archive ID。"""
    if not book_id:
        return False
    pattern = re.compile(r"^A[a-fA-F0-9]{32}$")
    return bool(pattern.match(book_id))


def is_valid_archive_book_url(book_url: str | None) -> bool:
    """检测 archive.org 下载链接。"""
    if not book_url:
        return False
    pattern = re.compile(r"^https://archive\.org/download/[^/]+/[^/]+$")
    return bool(pattern.match(book_url))


class SharedSession:
    """为 source 提供可复用 aiohttp session。"""

    def __init__(self, proxy: str | None = None, timeout: int = 30) -> None:
        self.proxy = proxy
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        self._session: aiohttp.ClientSession | None = None

    async def get_session(self) -> aiohttp.ClientSession:
        """获取 session。"""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self.timeout)
        return self._session

    async def close_session(self) -> None:
        """关闭 session。"""
        if self._session and not self._session.closed:
            await self._session.close()


def normalize_limit(
    limit: str | int | None,
    default: int,
    min_value: int,
    max_value: int,
    clamp_max: bool = False,
) -> tuple[int | None, str | None]:
    """规范化搜索数量。"""
    value = default
    if isinstance(limit, int):
        value = limit
    elif isinstance(limit, str) and limit.strip().isdigit():
        value = int(limit)

    if value < min_value:
        return None, f"请确认搜索返回结果数量在 {min_value}-{max_value} 之间。"
    if value > max_value:
        if clamp_max:
            value = max_value
        else:
            return None, f"请确认搜索返回结果数量在 {min_value}-{max_value} 之间。"
    return value, None
