"""ebooks 插件配置。"""

from __future__ import annotations

from typing import ClassVar

from src.app.plugin_system.base import BaseConfig, Field, SectionBase, config_section


class EbooksConfig(BaseConfig):
    """ebooks 插件配置。"""

    config_name: ClassVar[str] = "config"
    config_description: ClassVar[str] = "多平台电子书搜索、下载与推荐插件配置。"

    @config_section("plugin")
    class PluginSection(SectionBase):
        """插件开关。"""

        enabled: bool = Field(default=True, description="是否启用 ebooks 插件。")

    @config_section("output")
    class OutputSection(SectionBase):
        """输出配置。"""

        enable_cover: bool = Field(default=False, description="搜索结果是否尝试展示封面图。第一版主要输出文本。")

    @config_section("platform")
    class PlatformSection(SectionBase):
        """电子书平台配置。"""

        enable_calibre: bool = Field(default=False, description="是否启用 Calibre-Web 搜索与下载。")
        enable_liber3: bool = Field(default=True, description="是否启用 Liber3 搜索与下载。")
        enable_archive: bool = Field(default=True, description="是否启用 Archive.org 搜索与下载。")
        enable_zlib: bool = Field(default=False, description="是否启用 Z-Library 搜索与下载。")
        enable_annas: bool = Field(default=False, description="是否启用 Anna's Archive 搜索与链接获取。")
        calibre_web_url: str = Field(default="http://127.0.0.1:8083", description="Calibre-Web 根地址。")
        zlib_email: str = Field(default="", description="Z-Library 登录邮箱。")
        zlib_password: str = Field(default="", description="Z-Library 登录密码。")

    @config_section("network")
    class NetworkSection(SectionBase):
        """网络配置。"""

        proxy: str = Field(default="", description="代理地址，如 http://127.0.0.1:7890；为空时读取环境变量 https_proxy。")
        request_timeout: int = Field(default=30, description="HTTP 请求超时秒数，范围 5-120。")

    @config_section("search")
    class SearchSection(SectionBase):
        """搜索配置。"""

        max_results: int = Field(default=20, description="默认最大搜索结果数，范围 1-50。")

    @config_section("storage")
    class StorageSection(SectionBase):
        """存储配置。"""

        temp_dir: str = Field(default="data/ebooks/temp", description="下载临时文件目录。")
        wsl_path_convert: bool = Field(
            default=False,
            description="发送文件时将 Windows 路径转换为 WSL 路径（C:\\foo → /mnt/c/foo）。Napcat 运行在 WSL 中且 Mofox 在 Windows 上时启用。",
        )

    @config_section("permission")
    class PermissionSection(SectionBase):
        """权限配置。"""

        public: bool = Field(default=True, description="是否允许普通用户使用命令。")

    plugin: PluginSection = Field(default_factory=PluginSection)
    output: OutputSection = Field(default_factory=OutputSection)
    platform: PlatformSection = Field(default_factory=PlatformSection)
    network: NetworkSection = Field(default_factory=NetworkSection)
    search: SearchSection = Field(default_factory=SearchSection)
    storage: StorageSection = Field(default_factory=StorageSection)
    permission: PermissionSection = Field(default_factory=PermissionSection)
