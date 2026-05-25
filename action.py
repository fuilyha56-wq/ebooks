"""ebooks 下载动作。"""

from __future__ import annotations

from typing import Annotated, AsyncGenerator
from typing import cast

from src.app.plugin_system.api.send_api import send_file, send_text
from src.app.plugin_system.api.service_api import get_service
from src.core.components.base.action import BaseAction
from src.kernel.logger import get_logger

from .service.ebooks_service import (
    ALL_PLATFORMS,
    EbooksService,
)

logger = get_logger("ebooks.action")


class SearchEbookAction(BaseAction):
    """搜索电子书并把精简结果交给 LLM 转述。"""

    action_name: str = "search_ebook"
    action_description: str = (
        "搜索多个电子书平台（Calibre-Web、Liber3、Archive.org、Z-Library、Anna's Archive）。"
        "返回精简的结果列表（仅平台 + 书名 + 下载所需的 ID/Hash/URL），由你用自然语言转述给用户。"
        "不要直接把整段返回值贴给用户，应该按你自己的人格风格挑选并简短介绍。"
        "下载所需的 ID/Hash/URL 仅供你内部记忆，便于用户挑选后调用 download_ebook。"
        "当用户询问、查找或想要某本书时调用。"
    )
    primary_action: bool = False
    dependencies: list[str] = ["ebooks:service:ebooks"]

    async def execute(
        self,
        query: Annotated[str, "搜索关键词，可以是书名、作者或主题"],
        platform: Annotated[
            str,
            "搜索平台，可选 all/calibre/liber3/archive/zlib/annas，默认 all",
        ] = "all",
        limit: Annotated[int, "返回结果最大数量，1-50，默认 10"] = 10,
    ) -> AsyncGenerator[tuple[bool, str] | None, None]:
        """搜索并把精简结果返回给 LLM。"""
        service = get_service("ebooks:service:ebooks")
        if service is None:
            yield False, "ebooks 服务未加载"
            return

        service = cast(EbooksService, service)

        if not query or not str(query).strip():
            yield False, "搜索关键词不能为空。"
            return

        platform_resolved = (platform or "all").lower().strip()

        # 给 LLM 一个执行中的占位符
        yield None

        try:
            if platform_resolved == "all":
                results = await service.search_all(query, limit)
                header = f"搜索 \"{query}\"，共 {len(results)} 条："
            elif platform_resolved in ALL_PLATFORMS:
                results = await service.search_platform(platform_resolved, query, limit)
                header = f"在 {platform_resolved} 搜索 \"{query}\"，共 {len(results)} 条："
            else:
                yield False, f"不支持的平台 \"{platform_resolved}\""
                return
        except Exception as e:
            logger.error(f"搜索动作失败: {e}")
            yield False, f"搜索时发生错误: {e}"
            return

        if not results:
            yield True, f"未搜索到与 \"{query}\" 相关的书籍。"
            return

        # 仅返回精简结果给 LLM，不主动 send_text；由 LLM 用自己人格风格转述
        text = service.format_search_brief(results, header)
        yield True, text


class DownloadEbookAction(BaseAction):
    """下载电子书动作。

    根据用户提供的下载链接或书籍 ID 自动识别平台并下载，将文件或链接发送到当前会话。
    """

    action_name: str = "download_ebook"
    action_description: str = (
        "根据用户提供的下载链接或书籍 ID 下载电子书。支持 Calibre-Web 链接、Archive.org 链接、"
        "Liber3 ID（L 开头）、Anna's Archive ID（A 开头）、Z-Library（需要 ID + Hash）。"
        "下载完成后会向当前会话发送文件或链接。"
    )
    primary_action: bool = False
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
    ) -> AsyncGenerator[tuple[bool, str] | None, None]:
        """执行下载。"""
        service = get_service("ebooks:service:ebooks")
        if service is None:
            yield False, "ebooks 服务未加载"
            return

        service = cast(EbooksService, service)

        if not identifier or not str(identifier).strip():
            yield False, "缺少下载标识。"
            return

        # 给 LLM 一个非 yield-text 占位，表示开始执行
        yield None

        stream_id = self.chat_stream.stream_id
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
            logger.error(f"下载动作失败: {e}")
            yield False, f"下载时发生错误: {e}"
            return

        if not result.ok:
            await send_text(f"[ebooks] {result.message}", stream_id=stream_id)
            yield False, result.message
            return

        # 优先发送本地文件
        if result.has_file and result.local_path is not None:
            file_name = result.file_name or result.local_path.name
            send_path = service.to_send_path(result.local_path)
            sent = await send_file(send_path, stream_id=stream_id, file_name=file_name)
            if sent:
                yield True, f"已发送文件: {file_name}"
                return
            # 发送失败回退为文本
            await send_text(
                f"[ebooks] 文件已下载到本地，但发送失败。本地路径: {result.local_path}",
                stream_id=stream_id,
            )
            yield True, "文件已下载，但发送失败。"
            return

        # 没有本地文件 → 发送文本（含远程链接）
        text = service.format_download_result(result)
        await send_text(text, stream_id=stream_id)
        yield True, text
