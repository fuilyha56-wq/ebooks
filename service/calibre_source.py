"""Calibre-Web 电子书源。"""

from __future__ import annotations

import random
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import quote_plus, unquote, urljoin

from src.kernel.logger import get_logger

from .models import BookSearchResult, DownloadResult
from .utils import SharedSession, is_valid_calibre_book_url

logger = get_logger("ebooks.calibre")


class CalibreSource(SharedSession):
    """Calibre-Web OPDS 数据源。"""

    def __init__(self, config, proxy: str | None, max_results: int, timeout: int = 30) -> None:
        super().__init__(proxy, timeout)
        self.config = config
        self.max_results = max_results

    def _enabled(self) -> bool:
        return bool(self.config.platform.enable_calibre)

    def _base_url(self) -> str:
        return str(self.config.platform.calibre_web_url).rstrip("/")

    async def _search_calibre_web(self, query: str, limit: int | None = None) -> list[BookSearchResult]:
        search_url = f"{self._base_url()}/opds/search/{query}"
        session = await self.get_session()
        async with session.get(search_url, proxy=self.proxy) as response:
            if response.status != 200:
                logger.error(f"Calibre-Web 搜索失败，状态码: {response.status}")
                return []
            content_type = response.headers.get("Content-Type", "")
            if "application/atom+xml" not in content_type and "xml" not in content_type:
                logger.error(f"Calibre-Web 返回类型异常: {content_type}")
                return []
            data = await response.text()
            return self._parse_opds_response(data, limit)

    def _parse_opds_response(self, xml_data: str, limit: int | None = None) -> list[BookSearchResult]:
        xml_data = re.sub(r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD]", "", xml_data)
        xml_data = re.sub(r"\s+", " ", xml_data)
        root = ET.fromstring(xml_data)
        namespace = {"default": "http://www.w3.org/2005/Atom"}
        entries = root.findall("default:entry", namespace)
        results: list[BookSearchResult] = []

        for entry in entries:
            title_element = entry.find("default:title", namespace)
            title = title_element.text if title_element is not None else "未知"
            author_elements = entry.findall("default:author/default:name", namespace)
            authors = ", ".join(author.text or "未知" for author in author_elements) if author_elements else "未知"
            summary_element = entry.find("default:summary", namespace)
            summary = summary_element.text if summary_element is not None else "无描述"
            published_element = entry.find("default:published", namespace)
            year = "未知"
            if published_element is not None and published_element.text:
                try:
                    year = str(datetime.fromisoformat(published_element.text).year)
                except ValueError:
                    year = "未知"

            cover_link = ""
            cover_element = entry.find("default:link[@rel='http://opds-spec.org/image']", namespace)
            cover_suffix = cover_element.attrib.get("href", "") if cover_element is not None else ""
            if cover_suffix and re.match(r"^/opds/cover/\d+$", cover_suffix):
                cover_link = urljoin(self._base_url(), cover_suffix)

            acquisition_element = entry.find("default:link[@rel='http://opds-spec.org/acquisition']", namespace)
            download_link = ""
            file_type = "未知"
            file_size = "未知"
            if acquisition_element is not None:
                download_suffix = acquisition_element.attrib.get("href", "")
                if download_suffix and re.match(r"^/opds/download/\d+/[\w]+/$", download_suffix):
                    download_link = urljoin(self._base_url(), download_suffix)
                file_type = acquisition_element.attrib.get("type", "未知")
                file_size = acquisition_element.attrib.get("length", "未知")

            results.append(
                BookSearchResult(
                    platform="Calibre-Web",
                    title=title,
                    authors=authors,
                    year=year,
                    description=summary or "无简介",
                    file_type=file_type,
                    file_size=file_size,
                    cover_url=cover_link,
                    download_url=download_link,
                )
            )
        return results[:limit]

    async def search(self, query: str, limit: int) -> list[BookSearchResult]:
        """搜索 Calibre-Web。"""
        if not self._enabled():
            return []
        if not query:
            return []
        try:
            return await self._search_calibre_web(quote_plus(query), limit)
        except Exception as e:
            logger.error(f"Calibre-Web 搜索失败: {e}")
            return []

    async def download(self, book_url: str | None = None) -> DownloadResult:
        """解析 Calibre-Web 下载链接。"""
        if not self._enabled():
            return DownloadResult("Calibre-Web", False, "Calibre-Web 功能未启用。")
        if not is_valid_calibre_book_url(book_url):
            return DownloadResult("Calibre-Web", False, "请提供有效的 Calibre-Web 下载链接。")
        try:
            session = await self.get_session()
            async with session.head(book_url, proxy=self.proxy, allow_redirects=True) as response:
                if response.status >= 400:
                    return DownloadResult("Calibre-Web", False, f"无法访问电子书，状态码: {response.status}")
                file_name = self._filename_from_headers(response.headers.get("Content-Disposition", ""))
                return DownloadResult(
                    platform="Calibre-Web",
                    ok=True,
                    message="已获取 Calibre-Web 下载链接。",
                    file_name=file_name or "calibre_book",
                    remote_url=book_url or "",
                )
        except Exception as e:
            logger.error(f"Calibre-Web 下载失败: {e}")
            return DownloadResult("Calibre-Web", False, "Calibre-Web 下载电子书时发生错误。")

    async def recommend(self, n: int) -> list[BookSearchResult]:
        """随机推荐 Calibre-Web 书籍。"""
        if not self._enabled():
            return []
        results = await self._search_calibre_web("*", None)
        if not results:
            return []
        return random.sample(results, min(max(n, 1), len(results)))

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
