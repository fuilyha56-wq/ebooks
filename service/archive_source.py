"""Archive.org 电子书源。"""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import aiofiles
import aiohttp
from src.kernel.logger import get_logger

from .models import BookSearchResult, DownloadResult
from .utils import (
    SharedSession,
    is_url_accessible,
    is_valid_archive_book_url,
    parse_html_to_text,
    truncate_filename,
)

logger = get_logger("ebooks.archive")


class ArchiveSource(SharedSession):
    """Archive.org 数据源。"""

    def __init__(self, config, proxy: str | None, max_results: int, temp_path: str, timeout: int = 30) -> None:
        super().__init__(proxy, timeout)
        self.config = config
        self.max_results = max_results
        self.temp_path = Path(temp_path)

    def _enabled(self) -> bool:
        return bool(self.config.platform.enable_archive)

    async def _search_archive_books(self, query: str, limit: int) -> list[BookSearchResult]:
        base_search_url = "https://archive.org/advancedsearch.php"
        base_metadata_url = "https://archive.org/metadata/"
        formats = ("pdf", "epub")
        params = {
            "q": f'title:"{query}" mediatype:texts',
            "fl[]": "identifier,title",
            "sort[]": "downloads desc",
            "rows": limit + 10,
            "page": 1,
            "output": "json",
        }
        session = await self.get_session()
        response = await session.get(base_search_url, params=params, proxy=self.proxy)
        if response.status != 200:
            logger.error(f"Archive.org 搜索失败，状态码: {response.status}")
            return []
        result_data = await response.json()
        docs = result_data.get("response", {}).get("docs", [])
        if not docs:
            return []
        tasks = [self._fetch_metadata(session, base_metadata_url + doc["identifier"], formats) for doc in docs]
        metadata_results = await asyncio.gather(*tasks)
        books: list[BookSearchResult] = []
        for doc, metadata in zip(docs, metadata_results):
            if not metadata:
                continue
            books.append(
                BookSearchResult(
                    platform="archive.org",
                    title=doc.get("title", "未知"),
                    authors=metadata.get("authors", "未知"),
                    language=metadata.get("language", "未知"),
                    year=metadata.get("year", "未知"),
                    publisher=metadata.get("publisher", "未知"),
                    download_url=metadata.get("download_url", ""),
                    description=metadata.get("description", "无简介"),
                    cover_url=metadata.get("cover", ""),
                )
            )
            if len(books) >= limit:
                break
        return books

    async def _fetch_metadata(self, session: aiohttp.ClientSession, url: str, formats: tuple[str, ...]) -> dict[str, str]:
        try:
            response = await session.get(url, proxy=self.proxy)
            if response.status != 200:
                return {}
            book_detail = await response.json()
            identifier = book_detail.get("metadata", {}).get("identifier")
            if not identifier:
                return {}
            files = book_detail.get("files", [])
            metadata = book_detail.get("metadata", {})
            description = metadata.get("description", "无简介")
            authors = metadata.get("creator", "未知")
            language = metadata.get("language", "未知")
            year = metadata.get("publicdate", "未知")[:4] if metadata.get("publicdate") else "未知"
            publisher = metadata.get("publisher", "未知")
            if isinstance(description, str):
                description = parse_html_to_text(description)
                description = description[:150] + "..." if len(description) > 150 else description
            else:
                description = "无简介"
            for file in files:
                if any(file.get("name", "").lower().endswith(fmt) for fmt in formats):
                    return {
                        "cover": f"https://archive.org/services/img/{identifier}",
                        "authors": str(authors),
                        "year": str(year),
                        "publisher": str(publisher),
                        "language": str(language),
                        "description": str(description),
                        "download_url": f"https://archive.org/download/{identifier}/{file['name']}",
                    }
        except Exception as e:
            logger.error(f"Archive.org 元数据获取失败: {e}")
        return {}

    async def search(self, query: str, limit: int) -> list[BookSearchResult]:
        """搜索 Archive.org。"""
        if not self._enabled() or not query:
            return []
        if not await is_url_accessible("https://archive.org", proxy=self.proxy):
            logger.warning("无法连接 archive.org")
            return []
        try:
            return await self._search_archive_books(query, limit)
        except Exception as e:
            logger.error(f"Archive.org 搜索失败: {e}")
            return []

    async def download(self, book_url: str | None = None) -> DownloadResult:
        """下载 Archive.org 电子书到本地临时目录。"""
        if not self._enabled():
            return DownloadResult("archive.org", False, "archive.org 功能未启用。")
        if not is_valid_archive_book_url(book_url):
            return DownloadResult("archive.org", False, "请提供有效的 archive.org 下载链接。")
        if not await is_url_accessible("https://archive.org", proxy=self.proxy):
            return DownloadResult("archive.org", False, "无法连接到 archive.org。")
        try:
            self.temp_path.mkdir(parents=True, exist_ok=True)
            session = await self.get_session()
            async with session.get(book_url, allow_redirects=True, proxy=self.proxy, timeout=300) as response:
                if response.status != 200:
                    return DownloadResult("archive.org", False, f"无法下载电子书，状态码: {response.status}")
                ebook_url = str(response.url)
                book_name = self._filename_from_headers(response.headers.get("Content-Disposition", ""))
                if not book_name:
                    parsed_url = urlparse(ebook_url)
                    book_name = os.path.basename(parsed_url.path) or "unknown_book"
                book_name = truncate_filename(book_name)
                temp_file_path = self.temp_path / book_name
                async with aiofiles.open(temp_file_path, "wb") as temp_file:
                    await temp_file.write(await response.read())
                return DownloadResult("archive.org", True, "已下载 archive.org 电子书。", book_name, temp_file_path.resolve())
        except Exception as e:
            logger.error(f"Archive.org 下载失败: {e}")
            return DownloadResult("archive.org", False, "archive.org 下载电子书时发生错误。")

    @staticmethod
    def _filename_from_headers(content_disposition: str) -> str:
        """从响应头提取文件名。"""
        if not content_disposition:
            return ""
        book_name_match = re.search(r"filename\*=(?:UTF-8'')?([^;]+)", content_disposition)
        if book_name_match:
            return unquote(book_name_match.group(1))
        book_name_match = re.search(r"filename=[\"']?([^;\"']+)[\"']?", content_disposition)
        if book_name_match:
            return book_name_match.group(1)
        return ""

    async def close(self) -> None:
        """关闭网络会话。"""
        await self.close_session()
