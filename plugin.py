"""ebooks 插件入口。"""

from __future__ import annotations

from pathlib import Path

from src.app.plugin_system.base import BasePlugin, register_plugin
from src.kernel.logger import get_logger

from .command import EbooksCommand
from .config import EbooksConfig
from .service import EbooksService
from .tool import DownloadEbookTool, SearchEbooksTool

logger = get_logger("ebooks")


@register_plugin
class EbooksPlugin(BasePlugin):
    """多平台电子书搜索、下载与推荐插件。"""

    plugin_name: str = "ebooks"
    plugin_description: str = "多平台电子书搜索、下载与推荐插件"
    plugin_version: str = "1.0.0"

    configs: list[type] = [EbooksConfig]
    dependent_components: list[str] = []

    def get_components(self) -> list[type]:
        """返回插件组件类。"""
        if isinstance(self.config, EbooksConfig) and not self.config.plugin.enabled:
            logger.info("ebooks 已在配置中禁用")
            return []
        return [EbooksService, EbooksCommand, SearchEbooksTool, DownloadEbookTool]

    async def on_plugin_loaded(self) -> None:
        """插件加载后初始化临时目录。"""
        if not isinstance(self.config, EbooksConfig):
            return
        Path(self.config.storage.temp_dir).mkdir(parents=True, exist_ok=True)
