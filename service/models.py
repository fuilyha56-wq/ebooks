"""ebooks 数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class BookSearchResult:
    """统一搜索结果。"""

    platform: str
    title: str
    authors: str = "未知"
    year: str = "未知"
    publisher: str = "未知"
    language: str = "未知"
    description: str = "无简介"
    file_type: str = "未知"
    file_size: str = "未知"
    cover_url: str = ""
    download_url: str = ""
    book_id: str = ""
    book_hash: str = ""
    extra: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class DownloadResult:
    """统一下载结果。"""

    platform: str
    ok: bool
    message: str
    file_name: str = ""
    local_path: Path | None = None
    remote_url: str = ""
    links: list[str] = field(default_factory=list)

    @property
    def has_file(self) -> bool:
        """是否包含可发送的本地文件。"""
        return self.local_path is not None and self.local_path.exists()
