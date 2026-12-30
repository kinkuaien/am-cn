# 国区音乐 MCP v0.3.0

在 Windows 或 macOS 上用 Codex 管理 Apple Music 中国大陆区歌单。可以搜歌、选录音版本、创建和改名歌单，也可以把还没收藏的歌曲直接加到歌单。

[下载 Windows 安装包](https://github.com/kinkuaien/am-cn/releases/download/v0.3.0/am-cn-v0.3.0-windows.zip) · [下载 macOS 安装包](https://github.com/kinkuaien/am-cn/releases/download/v0.3.0/am-cn-v0.3.0-macos.zip) · [操作方法](#操作方法) · [更新日志](CHANGELOG.md) · [参与维护](CONTRIBUTING.md)

> 新建「雨夜散步」，从国区挑 12 首轻爵士，排除我资料库里已有的歌曲。先列候选，等我选好再添加。

这是本地运行的 stdio MCP 服务，兼容 Codex 和其他 stdio 客户端，无需 Apple 开发者密钥。搜索公开曲库无需登录。在线加歌需要可用的国区 Apple Music 订阅。首次安装要联网，安装脚本用 [uv](https://docs.astral.sh/uv/getting-started/installation/) 准备 Python 3.12 和锁定版本的依赖。

| 平台 | 使用方式 | 验证范围 |
| --- | --- | --- |
| Windows | 独立 Edge 或 Chrome 窗口登录，读写云端资料库。无需安装 Apple Music 客户端 | [Windows Server 2025 x64 实测通过](https://github.com/kinkuaien/am-cn/actions/runs/52736018308/job/163217270726)，覆盖正式包安装、Codex 注册、MCP 握手、国区搜歌和双浏览器未登录检查 |
| macOS | 使用本机「音乐」App，在线加歌通过原生菜单 | Apple 芯片 Mac 已验证，Intel Mac 未实测 |

## Windows 安装

GitHub Actions 使用空白浏览器资料，不登录 Apple 账户。真实国区账户的歌单读写已在 Mac Chrome 上验证。Windows 11 桌面、交互登录及登录后的实际写入仍待验证。

建议使用 Windows 11 x64、最新版 Edge 或 Chrome 以及已安装的 Codex CLI。请在 Windows 本机 PowerShell 中操作。浏览器支持范围见 [Playwright 系统要求](https://playwright.dev/python/docs/intro#system-requirements)。

1. 下载 Windows 安装包，完整解压到长期保留的可写目录。请勿直接在压缩包里运行脚本。
2. 在 PowerShell 里运行 `uv --version` 和 `codex --version`。如果缺少 uv，运行 `winget install --id astral-sh.uv -e`，安装后重新打开 PowerShell。
3. 在包含 `install.cmd` 的文件夹里打开终端，依次执行下面两条命令。也可以依次双击两个文件。

```powershell
.\install.cmd
.\login.cmd
```

`install.cmd` 安装依赖、运行离线测试、启动浏览器驱动、核对 7 个工具，随后在 Codex 注册或更新 `am-cn`。`login.cmd` 打开独立的 Apple Music 窗口。只在 Apple 页面输入账户和验证码，不要发给聊天助手。登录后程序会检查账户地区和歌单读取权限，成功后自动关闭窗口。

**新开一个 Codex 会话**，先试「用 am-cn 列出我的播放列表，不做修改」。之后访问账户时会在后台重新使用这份独立的浏览器资料。云端结果同步到其他设备可能有延迟。

### 切换浏览器与检查登录

默认优先使用 Edge，检测不到 Edge 且已有 Chrome 时使用 Chrome。若要指定 Chrome，在同一个 PowerShell 窗口执行以下命令。安装脚本会把选择写入该服务的 Codex 配置。要切换到 Edge，请将 `chrome` 换成 `msedge`，重新运行两条脚本。两种浏览器的登录资料互相独立。

```powershell
$env:AM_CN_BROWSER = 'chrome'
.\install.cmd
.\login.cmd
```

仅安装并自检可执行 `.\install.cmd --check`，不会注册 Codex 或访问账户。检查当前登录可运行 `.\.venv\Scripts\python.exe -X utf8 -B webplayer.py check`。若指定过浏览器，请先在当前终端设置相同的 `AM_CN_BROWSER`。

## macOS 安装

1. 下载并解压 macOS 安装包，将整个文件夹移到长期保留的位置。在该文件夹打开终端。
2. 准备 Xcode 命令行工具、uv 和 Codex CLI。如有需要，运行 `xcode-select --install`。Homebrew 用户可运行 `brew install uv`。
3. 执行 `bash install.sh`。脚本编译 Swift 助手、运行自检并注册 `am-cn`。仅安装和检查可执行 `bash install.sh --check`。

重新打开 Codex 会话。在「系统设置 → 隐私与安全性 → 自动化」允许实际运行 MCP 的宿主控制「音乐」。添加在线曲目还需授予宿主「辅助功能」权限。请让 Mac 保持解锁，打开「音乐」主窗口，登录国区订阅账户。添加时暂时不要切换「音乐」页面。

## 手动配置

没有 Codex CLI 或另用 stdio 客户端时，先按平台运行上面的 `--check` 命令。Windows 还要执行 `.\login.cmd`。以下路径都需换成解压目录的绝对路径。

Windows 用户可以在 Codex 配置文件 `config.toml` 中添加或更新同名配置，避免重复添加。

```toml
[mcp_servers.am-cn]
command = 'C:\Apps\国区音乐 MCP v0.3.0\.venv\Scripts\python.exe'
args = ["-X", "utf8", "-B", 'C:\Apps\国区音乐 MCP v0.3.0\server.py']
```

其他客户端可使用下面的 JSON 配置。macOS 使用 `.venv/bin/python` 和 `server.py` 的绝对路径。Windows 将 `command` 改为 `.venv\Scripts\python.exe` 的绝对路径，JSON 字符串中的反斜线写成 `\\`。

```json
{
  "mcpServers": {
    "am-cn": {
      "command": "/absolute/path/am-cn/.venv/bin/python",
      "args": ["-X", "utf8", "-B", "/absolute/path/am-cn/server.py"]
    }
  }
}
```

## 七个工具

| 工具 | 用途 |
| --- | --- |
| `list_playlists` | 获取歌单名称、编号和普通歌单标记 |
| `tracks` | 分页浏览、按关键字搜索资料库或指定歌单，可选跨订阅歌单搜索 |
| `search_cn` | 搜索国区歌曲，返回曲名、艺人、歌曲编号和国区链接 |
| `new_playlist` | 新建空白普通歌单 |
| `rename_playlist` | 按歌单编号改名 |
| `edit_playlist` | 按歌曲编号添加或移出，每批 1–25 首 |
| `add_catalog_tracks` | 预检或添加国区在线歌曲，每批 1–5 首 |

需要排除资料库已有歌曲时，让客户端先用 `tracks` 检查资料库，按歌曲编号或曲名、艺人和专辑比较。加歌工具自身只检查目标歌单。服务不提供删除整个歌单、删除资料库原曲或自动播放的工具。

## 操作方法

1. 用 `list_playlists` 获取目标歌单的 `id`，或用 `new_playlist` 新建。Windows 歌单编号以 `p.` 开头，Mac 原生歌单编号是 16 位十六进制值。换平台后请重新获取编号。
2. 用 `search_cn` 搜索歌曲，区分录音室版、现场版或重制版。也可以提供国区单曲分享链接。
3. 用 `add_catalog_tracks` 添加。下面的 Windows 示例只做预检，使用时把 `p.example` 换成实际歌单编号。

```json
{
  "playlist_id": "p.example",
  "catalog_ids": ["1485220317", "https://music.apple.com/cn/song/1546060212"],
  "dry_run": true
}
```

预检核对歌曲、目标和重复项，不写入歌单。省略 `dry_run` 或设为 `false` 才写入。支持 `/cn/song/…` 及带 `?i=歌曲编号` 的 `/cn/album/…` 链接。服务只使用解析出的编号，不访问任意输入网址。

| 逐首结果 | 含义 |
| --- | --- |
| `planned` | 已预检，未写入 |
| `added` | 已回读确认歌单内出现匹配的新曲目 |
| `skipped` | 目标已有相同录音。批次内重复输入另计入 `duplicate_inputs` |
| `failed` / `blocked` | 数据、权限或界面核验未通过，见 `reason` |
| `unverified` | 无法确认写入，请先用 `tracks` 查看目标，避免重复提交 |
| `not_attempted` | 本批提前停止，尚未尝试 |

批量操作可能部分成功，请逐首核对 `results`。Apple Music 的设置可能使加入歌单的歌曲同时进入资料库。Mac 原生工具还会返回 `new_in_library`，表示回读时是否观察到这项变化。服务不会修改这项偏好。

### 从资料库或订阅歌单选歌

`tracks` 的 `offset` 从 0 开始，`limit` 为 1–200。设置 `include_subscriptions=true` 后可在资料库之外搜索订阅歌单，不能同时指定 `playlist_id`。较大的云端资料库搜索需要等待多页返回。如果客户端超时，优先指定一个歌单，或不填关键词直接分页。

`edit_playlist` 使用 `tracks` 返回的歌曲 `id`。Windows 可添加 `i.` 或 `a.` 开头的歌曲，移出时请从目标歌单重新获取 `i.` 编号。若同一录音出现多次，Windows 会拒绝含该录音的移出批次。Mac 使用 16 位本地编号，每个编号每次最多移出一条。十进制的 `catalog_id` 应交给 `add_catalog_tracks`。

### 可以直接对 Codex 说

- “找一版周杰伦《晴天》的现场录音，加到通勤歌单。已有的跳过。”
- “从我订阅的歌单里找三首 Billie Eilish 的歌，先看哪些还没收藏。”
- “把夜航改名为雨夜散步，只从这个歌单移出我指定的那首歌。”
- “检查这些 Apple Music 分享链接在国区能不能用，先别加歌。”

## 隐私和限制

- Windows 通过 [Apple Music 网页版](https://music.apple.com/cn/new) 工作，不接管桌面客户端。浏览器在 `%LOCALAPPDATA%\am-cn\browser-msedge` 或 `browser-chrome` 保留登录状态。不要共享、上传或提交这些目录。服务不导出 Cookie、令牌或整份浏览器资料，不使用日常浏览器配置。
- 搜索词、歌曲编号和必要的账户请求发送给 Apple。歌单与歌曲信息会返回发起调用的 MCP 客户端。只应授权可信客户端访问本服务。
- Windows 在当前登录的 Apple Music 网页内调用 MusicKit，只对中国大陆区账户执行歌单操作。不能管理仅在电脑本地且未同步的音乐。订阅歌单、协作歌单和无编辑权限的歌单不能作为写入目标。
- Mac 的辅助功能是系统级权限，可随时撤销。撤销后仍能使用本地和订阅歌单路径。添加在线歌曲会切换「音乐」页面，要求歌单名称唯一。原生菜单识别会核对曲名、艺人、专辑及歌单，完全同名的不同发行版本可能被跳过。
- Apple 网页、MusicKit 或系统菜单变化都可能影响可用性。写入后先回读当前平台结果。其他设备的同步时间由 Apple Music 决定。

## 常见问题

- **工具没出现**　运行 `codex mcp get am-cn` 检查路径，移动目录后要重新安装。若手动配置，请检查路径和同名配置，再新开会话。
- **Windows 登录失败**　先确认该账户能在国区网页使用 Apple Music。检查网络、地区和订阅，关闭独立登录窗口后重试 `login.cmd`。单位设备的浏览器策略可能限制自动化，可按上文切换浏览器。
- **Mac 无法确认歌曲**　检查辅助功能权限、主窗口、网络和国区上架情况。若标题、专辑或艺人不一致，请换成已核实的录音。
- **批量操作中断**　先读取目标歌单，查看 `unverified` 或 `error`。只继续已确认尚未加入的曲目。
- **升级与回退**　在新目录重复安装，原有歌单无需迁移。要回退，重新注册旧目录。Windows 的独立登录资料按浏览器保留，失效后重新登录即可。
- **卸载**　执行 `codex mcp remove am-cn`，或删除手工添加的配置。关闭相应会话和独立浏览器窗口。若要清除本机保存的登录资料，只删除上述 `am-cn` 目录下对应的专用浏览器文件夹。移除服务不会删除已创建的歌单。

## 来源和许可

本项目与 Apple、OpenAI 无官方隶属关系。请勿在公开 Issue 中粘贴账户信息、完整资料库或授权凭据。

- `bridge.py` 复用 [mik-rzo/mcp-applemusic 0.10.2](https://github.com/mik-rzo/mcp-applemusic) 的 AppleScript 基础函数。网页实现参考 [epheterson/applemusic-mcp v0.26.0](https://github.com/epheterson/applemusic-mcp/releases/tag/v0.26.0) 的歌单处理思路，保留 [MIT 署名](LICENSE.upstream)。
- 独立浏览器和网页请求参考 [davenadkarni/apple-music-mcp](https://github.com/davenadkarni/apple-music-mcp/tree/db7d89fc70978fc3851b50f08336fe423b0e78bb)，保留 [MIT 署名](LICENSE.web)。浏览器控制使用 [Playwright](https://playwright.dev/python/docs/browsers)，服务使用 Python MCP SDK。
- 仓库未为其余原创部分另行授予开源许可。
