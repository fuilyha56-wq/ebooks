"""Anna's Archive 电子书源。"""

from __future__ import annotations

from src.kernel.logger import get_logger

from .models import BookSearchResult, DownloadResult
from .utils import is_url_accessible, is_valid_annas_book_id

logger = get_logger("ebooks.annas")


class AnnasSource:
    """Anna's Archive 数据源。"""

    def __init__(self, config, proxy: str | None, max_results: int) -> None:
        self.config = config
        self.proxy = proxy
        self.max_results = max_results

    def _enabled(self) -> bool:
        return bool(self.config.platform.enable_annas)

    async def search(self, query: str, limit: int) -> list[BookSearchResult]:
        """搜索 Anna's Archive。"""
        if not self._enabled() or not query:
            return []
        if not await is_url_accessible("https://annas-archive.org", proxy=self.proxy):
            logger.warning("无法连接 Anna's Archive")
            return []
        try:
            from .annas_py import search as annas_search
            from .annas_py.models.args import Language

            results = annas_search(query, Language.ZH)
            books: list[BookSearchResult] = []
            for book in results[:limit]:
                file_info = getattr(book, "file_info", None)
                books.append(
                    BookSearchResult(
                        platform="Anna's Archive",
                        title=getattr(book, "title", "未知"),
                        authors=str(getattr(book, "authors", "未知") or "未知"),
                        year=str(getattr(book, "publish_date", "未知") or "未知"),
                        publisher=str(getattr(book, "publisher", "未知") or "未知"),
                        language=str(getattr(file_info, "language", "未知") if file_info else "未知"),
                        file_type=str(getattr(file_info, "extension", "未知") if file_info else "未知"),
                        cover_url=str(getattr(book, "thumbnail", "") or ""),
                        book_id=f"A{getattr(book, 'id', '')}",
                    )
                )
            return books
        except Exception as e:
            logger.error(f"Anna's Archive 搜索失败: {e}")
            return []

    async def download(self, book_id: str | None = None) -> DownloadResult:
        """获取 Anna's Archive 下载链接。"""
        if not self._enabled():
            return DownloadResult("Anna's Archive", False, "Anna's Archive 功能未启用。")
        if not is_valid_annas_book_id(book_id):
            return DownloadResult("Anna's Archive", False, "请提供有效的 Anna's Archive 书籍 ID。")
        try:
            from .annas_py import get_information as get_annas_information

            raw_id = str(book_id).lstrip("A")
            book_info = get_annas_information(raw_id)
            urls = getattr(book_info, "urls", [])
            links = [str(url.url) for url in urls if getattr(url, "url", None)]
            if not links:
                return DownloadResult("Anna's Archive", False, "未找到任何下载链接。")
            return DownloadResult("Anna's Archive", True, "Anna's Archive 暂不直接下载，请手动访问链接。", links=links)
        except Exception as e:
            logger.error(f"Anna's Archive 获取下载链接失败: {e}")
            return DownloadResult("Anna's Archive", False, "Anna's Archive 获取下载链接时发生错误。")
