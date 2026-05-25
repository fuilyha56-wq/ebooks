"""ebooks 搜索工具，供 LLM 调用。"""

from __future__ import annotations

from typing import Annotated
from pathlib import Path

from src.app.plugin_system.api.send_api import send_file, send_text
from src.app.plugin_system.api.service_api import get_service
from src.core.components.base.tool import BaseTool
from src.core.components.types import ChatType
from src.kernel.logger import get_logger

from .service.ebooks_service import (
    ALL_PLATFORMS,
    PLATFORM_ANNAS,
    PLATFORM_ARCHIVE,
    PLATFORM_CALIBRE,
    PLATFORM_LIBER3,
    PLATFORM_ZLIB,
    EbooksService,
)

logger = get_logger("ebooks.tool")


class SearchEbooksTool(BaseTool):
    """多平台电子书搜索工具。"""

    tool_name: str = "search_ebooks"
    tool_description: str = (
        "搜索多个电子书平台（Calibre-Web、Liber3、Archive.org、Z-Library、Anna's Archive），"
        "返回书籍标题、作者、年份、下载信息等。当用户询问、查找或想要某本书时调用。"
    )
    chat_type: ChatType = ChatType.ALL
    dependencies: list[str] = ["ebooks:service:ebooks"]

    async def execute(
        self,
        query: Annotated[str, "搜索关键词，可以是书名、作者或主题"],
        platform: Annotated[
            str,
            "要搜索的平台。可选值：all（全部）、calibre（Calibre-Web）、liber3、archive（Archive.org）、zlib（Z-Library）、annas（Anna's Archive）。默认为 all。",
        ] = "all",
        limit: Annotated[int, "返回结果最大数量，1-50 之间，默认 10"] = 10,
    ) -> tuple[bool, str | dict]:
        """执行搜索。"""
        if not query or not query.strip():
            return False, "搜索关键词不能为空。"

        platform = (platform or "all").lower().strip()

        service: EbooksService | None = get_service("ebooks:service:ebooks")
        if service is None:
            return False, "ebooks 服务未启用。"

        try:
            if platform == "all":
                results = await service.search_all(query, limit)
                header = f"在所有平台搜索 \"{query}\"，共 {len(results)} 条结果："
            elif platform in ALL_PLATFORMS:
                results = await service.search_platform(platform, query, limit)
                header = f"在 {platform} 搜索 \"{query}\"，共 {len(results)} 条结果："
            else:
                return False, (
                    f"不支持的平台 \"{platform}\"。可选值：all、calibre、liber3、archive、zlib、annas。"
                )

            if not results:
                return True, f"未在 {platform} 搜索到与 \"{query}\" 相关的书籍。"

            text = service.format_search_results(results, header)
            return True, text
        except Exception as e:
            logger.error(f"搜索工具执行失败: {e}")
            return False, f"搜索时发生错误: {e}"


class DownloadEbookTool(BaseTool):
    """电子书下载工具。"""

    tool_name: str = "download_ebook"
    tool_description: str = (
        "根据用户提供的下载链接或书籍 ID 下载电子书。支持 Calibre-Web 链接、Archive.org 链接、"
        "Liber3 ID（L 开头）、Anna's Archive ID（A 开头）、Z-Library（需要 ID + Hash）。"
        "下载完成后会向当前会话发送文件或链接。"
    )
    chat_type: ChatType = ChatType.ALL
    dependencies: list[str] = ["ebooks:service:ebooks"]

    async def execute(
        self,
        identifier: Annotated[
            str,
            "书籍标识：可以是 Calibre-Web 下载链接、Archive.org 下载链接、Liber3 ID（L+32位hex）、Anna's Archive ID（A+32位hex）、或 Z-Library 数字 ID。",
        ],
        zlib_hash: Annotated[
            str | None,
            "Z-Library 时必填的 6 位 hash 字符串。下载非 Z-Library 时留空。",
        ] = None,
        platform: Annotated[
            str | None,
            "可选：强制指定平台。可选值 calibre/liber3/archive/zlib/annas。默认根据 identifier 自动识别。",
        ] = None,
        stream_id: Annotated[
            str | None,
            "可选：当前会话 stream_id。提供时会尝试直接发送文件或链接。",
        ] = None,
    ) -> tuple[bool, str | dict]:
        """执行下载。"""
        if not identifier or not str(identifier).strip():
            return False, "缺少下载标识。"

        service: EbooksService | None = get_service("ebooks:service:ebooks")
        if service is None:
            return False, "ebooks 服务未启用。"

        platform_resolved = (platform or "").lower().strip() or None

        try:
            if platform_resolved and platform_resolved in ALL_PLATFORMS:
                if platform_resolved == "zlib":
                    result = await service.download_platform("zlib", identifier, zlib_hash)
                else:
                    result = await service.download_platform(platform_resolved, identifier)
            else:
                result = await service.download_auto(identifier, zlib_hash)
        except Exception as e:
            logger.error(f"下载工具执行失败: {e}")
            return False, f"下载时发生错误: {e}"

        text = service.format_download_result(result)
        if not result.ok:
            if stream_id:
                await send_text(f"[ebooks] {result.message}", stream_id=stream_id)
            return False, text

        if result.has_file and result.local_path is not None:
            file_name = result.file_name or Path(result.local_path).name
            send_path = service.to_send_path(result.local_path)
            if stream_id:
                sent = await send_file(send_path, stream_id=stream_id, file_name=file_name)
                if sent:
                    return True, f"已发送文件: {file_name}"
                await send_text(
                    f"[ebooks] 文件已下载到本地，但发送失败。本地路径: {result.local_path}",
                    stream_id=stream_id,
                )
                return True, "文件已下载，但发送失败。"
            return True, text

        if stream_id:
            await send_text(text, stream_id=stream_id)
        return True, text

__all__ = [
    "SearchEbooksTool",
    "DownloadEbookTool",
    "PLATFORM_ANNAS",
    "PLATFORM_ARCHIVE",
    "PLATFORM_CALIBRE",
    "PLATFORM_LIBER3",
    "PLATFORM_ZLIB",
]
