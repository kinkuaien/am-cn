# 国区音乐 MCP v0.2.1

用自然语言给 Mac 上的 Apple Music 建歌单。搜索中国大陆曲库，挑选具体录音版本，把还没收藏的歌直接加到播放列表。

> 新建「雨夜散步」，从国区挑 12 首轻爵士，排除我资料库里已有的歌曲。先列候选，等我选好再添加。

[下载 macOS 安装包](https://github.com/kinkuaien/am-cn/releases/download/v0.2.1/am-cn-v0.2.1-macos.zip) · [工具说明](#操作方法) · [更新日志](CHANGELOG.md) · [参与维护](CONTRIBUTING.md)

这是独立的本地 stdio MCP 服务，适用于 Codex 和其他支持 stdio 的 MCP 客户端。无需 Apple 开发者密钥。只查国区目录时无需操作「音乐」界面。写入在线曲目需要当前 Mac 已登录可用的国区 Apple Music 订阅账户。

## 快速安装

需要 Mac、[uv](https://docs.astral.sh/uv/getting-started/installation/)、Xcode 命令行工具和使用中的 MCP 客户端。安装包包含脚本、源码和依赖锁文件，首次安装会联网获取 Python 3.12 及依赖，在本机编译 Swift 助手。已在 Apple 芯片 Mac 上验证，Intel Mac 未实测。

1. 下载并解压，将整个文件夹移到要长期保留的位置。在该文件夹中打开终端。
2. 如未安装命令行工具，先执行 `xcode-select --install`。使用 Homebrew 的用户可执行 `brew install uv`。
3. Codex 用户确认命令行可以运行 `codex`，然后执行下方命令。安装会注册或更新名为 `am-cn` 的服务。

```sh
bash install.sh
```

重新打开 Codex 会话，试着问「用 am-cn 列出我的播放列表，不做修改」。首次访问时允许宿主自动化控制「音乐」。在线添加还需在「系统设置 → 隐私与安全性 → 辅助功能」允许实际运行服务的宿主。

### 其他客户端

执行 `bash install.sh --check` 只准备环境并验证服务，不注册 Codex。将以下示例中的两个路径改为解压目录的绝对路径。

```json
{
  "mcpServers": {
    "am-cn": {
      "command": "/absolute/path/am-cn/.venv/bin/python",
      "args": ["-B", "/absolute/path/am-cn/server.py"]
    }
  }
}
```

## 七个工具

| 工具 | 用途 |
| --- | --- |
| list_playlists | 获取歌单名称、本地编号和普通列表标记 |
| tracks | 在资料库、指定歌单或已订阅歌单中分页找歌 |
| search_cn | 搜索国区曲目，返回艺人、歌曲编号和链接 |
| new_playlist | 创建空白歌单 |
| rename_playlist | 按本地编号改名 |
| edit_playlist | 按本地歌曲编号添加或移出，每批最多 25 首 |
| add_catalog_tracks | 预检或添加在线歌曲，每批最多 5 首 |

需要排除资料库已有歌曲时，请让客户端先用 tracks 分页比较。添加工具自身会检查目标歌单，跨歌单选曲由客户端完成。没有删除整个歌单或删除资料库原曲的工具。

## 在 Codex 中使用

安装或升级后重新打开 Codex 会话。保持 Mac 已解锁、「音乐」主窗口打开并登录国区 Apple Music 订阅账户。添加在线歌曲时请暂时不要切换「音乐」页面。

- “把周杰伦《晴天》的现场版加到我的通勤歌单，已经有的就跳过。”
- “新建一个名叫夜航的歌单，从国区挑十首爵士乐，资料库外的也可以。添加后告诉我哪些成功了。”
- “先检查这几个 Apple Music 分享链接是否能在国区找到，暂时不要添加。”
- “在我订阅的歌单里找 Billie Eilish 的歌曲，选三首添加到通勤歌单。”

## 操作方法

1. 用 `list_playlists` 获取目标歌单的 16 位本地 ID，或用 `new_playlist` 新建歌单。重名时可用 `rename_playlist` 先改名。
2. 用 `search_cn` 搜索曲名和艺人，选对录音室版、现场版或重制版。也可以直接提供国区单曲分享链接。
3. 用 `add_catalog_tracks` 添加在线歌曲。每批 1–5 首，按输入顺序处理。下面的示例只做预检，请将示例歌单 ID 换为真实 ID。

```json
{
  "playlist_id": "0123456789ABCDEF",
  "catalog_ids": ["1485220317", "https://music.apple.com/cn/song/1546060212"],
  "dry_run": true
}
```

预检核对国区歌曲数据、权限和重复项，不操作添加菜单，不能保证实际写入成功。去掉 `dry_run` 或设为 `false` 才写入。分享链接支持 `/cn/song/…` 及带 `?i=歌曲编号` 的 `/cn/album/…`。服务只使用解析出的歌曲编号，不访问用户提供的任意网址。

| 逐首结果 | 含义 |
| --- | --- |
| planned | 已预检，未写入 |
| added | 已点击目标菜单，延时回读确认歌单内出现匹配的新曲目 |
| skipped | 歌单已有相同曲名、艺人和专辑。单批内重复输入另计入 duplicate_inputs |
| failed / blocked | 数据、权限或界面核验失败，见 reason |
| unverified | 操作后无法确认，请先用 tracks 查看歌单，避免盲目重试 |
| not_attempted | 本批提前停止，该项尚未尝试 |

批量编辑不保证全部成功。请按 `results` 逐首核对。系统可能根据「音乐」偏好同时将播放列表歌曲加入资料库。`new_in_library` 记录本次回读时是否观察到这种变化。服务不会擅自修改系统偏好或删除资料库原曲。

## 本地与订阅歌单

`tracks` 支持关键词、歌单 ID、分页偏移量和每页 1–200 首。设 `include_subscriptions=true` 可将订阅歌单中未单独收藏的曲目纳入全局搜索。把结果的 16 位歌曲 ID 交给 `edit_playlist`，每批可添加或移出 1–25 首。此路径不使用辅助功能。请勿将十进制在线目录 ID 当作本地 ID。每次移出仅针对歌单内的一次出现。

## 权限和限制

- 服务通过 macOS 自动化读取「音乐」，通过辅助功能操作歌曲菜单。首次使用需在「系统设置 → 隐私与安全性」中允许实际运行 MCP 的宿主。辅助功能是系统级权限，可随时撤销。撤销后仍可使用本地和订阅歌单路径。
- 在线添加通过「音乐」原生菜单执行，无需开发者密钥，不读取浏览器 Cookie 或账户登录令牌。搜索词和歌曲编号发送至 Apple，工具结果返回调用方。辅助程序只操作「音乐」，不模拟键盘和鼠标，不使用剪贴板。
- 目标必须是名称唯一、本人可编辑的普通歌单。在线添加会切换「音乐」的显示页面，不主动播放歌曲。曲名、艺人、专辑或目标不确定时停止。目录与本地曲目的判重依赖三项元数据，完全同名的不同发行版本可能被跳过。
- 国区网页和 macOS 界面变化可能影响识别。若出现权限提示，请核对宿主权限、主窗口、网络及地区。跨设备同步由「音乐」的同步资料库设置决定，工具仅验证当前 Mac 的结果。

## 常见问题

- **找不到工具**　执行 `codex mcp get am-cn` 核对路径。移动文件夹后请在新位置重新安装。
- **无法确认歌曲**　检查主窗口是否处于普通模式、网络和国区上架状态。若页面展示的专辑或艺人不一致，请改用其他已核实的发行版。
- **批量添加中途停止**　先查看目标歌单。只继续尚未加入的曲目，避免同步延迟导致重复。
- **升级与卸载**　在新版目录运行安装命令。需要回退时在旧目录重新注册。执行 `codex mcp remove am-cn` 注销服务，不影响已经建好的歌单。

## 授权与声明

本项目与 Apple、OpenAI 无官方隶属关系。上游代码按 [原 MIT 许可](LICENSE.upstream) 保留署名。仓库未为其余原创部分另行授予开源许可。请勿在公开 Issue 中粘贴账户信息、完整资料库或授权凭据。

## 来源

`bridge.py` 复用 [mik-rzo/mcp-applemusic 0.10.2](https://github.com/mik-rzo/mcp-applemusic) 的 AppleScript 基础函数，保留 MIT 授权于 LICENSE.upstream。服务使用 Python MCP SDK，通过 uv.lock 锁定依赖。国区目录解析和原生菜单操作见 catalog.py、online.py 和 PlaylistMenu.swift。
