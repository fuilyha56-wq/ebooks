# ebooks 插件迁移说明

`ebooks` 是从 AstrBot 插件 `astrbot_plugin_ebooks` 迁移到 Neo-MoFox 插件体系的电子书搜索与下载插件。目标是在 Neo-MoFox 中提供统一的电子书搜索、下载、推荐与 LLM 可调用能力。

## 迁移来源

- 源插件目录：`../astrbot_plugin_ebooks-master`
- 源插件名称：`astrbot_plugin_ebooks`
- 源插件版本：`2.0.0`
- 源插件作者：`buding`
- 目标项目：Neo-MoFox
- 目标目录：`./ebooks`

## 功能范围

计划迁移以下能力：

1. 多平台电子书搜索
   - Calibre-Web
   - Liber3
   - Archive.org
   - Z-Library
   - Anna's Archive

2. 多平台电子书下载
   - Calibre-Web：通过 OPDS 下载链接下载
   - Liber3：通过 `L` 开头的书籍 ID 下载
   - Archive.org：通过 `archive.org/download/...` 链接下载
   - Z-Library：通过书籍 ID + Hash 下载
   - Anna's Archive：暂不直接下载文件，只返回可手动访问的下载链接

3. 随机推荐
   - 目前仅计划支持 Calibre-Web 推荐
   - 从 Calibre-Web 的 OPDS 目录中随机抽取指定数量书籍

4. LLM 可调用能力
   - 搜索电子书
   - 下载电子书
   - 自动识别下载参数属于哪个平台

## Neo-MoFox 插件设计

按照 `AI插件编写规范.md`，迁移后插件应符合以下结构：

```text
ebooks/
  README.md
  manifest.json
  __init__.py
  plugin.py
  config.py
  command.py
  tool.py
  service/
    __init__.py
    models.py
    utils.py
    calibre_source.py
    liber3_source.py
    archive_source.py
    zlib_source.py
    annas_source.py
    zlibrary.py
    annas_py/
      ...
```

### 组件规划

| 组件 | 类型 | 说明 |
| --- | --- | --- |
| `EbooksPlugin` | Plugin | 插件入口，负责注册配置和组件 |
| `EbooksConfig` | Config | 管理平台开关、账号、代理、搜索数量等配置 |
| `EbooksCommand` | Command | 提供 `/ebooks` 命令式交互 |
| `EbooksService` | Service | 统一封装搜索、下载、推荐逻辑，供命令和工具复用 |
| `SearchEbooksTool` | Tool | 给 LLM 调用，用于搜索电子书 |
| `DownloadEbookTool` | Tool | 给 LLM 调用，用于下载电子书或获取下载链接 |

说明：搜索与下载能力统一注册为 Tool。

## 配置项

迁移后建议配置如下：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `plugin.enabled` | `true` | 是否启用插件 |
| `output.enable_merge_forward` | `true` | 是否合并搜索结果输出 |
| `platform.enable_calibre` | `false` | 是否启用 Calibre-Web |
| `platform.enable_liber3` | `true` | 是否启用 Liber3 |
| `platform.enable_archive` | `true` | 是否启用 Archive.org |
| `platform.enable_zlib` | `false` | 是否启用 Z-Library |
| `platform.enable_annas` | `false` | 是否启用 Anna's Archive |
| `platform.calibre_web_url` | `http://127.0.0.1:8083` | Calibre-Web 根地址 |
| `platform.zlib_email` | 空 | Z-Library 登录邮箱 |
| `platform.zlib_password` | 空 | Z-Library 登录密码 |
| `search.max_results` | `20` | 默认搜索数量 |
| `network.proxy` | 空 | 可选代理；为空时可读取环境代理 |
| `storage.temp_dir` | `data/ebooks/temp` | 下载临时文件目录 |

## 命令设计

Neo-MoFox 中建议提供一个主命令：`/ebooks`。

### 帮助

```text
/ebooks help
```

显示插件帮助、支持平台、配置说明和命令示例。

### 通用搜索

```text
/ebooks search <关键词> [数量]
```

示例：

```text
/ebooks search Python 10
/ebooks search 机器学习
```

行为：

- 同时查询已启用的平台。
- 每个平台最多返回 `数量` 条结果。
- 未填写数量时使用 `search.max_results`。
- 搜索结果中应包含可用于下载的 ID、Hash 或 URL。

### 通用下载

```text
/ebooks download <URL/ID> [Hash]
```

示例：

```text
/ebooks download https://archive.org/download/example/example.epub
/ebooks download L0123456789abcdef0123456789abcdef
/ebooks download 123456 abcdef
/ebooks download A0123456789abcdef0123456789abcdef
```

行为：

- 传入两个参数时，优先按 Z-Library `ID + Hash` 处理。
- Calibre-Web 链接需包含 `/opds/download/`。
- Archive.org 链接需匹配 `https://archive.org/download/<identifier>/<filename>`。
- Liber3 ID 格式为 `L` + 32 位十六进制。
- Anna's Archive ID 格式为 `A` + 32 位十六进制。

### 平台搜索

```text
/ebooks calibre search <关键词> [数量]
/ebooks liber3 search <关键词> [数量]
/ebooks archive search <关键词> [数量]
/ebooks zlib search <关键词> [数量]
/ebooks annas search <关键词> [数量]
```

### 平台下载

```text
/ebooks calibre download <下载链接>
/ebooks liber3 download <L开头ID>
/ebooks archive download <下载链接>
/ebooks zlib download <ID> <Hash>
/ebooks annas download <A开头ID>
```

### 推荐

```text
/ebooks calibre recommend <数量>
```

限制：

- 目前仅 Calibre-Web 支持推荐。
- 推荐数量建议限制在 `1-50`。

## 输出格式

搜索结果建议包含：

- 书名
- 作者
- 年份
- 出版社
- 语言
- 文件格式
- 文件大小
- 简介
- 封面图，若平台可用
- 下载标识，例如 URL、ID、Hash

下载结果建议：

- 能直接下载文件的平台，发送文件。
- Anna's Archive 返回手动下载链接。
- 网络不可达、配置未启用、参数格式错误时返回明确错误信息。

## 平台实现要点

### Calibre-Web

- 使用 OPDS 搜索接口：`<calibre_web_url>/opds/search/<query>`
- 解析 Atom XML。
- 下载链接来自 OPDS acquisition link。
- 支持随机推荐。

### Liber3

- 搜索接口：`/v1/searchV2`
- 详情接口：`/v1/book`
- 下载通过 IPFS 网关链接构造。
- 下载 ID 在展示时加 `L` 前缀，实际请求时去掉前缀。

### Archive.org

- 搜索使用 `advancedsearch.php`。
- 元数据使用 `metadata/<identifier>`。
- 仅筛选 `pdf`、`epub` 等电子书格式。
- 下载时需要保存临时文件后发送，并在发送后清理。

### Z-Library

- 需要配置登录邮箱和密码。
- 启用但账号为空时应自动禁用或返回配置错误。
- 下载需要 `book_id` 和 6 位十六进制 `hash`。
- 注意网络可达性和登录状态重试。

### Anna's Archive

- 搜索使用源插件内置 `annas_py`。
- 当前只返回下载链接，不直接下载文件。
- 默认搜索语言为中文。

## 依赖

源插件涉及以下第三方库：

- `aiohttp`
- `aiofiles`
- `beautifulsoup4`
- `Pillow`

迁移后需要在 `manifest.json` 的 `python_dependencies` 中声明。

如果继续使用源插件的 Z-Library 和 Anna's Archive 内置代码，还需要一并迁移：

- `Zlibrary.py`
- `annas_py/`

## 注意事项

1. Neo-MoFox 插件内部必须使用相对导入，不要使用 `data.plugins...` 或 `plugins.ebooks...` 这类绝对导入。
2. `manifest.json` 的 `name` 必须与 `plugin.py` 中的 `plugin_name` 一致。
3. `manifest.include` 要与 `get_components()` 返回的组件保持一致。
4. 异步后台任务不要直接使用 `asyncio.create_task()`，应按 Neo-MoFox 规范走 `task_manager`。
5. Service 不能假设是单例；跨调用状态不要只放在 Service 实例字段里。
6. 下载文件属于副作用能力，如果 Tool 不能发送文件，应实现为 Action 或由 Command 调用 Service 后发送。
7. 搜索和下载外部站点可能受网络、代理、地区访问限制影响，需要给用户清晰错误提示。
8. 不应在 README 或代码中写入真实 Z-Library 账号密码。

## 初步迁移步骤

1. 建立 Neo-MoFox 插件骨架：`manifest.json`、`plugin.py`、`config.py`、`command.py`、`service/`。
2. 将源插件的平台逻辑拆到 `service/*_source.py`。
3. 将 AstrBot 消息对象替换为 Neo-MoFox 可发送的文本、图片、文件输出模型。
4. 实现 `EbooksService.search_all()`、`download_auto()`、`recommend_calibre()`。
5. 实现 `/ebooks` 命令路由。
6. 实现 LLM 查询工具和下载动作。
7. 补充依赖声明与基础测试。
8. 在目标 bot 环境中按平台逐个验证。

## 待确认问题

1. Neo-MoFox 当前发送文件、图片、合并消息的推荐 API 是哪一套？需要读取现有插件或核心发送接口后确定。
2. 下载能力要作为 LLM Tool、Action，还是只开放命令？如果希望 LLM 主动发送文件，更适合实现为 Action。
3. 是否要默认启用 Liber3 和 Archive.org？源插件默认启用，但实际网络环境可能不稳定。
4. 是否需要把 Anna's Archive 和 Z-Library 这种外部资源站功能默认关闭，仅用户手动配置后启用？
