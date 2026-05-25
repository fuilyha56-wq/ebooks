"""ebooks 统一服务编排。"""

from __future__ import annotations

import asyncio
import os
from typing import Any

from src.core.components.base.service import BaseService
from src.kernel.logger import get_logger

from ..config import EbooksConfig
from .annas_source import AnnasSource
from .archive_source import ArchiveSource
from .calibre_source import CalibreSource
from .liber3_source import Liber3Source
from .models import BookSearchResult, DownloadResult
from .utils import (
    is_valid_annas_book_id,
    is_valid_archive_book_url,
    is_valid_calibre_book_url,
    is_valid_liber3_book_id,
    is_valid_zlib_book_hash,
    is_valid_zlib_book_id,
    normalize_limit,
)
from .zlib_source import ZlibSource

logger = get_logger("ebooks.service")

PLATFORM_CALIBRE = "calibre"
PLATFORM_LIBER3 = "liber3"
PLATFORM_ARCHIVE = "archive"
PLATFORM_ZLIB = "zlib"
PLATFORM_ANNAS = "annas"

ALL_PLATFORMS = [PLATFORM_CALIBRE, PLATFORM_LIBER3, PLATFORM_ARCHIVE, PLATFORM_ZLIB, PLATFORM_ANNAS]


class EbooksService(BaseService):
    """电子书搜索、下载与推荐统一服务。"""

    service_name: str = "ebooks"
    service_description: str = "多平台电子书搜索、下载与推荐服务"
    version: str = "1.0.0"

    def __init__(self, plugin: Any) -> None:
        super().__init__(plugin)

    def _get_config(self) -> EbooksConfig:
        """获取插件配置。"""
        if isinstance(self.plugin.config, EbooksConfig):
            return self.plugin.config
        return EbooksConfig()

    def _get_proxy(self) -> str | None:
        """获取代理配置，并注入环境变量供同步库（如 requests）使用。"""
        proxy = str(self._get_config().network.proxy).strip()
        resolved = proxy if proxy else os.environ.get("https_proxy", "").strip() or None
        # 注入环境变量，让同步 requests 库也能走代理
        if resolved:
            os.environ["http_proxy"] = resolved
            os.environ["https_proxy"] = resolved
        return resolved

    def _get_max_results(self) -> int:
        return int(self._get_config().search.max_results)

    def _get_temp_dir(self) -> str:
        """获取临时文件目录的绝对路径。"""
        p = str(self._get_config().storage.temp_dir)
        return str(os.path.abspath(p))

    def to_send_path(self, local_path: Any) -> str:
        """将本地路径转换为可发送的路径字符串。

        如果配置启用了 wsl_path_convert，把 Windows 路径转换为 WSL 路径，
        以便运行在 WSL 中的 Napcat 等下游组件能访问文件。
        """
        path_str = str(local_path)
        if not self._get_config().storage.wsl_path_convert:
            return path_str
        # 仅在 Windows 路径形式下转换
        # C:\foo\bar  →  /mnt/c/foo/bar
        # C:/foo/bar  →  /mnt/c/foo/bar
        if len(path_str) >= 2 and path_str[1] == ":" and path_str[0].isalpha():
            drive = path_str[0].lower()
            rest = path_str[2:].replace("\\", "/")
            if not rest.startswith("/"):
                rest = "/" + rest
            return f"/mnt/{drive}{rest}"
        return path_str

    def _get_timeout(self) -> int:
        t = int(self._get_config().network.request_timeout)
        return max(5, min(t, 120))

    def _calibre(self) -> CalibreSource:
        return CalibreSource(self._get_config(), self._get_proxy(), self._get_max_results(), self._get_timeout())

    def _liber3(self) -> Liber3Source:
        return Liber3Source(self._get_config(), self._get_proxy(), self._get_max_results(), self._get_timeout())

    def _archive(self) -> ArchiveSource:
        return ArchiveSource(self._get_config(), self._get_proxy(), self._get_max_results(), self._get_temp_dir(), self._get_timeout())

    def _zlib(self) -> ZlibSource:
        return ZlibSource(self._get_config(), self._get_proxy(), self._get_max_results(), self._get_temp_dir())

    def _annas(self) -> AnnasSource:
        return AnnasSource(self._get_config(), self._get_proxy(), self._get_max_results())

    def _source_for(self, platform: str):
        """根据平台名返回对应 source 实例。"""
        mapping = {
            PLATFORM_CALIBRE: self._calibre,
            PLATFORM_LIBER3: self._liber3,
            PLATFORM_ARCHIVE: self._archive,
            PLATFORM_ZLIB: self._zlib,
            PLATFORM_ANNAS: self._annas,
        }
        factory = mapping.get(platform)
        return factory() if factory else None

    def _platform_enabled(self, platform: str) -> bool:
        cfg = self._get_config()
        flags = {
            PLATFORM_CALIBRE: cfg.platform.enable_calibre,
            PLATFORM_LIBER3: cfg.platform.enable_liber3,
            PLATFORM_ARCHIVE: cfg.platform.enable_archive,
            PLATFORM_ZLIB: cfg.platform.enable_zlib,
            PLATFORM_ANNAS: cfg.platform.enable_annas,
        }
        return bool(flags.get(platform, False))

    # ---- 搜索 ----

    async def search_platform(self, platform: str, query: str, limit: int | None = None) -> list[BookSearchResult]:
        """搜索单个平台。"""
        actual_limit, err = normalize_limit(limit, self._get_max_results(), 1, 50, clamp_max=True)
        if err or actual_limit is None:
            actual_limit = self._get_max_results()

        source = self._source_for(platform)
        if source is None:
            return []
        try:
            return await source.search(query, actual_limit)
        except Exception as e:
            logger.error(f"搜索 {platform} 失败: {e}")
            return []
        finally:
            if hasattr(source, "close"):
                await source.close()

    async def search_all(self, query: str, limit: int | None = None) -> list[BookSearchResult]:
        """并发搜索所有已启用平台。"""
        actual_limit, err = normalize_limit(limit, self._get_max_results(), 1, 50, clamp_max=True)
        if err or actual_limit is None:
            actual_limit = self._get_max_results()

        enabled = [p for p in ALL_PLATFORMS if self._platform_enabled(p)]
        if not enabled:
            return []

        tasks = [self.search_platform(p, query, actual_limit) for p in enabled]
        all_results = await asyncio.gather(*tasks, return_exceptions=True)
        results: list[BookSearchResult] = []
        for platform_results in all_results:
            if isinstance(platform_results, list):
                results.extend(platform_results)
        return results

    # ---- 下载 ----

    async def download_auto(self, arg1: str, arg2: str | None = None) -> DownloadResult:
        """根据参数特征自动识别平台并下载。"""
        if arg2 is not None and is_valid_zlib_book_id(arg1) and is_valid_zlib_book_hash(arg2):
            return await self.download_platform(PLATFORM_ZLIB, arg1, arg2)
        if is_valid_calibre_book_url(arg1):
            return await self.download_platform(PLATFORM_CALIBRE, arg1)
        if is_valid_archive_book_url(arg1):
            return await self.download_platform(PLATFORM_ARCHIVE, arg1)
        if is_valid_liber3_book_id(arg1):
            return await self.download_platform(PLATFORM_LIBER3, arg1)
        if is_valid_annas_book_id(arg1):
            return await self.download_platform(PLATFORM_ANNAS, arg1)
        if arg2 is not None:
            return DownloadResult("unknown", False, "无法识别下载参数。两个参数时请使用 Z-Library ID + 6 位 Hash。")
        return DownloadResult("unknown", False, "无法识别下载参数。请提供有效的下载链接或书籍 ID。")

    async def download_platform(self, platform: str, *args: str | None) -> DownloadResult:
        """指定平台下载。"""
        source = self._source_for(platform)
        if source is None:
            return DownloadResult(platform, False, f"不支持的平台: {platform}")

        if not self._platform_enabled(platform):
            return DownloadResult(platform, False, f"{platform} 功能未启用。")

        try:
            if platform == PLATFORM_ZLIB:
                return await source.download(
                    args[0] if len(args) > 0 else None,
                    args[1] if len(args) > 1 else None,
                )
            return await source.download(args[0] if args else None)
        except Exception as e:
            logger.error(f"下载 {platform} 失败: {e}")
            return DownloadResult(platform, False, f"下载时发生错误: {e}")
        finally:
            if hasattr(source, "close"):
                await source.close()

    # ---- 推荐 ----

    async def recommend_calibre(self, n: int = 5) -> list[BookSearchResult]:
        """Calibre-Web 随机推荐。"""
        if not self._platform_enabled(PLATFORM_CALIBRE):
            return []
        n = max(1, min(int(n), 50))
        source = self._calibre()
        try:
            return await source.recommend(n)
        except Exception as e:
            logger.error(f"Calibre-Web 推荐失败: {e}")
            return []
        finally:
            await source.close()

    # ---- 格式化 ----

    @staticmethod
    def format_search_results(results: list[BookSearchResult], header: str = "") -> str:
        """将搜索结果格式化为文本。"""
        if not results:
            return "未搜索到相关书籍。"

        lines: list[str] = []
        if header:
            lines.append(header)

        for idx, book in enumerate(results, 1):
            lines.append(f"\n[{idx}] [{book.platform}] {book.title}")
            lines.append(f"  作者: {book.authors}")
            if book.year and book.year != "未知":
                lines.append(f"  年份: {book.year}")
            if book.publisher and book.publisher != "未知":
                lines.append(f"  出版: {book.publisher}")
            if book.language and book.language != "未知":
                lines.append(f"  语言: {book.language}")
            if book.file_type and book.file_type != "未知":
                lines.append(f"  格式: {book.file_type}")
            if book.file_size and book.file_size != "未知":
                lines.append(f"  大小: {book.file_size}")
            if book.book_id:
                lines.append(f"  ID: {book.book_id}")
            if book.book_hash:
                lines.append(f"  Hash: {book.book_hash}")
            if book.download_url:
                lines.append(f"  下载链接: {book.download_url}")
            if book.description and book.description not in ("无简介", ""):
                desc = book.description[:120] + "..." if len(book.description) > 120 else book.description
                lines.append(f"  简介: {desc}")

        return "\n".join(lines)

    @staticmethod
    def format_search_brief(results: list[BookSearchResult], header: str = "") -> str:
        """精简搜索结果：只保留平台、书名、必要的下载标识，供 LLM 转述。"""
        if not results:
            return "未搜索到相关书籍。"

        lines: list[str] = []
        if header:
            lines.append(header)

        for idx, book in enumerate(results, 1):
            # 主行：序号 + 平台 + 书名
            lines.append(f"[{idx}] [{book.platform}] {book.title}")
            # 紧跟一个下载标识行（LLM 用来调用 download_ebook）
            ident_parts: list[str] = []
            if book.book_id:
                ident_parts.append(f"id={book.book_id}")
            if book.book_hash:
                ident_parts.append(f"hash={book.book_hash}")
            if not ident_parts and book.download_url:
                ident_parts.append(f"url={book.download_url}")
            if ident_parts:
                lines.append(f"    └ " + " ".join(ident_parts))

        return "\n".join(lines)

    @staticmethod
    def format_download_result(result: DownloadResult) -> str:
        """将下载结果格式化为文本。"""
        if not result.ok:
            return f"[{result.platform}] {result.message}"

        lines = [f"[{result.platform}] {result.message}"]
        if result.file_name:
            lines.append(f"文件名: {result.file_name}")
        if result.local_path:
            lines.append(f"本地路径: {result.local_path}")
        if result.remote_url:
            lines.append(f"下载链接: {result.remote_url}")
        if result.links:
            lines.append("可选下载链接:")
            for i, link in enumerate(result.links, 1):
                lines.append(f"  {i}. {link}")
        return "\n".join(lines)
