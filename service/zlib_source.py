"""Z-Library 电子书源。"""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any

from src.kernel.logger import get_logger

from .models import BookSearchResult, DownloadResult
from .utils import is_valid_zlib_book_hash, is_valid_zlib_book_id, truncate_filename

logger = get_logger("ebooks.zlib")


def _sanitize_filename(name: str) -> str:
    """清理 Z-Library 返回的文件名：移除域名后缀和危险字符。"""
    # 移除 Z-Library 附加的域名后缀，如 " (z-library.sk, 1lib.sk, z-lib.sk)"
    name = re.sub(r"\s*\([^)]*library[^)]*\)", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s*\([^)]*1lib[^)]*\)", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s*\([^)]*z-lib[^)]*\)", "", name, flags=re.IGNORECASE)
    # 替换文件系统不安全的字符
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    # 移除首尾空格和点
    name = name.strip().strip(".")
    return name if name else "zlib_book"


def _sync_search(zlibrary: Any, query: str, limit: int) -> list[dict]:
    """同步搜索，在线程池中执行。"""
    results = zlibrary.search(message=query, limit=min(limit, 60))
    return results.get("books", []) if isinstance(results, dict) else []


def _sync_download(zlibrary: Any, book_id: str, book_hash: str, temp_path: Path) -> DownloadResult:
    """同步下载，在线程池中执行。"""
    temp_path.mkdir(parents=True, exist_ok=True)
    downloaded_book = zlibrary.downloadBook({"id": book_id, "hash": book_hash})
    if not downloaded_book:
        return DownloadResult("Z-Library", False, "Z-Library 下载失败。")
    raw_name, book_content = downloaded_book
    book_name = _sanitize_filename(str(raw_name))
    book_name = truncate_filename(book_name)
    temp_file_path = temp_path / book_name
    temp_file_path.write_bytes(book_content)
    # 返回绝对路径
    abs_path = temp_file_path.resolve()
    return DownloadResult("Z-Library", True, "已下载 Z-Library 电子书。", book_name, abs_path)


class ZlibSource:
    """Z-Library 数据源。"""

    def __init__(self, config, proxy: str | None, max_results: int, temp_path: str) -> None:
        self.config = config
        self.proxy = proxy
        self.max_results = max_results
        self.temp_path = Path(temp_path)
        self.zlibrary: Any | None = None
        self._init_client()

    def _enabled(self) -> bool:
        return bool(self.config.platform.enable_zlib)

    def _init_client(self) -> None:
        """初始化 Z-Library 客户端（仅保存凭据，延迟登录）。"""
        if not self._enabled():
            return
        self._email = str(self.config.platform.zlib_email).strip()
        self._password = str(self.config.platform.zlib_password).strip()
        if not self._email or not self._password:
            logger.warning("未配置 Z-Library 账号，Z-Library 将不可用")
            self.zlibrary = None
        # 不在此处登录，避免同步阻塞事件循环
        # 首次 search/download 时在线程池中懒加载

    async def _ensure_client(self) -> bool:
        """确保客户端已登录，在线程池中执行。"""
        if self.zlibrary is not None:
            return True
        if not self._email or not self._password:
            return False
        try:
            from .zlibrary import Zlibrary
            self.zlibrary = await asyncio.to_thread(
                Zlibrary, email=self._email, password=self._password, proxy=self.proxy
            )
            return True
        except Exception as e:
            logger.error(f"初始化 Z-Library 失败: {e}")
            self.zlibrary = None
            return False

    async def search(self, query: str, limit: int) -> list[BookSearchResult]:
        """搜索 Z-Library。"""
        if not self._enabled() or not query:
            return []
        if not await self._ensure_client():
            return []
        try:
            books = await asyncio.to_thread(_sync_search, self.zlibrary, query, limit)
            output: list[BookSearchResult] = []
            for book in books:
                output.append(
                    BookSearchResult(
                        platform="Z-Library",
                        title=book.get("title", "未知"),
                        authors=book.get("author", "未知"),
                        year=str(book.get("year", "未知")),
                        publisher=str(book.get("publisher") or "未知"),
                        language=book.get("language", "未知"),
                        description=book.get("description", "无简介") or "无简介",
                        cover_url=book.get("cover", ""),
                        book_id=str(book.get("id", "")),
                        book_hash=str(book.get("hash", "")),
                    )
                )
            return output
        except Exception as e:
            logger.error(f"Z-Library 搜索失败: {e}")
            return []

    async def download(self, book_id: str | None = None, book_hash: str | int | None = None) -> DownloadResult:
        """下载 Z-Library 电子书。"""
        if not self._enabled():
            return DownloadResult("Z-Library", False, "Z-Library 功能未启用。")
        if not await self._ensure_client():
            return DownloadResult("Z-Library", False, "Z-Library 客户端未初始化，请检查账号配置。")
        if not is_valid_zlib_book_id(book_id) or not is_valid_zlib_book_hash(book_hash):
            return DownloadResult("Z-Library", False, "请使用 ID 和 6 位 Hash 下载 Z-Library 电子书。")
        try:
            return await asyncio.to_thread(
                _sync_download, self.zlibrary, str(book_id), str(book_hash), self.temp_path
            )
        except Exception as e:
            logger.error(f"Z-Library 下载失败: {e}")
            return DownloadResult("Z-Library", False, "Z-Library 下载电子书时发生错误。")

    async def close(self) -> None:
        """关闭资源。"""
        self.zlibrary = None
