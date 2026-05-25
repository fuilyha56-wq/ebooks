"""Liber3 电子书源。"""

from __future__ import annotations

from typing import Any

import aiohttp
from src.kernel.logger import get_logger

from .models import BookSearchResult, DownloadResult
from .utils import SharedSession, is_valid_liber3_book_id

logger = get_logger("ebooks.liber3")


class Liber3Source(SharedSession):
    """Liber3 数据源。"""

    def __init__(self, config, proxy: str | None, max_results: int, timeout: int = 30) -> None:
        super().__init__(proxy, timeout)
        self.config = config
        self.max_results = max_results

    def _enabled(self) -> bool:
        return bool(self.config.platform.enable_liber3)

    async def _get_liber3_book_details(self, book_ids: list[str]) -> dict[str, Any] | None:
        detail_url = "https://lgate.glitternode.ru/v1/book"
        headers = {"Content-Type": "application/json"}
        payload = {"book_ids": book_ids}
        try:
            session = await self.get_session()
            async with session.post(detail_url, headers=headers, json=payload, proxy=self.proxy) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("data", {}).get("book", {})
                logger.error(f"Liber3 详情请求失败，状态码: {response.status}")
        except aiohttp.ClientError as e:
            logger.error(f"Liber3 HTTP 错误: {e}")
        except Exception as e:
            logger.error(f"Liber3 意外错误: {e}")
        return None

    async def _search_liber3_books_with_details(self, word: str, limit: int) -> dict[str, Any] | None:
        search_url = "https://lgate.glitternode.ru/v1/searchV2"
        headers = {"Content-Type": "application/json"}
        payload = {"address": "", "word": word}
        try:
            session = await self.get_session()
            async with session.post(search_url, headers=headers, json=payload, proxy=self.proxy) as response:
                if response.status != 200:
                    logger.error(f"Liber3 搜索失败，状态码: {response.status}")
                    return None
                data = await response.json()
                book_data = data.get("data", {}).get("book", [])
                if not book_data:
                    return None
                book_ids = [item.get("id") for item in book_data[:limit] if item.get("id")]
                if not book_ids:
                    return None
                detailed_books = await self._get_liber3_book_details(book_ids)
                if not detailed_books:
                    return None
                return {"search_results": book_data[:limit], "detailed_books": detailed_books}
        except aiohttp.ClientError as e:
            logger.error(f"Liber3 HTTP 错误: {e}")
        except Exception as e:
            logger.error(f"Liber3 意外错误: {e}")
        return None

    async def search(self, query: str, limit: int) -> list[BookSearchResult]:
        """搜索 Liber3。"""
        if not self._enabled() or not query:
            return []
        try:
            results = await self._search_liber3_books_with_details(query, limit)
            if not results:
                return []
            search_results = results.get("search_results", [])
            detailed_books = results.get("detailed_books", {})
            books: list[BookSearchResult] = []
            for book in search_results:
                book_id = book.get("id")
                detail = detailed_books.get(book_id, {}).get("book", {})
                books.append(
                    BookSearchResult(
                        platform="Liber3",
                        title=book.get("title", "未知"),
                        authors=book.get("author", "未知"),
                        year=str(detail.get("year", "未知")),
                        publisher=detail.get("publisher", "未知"),
                        language=detail.get("language", "未知"),
                        file_size=str(detail.get("filesize", "未知")),
                        file_type=detail.get("extension", "未知"),
                        book_id=f"L{book_id}",
                    )
                )
            return books
        except Exception as e:
            logger.error(f"Liber3 搜索失败: {e}")
            return []

    async def download(self, book_id: str | None = None) -> DownloadResult:
        """获取 Liber3 下载链接。"""
        if not self._enabled():
            return DownloadResult("Liber3", False, "Liber3 功能未启用。")
        if not is_valid_liber3_book_id(book_id):
            return DownloadResult("Liber3", False, "请提供有效的 Liber3 电子书 ID。")
        raw_id = str(book_id).lstrip("L")
        book_details = await self._get_liber3_book_details([raw_id])
        if not book_details or raw_id not in book_details:
            return DownloadResult("Liber3", False, "无法获取 Liber3 电子书元信息。")
        book_info = book_details[raw_id].get("book", {})
        book_name = str(book_info.get("title", "unknown_book")).replace(" ", "_")
        extension = book_info.get("extension", "unknown_extension")
        ipfs_cid = book_info.get("ipfs_cid", "")
        if not ipfs_cid or not extension:
            return DownloadResult("Liber3", False, "电子书信息不足，无法下载。")
        ebook_url = f"https://gateway-ipfs.st/ipfs/{ipfs_cid}?filename={book_name}.{extension}"
        return DownloadResult("Liber3", True, "已获取 Liber3 下载链接。", f"{book_name}.{extension}", remote_url=ebook_url)

    async def close(self) -> None:
        """关闭网络会话。"""
        await self.close_session()
