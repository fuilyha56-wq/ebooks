"""ebooks 命令组件。"""

from __future__ import annotations

from src.app.plugin_system.api import send_api
from src.app.plugin_system.api.service_api import get_service
from src.app.plugin_system.base import BaseCommand, cmd_route
from src.core.components.types import ChatType, PermissionLevel
from src.kernel.logger import get_logger

from .config import EbooksConfig
from .service.ebooks_service import (
    ALL_PLATFORMS,
    PLATFORM_ANNAS,
    PLATFORM_ARCHIVE,
    PLATFORM_CALIBRE,
    PLATFORM_LIBER3,
    PLATFORM_ZLIB,
    EbooksService,
)

logger = get_logger("ebooks.command")

HELP_TEXT = (
    "ebooks 多平台电子书命令：\n"
    "/ebooks help                              显示此帮助\n"
    "/ebooks platforms                         查看启用的平台\n"
    "/ebooks search <关键词> [数量]            在所有平台搜索\n"
    "/ebooks calibre <关键词> [数量]           Calibre-Web 搜索\n"
    "/ebooks liber3 <关键词> [数量]            Liber3 搜索\n"
    "/ebooks archive <关键词> [数量]           Archive.org 搜索\n"
    "/ebooks zlib <关键词> [数量]              Z-Library 搜索\n"
    "/ebooks annas <关键词> [数量]             Anna's Archive 搜索\n"
    "/ebooks recommend [数量]                  Calibre-Web 随机推荐\n"
    "/ebooks download <标识> [hash]            自动识别下载\n"
    "  - Calibre-Web 链接 / Archive.org 链接\n"
    "  - Liber3 ID（L+32位hex）/ Anna's Archive ID（A+32位hex）\n"
    "  - Z-Library: <数字ID> <6位hash>\n"
)


class EbooksCommand(BaseCommand):
    """ebooks 命令入口。"""

    command_name: str = "ebooks"
    command_description: str = "多平台电子书搜索、下载与推荐"
    permission_level = PermissionLevel.USER
    chat_type = ChatType.ALL
    command_prefix = "/"
    dependencies: list[str] = ["ebooks:service:ebooks"]

    def _config(self) -> EbooksConfig:
        return self.plugin.config  # type: ignore[return-value]

    def _service(self) -> EbooksService | None:
        svc = get_service("ebooks:service:ebooks")
        return svc if isinstance(svc, EbooksService) else None

    def _check_permission(self) -> tuple[bool, str]:
        cfg = self._config()
        if cfg.permission.public:
            return True, ""
        return False, "ebooks 命令仅对授权用户开放。"

    @cmd_route()
    async def root(self) -> tuple[bool, str]:
        """根命令显示帮助。"""
        return True, HELP_TEXT

    @cmd_route("help")
    async def help(self) -> tuple[bool, str]:
        return True, HELP_TEXT

    @cmd_route("platforms")
    async def platforms(self) -> tuple[bool, str]:
        cfg = self._config()
        flags = {
            PLATFORM_CALIBRE: cfg.platform.enable_calibre,
            PLATFORM_LIBER3: cfg.platform.enable_liber3,
            PLATFORM_ARCHIVE: cfg.platform.enable_archive,
            PLATFORM_ZLIB: cfg.platform.enable_zlib,
            PLATFORM_ANNAS: cfg.platform.enable_annas,
        }
        lines = ["平台启用状态："]
        for p in ALL_PLATFORMS:
            mark = "✓" if flags[p] else "✗"
            lines.append(f"  [{mark}] {p}")
        return True, "\n".join(lines)

    async def _do_search(self, platform: str | None, query: str, limit_str: str | None) -> tuple[bool, str]:
        ok, msg = self._check_permission()
        if not ok:
            return False, msg
        if not query:
            return False, "请提供搜索关键词。"

        service = self._service()
        if service is None:
            return False, "ebooks 服务未启用。"

        limit: int | None = None
        if limit_str and str(limit_str).strip().isdigit():
            limit = int(limit_str)

        try:
            if platform is None:
                results = await service.search_all(query, limit)
                header = f"在所有平台搜索 \"{query}\"，共 {len(results)} 条结果："
            else:
                results = await service.search_platform(platform, query, limit)
                header = f"在 {platform} 搜索 \"{query}\"，共 {len(results)} 条结果："
            return True, service.format_search_results(results, header)
        except Exception as e:
            logger.error(f"搜索失败: {e}")
            return False, f"搜索时发生错误: {e}"

    @cmd_route("search")
    async def search_all(self, query: str = "", limit: str = "") -> tuple[bool, str]:
        return await self._do_search(None, query, limit or None)

    @cmd_route("calibre")
    async def search_calibre(self, query: str = "", limit: str = "") -> tuple[bool, str]:
        return await self._do_search(PLATFORM_CALIBRE, query, limit or None)

    @cmd_route("liber3")
    async def search_liber3(self, query: str = "", limit: str = "") -> tuple[bool, str]:
        return await self._do_search(PLATFORM_LIBER3, query, limit or None)

    @cmd_route("archive")
    async def search_archive(self, query: str = "", limit: str = "") -> tuple[bool, str]:
        return await self._do_search(PLATFORM_ARCHIVE, query, limit or None)

    @cmd_route("zlib")
    async def search_zlib(self, query: str = "", limit: str = "") -> tuple[bool, str]:
        return await self._do_search(PLATFORM_ZLIB, query, limit or None)

    @cmd_route("annas")
    async def search_annas(self, query: str = "", limit: str = "") -> tuple[bool, str]:
        return await self._do_search(PLATFORM_ANNAS, query, limit or None)

    @cmd_route("recommend")
    async def recommend(self, n: str = "5") -> tuple[bool, str]:
        ok, msg = self._check_permission()
        if not ok:
            return False, msg
        service = self._service()
        if service is None:
            return False, "ebooks 服务未启用。"
        try:
            count = int(n) if str(n).isdigit() else 5
        except ValueError:
            count = 5
        results = await service.recommend_calibre(count)
        if not results:
            return True, "暂无推荐结果（Calibre-Web 未启用或无可用书籍）。"
        return True, service.format_search_results(results, f"Calibre-Web 推荐 {len(results)} 本：")

    @cmd_route("download")
    async def download(self, identifier: str = "", second: str = "") -> tuple[bool, str]:
        ok, msg = self._check_permission()
        if not ok:
            return False, msg
        if not identifier:
            return False, "请提供下载标识（链接或 ID）。"

        service = self._service()
        if service is None:
            return False, "ebooks 服务未启用。"

        try:
            result = await service.download_auto(identifier, second or None)
        except Exception as e:
            logger.error(f"下载失败: {e}")
            return False, f"下载时发生错误: {e}"

        if not result.ok:
            return False, service.format_download_result(result)

        # 命令通道：若有本地文件则发送文件 + 文本回执
        if result.has_file and result.local_path is not None:
            file_name = result.file_name or result.local_path.name
            send_path = service.to_send_path(result.local_path)
            sent = await send_api.send_file(
                send_path,
                self.stream_id,
                file_name=file_name,
            )
            if sent:
                return True, f"已发送文件: {file_name}"
            return True, (
                f"文件已下载到本地，但发送失败。本地路径: {result.local_path}"
            )

        return True, service.format_download_result(result)

    async def execute(self, message_text: str) -> tuple[bool, str]:
        """主动回发文本结果。"""
        success, result = await super().execute(message_text)
        if result:
            await send_api.send_text(result, self.stream_id, reply_to=self.message_id or None)
        return success, result
