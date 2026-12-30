# 维护与交接

## AM-01 · 2026-12-30 · Codex

基线为本地 v0.2.0，首次公开发布使用 main。目标为在 Mac 上通过 stdio 管理国区歌单，提供安装包、权限说明和可复现的离线验证。不得自动播放、删除资料库原曲或在验证失败时重复写入。

## ADR-01 · 2026-12-30 · 已采用

保留 AppleScript 与 JXA 读写本地曲目，扩展曲库时用国区网页元数据及 Swift 辅助功能菜单。相比开发者接口，无需配置密钥，但依赖网页结构与系统语言。可撤销辅助功能授权，保留本地功能。服务入口 server.py，脚本桥接见 bridge.py 和 read.js，目录解析见 catalog.py，提交与回读见 online.py 和 PlaylistMenu.swift。

## ADR-02 · 2026-12-30 · 已采用

AM-01 在 macOS 27 的批量写入中出现列表变化错误。分次读取多列时长度不一致。遇到明确的变化提示仅重读，其他错误直接返回。回退可恢复 v0.2.0 的单次读取。复现及验收见 tests/test_sync.py。

## AM-01 验收

在项目内执行 bash install.sh --check，检查 Swift 编译、离线测试和 stdio 握手。再运行 gitleaks dir . --redact，人工检查提交和解压后的发布包。不得上传虚拟环境、私有测试快照或预编译的本机调试文件。功能变更补回归测试。发行前核对下载链接、标签和校验和。

## AM-01 历史快照 · 2026-12-30

AM-01 已完成源码整理。main 首次导入 v0.2.1，版本以 pyproject.toml 为准。Apple 芯片 Mac 上通过 16 项离线测试与七工具握手。v0.2.0 曾在实机完成国区加歌，重试逻辑用模拟同步错误验证。Intel 未测。发布状态以 GitHub Releases 为准。后续若界面变化，先在非私人测试歌单验证菜单识别。

## AM-02 · 2026-12-30 · Codex · Windows 版

从 main 的 92ac80b 接手 Windows 版。范围包括国区目录、七个工具、Windows 安装验证与双平台发布。依赖可用的登录途径和 Windows 执行环境。验收区分真实网页、模拟账户和已登录实机。保留 Mac 原生路径。

### ADR-03 · 2026-12-30 · 已采用

Windows 没有 AppleScript。官方开发者接口需要额外凭据，客户端 UI 自动化依赖语言和控件版本。采用 Playwright 独立浏览器目录，在 Apple Music 国区网页内调用当前登录账户的 MusicKit。参考 davenadkarni/apple-music-mcp（db7d89f）和 epheterson/applemusic-mcp（v0.26.0）的分页、歌单关系编号及回读处理，保留 MIT 署名。不复用凭据提取或浏览器状态导出。网页版接口可能变动，写入有疑问时只读核对，不自动重发。可注销浏览器登录并移除 MCP 注册，Mac 继续走原生路径。

AM-02 复现记录：Windows x64 Python 3.12 在 Wine 中执行旧版 import server，因缺少 fcntl 在启动阶段失败。Windows 需独立文件锁。同时原始目录客户端依赖 /usr/sbin/scutil 和 /usr/bin/curl，不能沿用这两个绝对路径。验收需覆盖两个平台。

AM-02 真实网页验证中，空歌单写入后同一分页地址短时仍返回 404，另一个分页长度已能看到新增歌曲。测试脚本重复提交使临时歌单出现重复录音。修正方向为关闭网页 HTTP 缓存、交叉核对歌单关系与分页、只读重试，验证条件为首次添加后再发同一列表全部跳过。仅测试临时歌单，原歌单不得改动。

### 代码与验收条件

`server.py` 提供统一的 7 个 stdio 工具。`catalog.py` 只查国区公开元数据。Mac 走 ADR-01 的原生路径。Windows 使用 `webplayer.py` 启动隔离的 Playwright 浏览器，校验中国大陆区，限制 MusicKit 请求范围并返回必要字段。`cloud.py` 负责分页、曲目匹配、限定歌单权限和写入核验。网页会话按操作打开，Windows 通过 `msvcrt` 锁避免不同进程共用浏览器资料。批量并发仅用于 GET 请求。

验收要求为两端均能启动并列出同一套工具，Windows 在没有登录时能查国区公开曲库并阻止账户访问。授权后只在专用临时歌单验证新建、改名、预检、实际加入、重复跳过、按歌曲 ID 添加和移出，完成后核对清理。不可在公开报告中记录个人曲目、账号标识或登录状态文件。

### AM-02 验证记录

- Windows x64 版 Python 3.12、uv 0.12.3 及 Codex CLI 0.179.0 在 Wine 中完成安装、注册、中文和空格路径回读、7 个工具握手、未登录提示和真实国区搜索。uv 在 Wine 中报文件解锁警告 `os error 33`，命令退出码为 0，依赖、驱动和注册结果检查通过。环境使用已缓存的 Windows 依赖。
- Mac Chrome 独立资料目录下以真实国区账户运行网页路径。7 个工具通过。首次加入和再次跳过同一批歌曲均已回读确认。跨订阅读取、从订阅歌单添加未收藏曲目、从资料库添加、移出及目标歌单改名均已验证。订阅曲目可返回 `a.` 开头的编号，已按目录编号核验并合并重复录音。Mac 原生同步短时落后于云端，等双方曲目一致后清理临时歌单，已核对两端并清除本次临时浏览器目录。
- 42 项离线测试在 Apple 芯片 Mac 和 Windows x64 解释器下通过。Mac 使用 `bash install.sh --check` 编译 Swift，无需 Playwright。原先并行验收时离线锁测试与真实会话竞争，已用临时文件隔离测试，仍覆盖抢锁失败和释放后重入。

### 维护与发布步骤

1. 开工时读 `AGENTS.md`、本文件最新快照和 `README.md`。核对跟踪分支、差异、版本及上游。功能变化更新任务、测试与 `CHANGELOG.md`，保留历史决策。
2. 使用 Python 3.12。Mac 运行 `bash install.sh --check`，Windows 运行 `.\install.cmd --check`。单独回归可在对应虚拟环境中执行 `python -B -m unittest discover -s tests` 和 `python -B check_server.py`。运行 `uvx ruff check .` 与 `git diff --check`。真实写入只在获得授权后进行。
3. 检查待提交文件、作者邮箱、目录和全部待推送提交。对干净的暂存区导出目录运行 `gitleaks dir <目录> --redact`，提交后运行 `gitleaks git . --redact`。不得发布来自个人资料库的快照、会话、缓存或本机配置。
4. 从仓库根目录执行 `python tools/package.py <新建输出目录>`。脚本读取当前 HEAD，按固定文件列表生成两份安装包，Windows 脚本使用 CRLF。核对包内文件及元数据，解压后再进行扫描、安装和握手。打包脚本保留在源码仓库，用户安装不需要 Git。
5. 确认远端分支后推送，校验提交号。使用 `v版本号` 标签、完整中文更新日志和两个实测附件发布。GitHub 下载文件名使用 `am-cn-v版本号-windows.zip` 和 `am-cn-v版本号-macos.zip`，附件显示名使用与本地一致的中文文件名。回读正式版、标签、About、README，下载并比对两个附件的 SHA-256。

### 交接快照 · 2026-12-30

AM-02 的开发及现有环境验证完成。main 基线 `92ac80b`，v0.3.0 本轮统一提交 Windows 网页后端、原生兼容改动、双平台安装与打包、测试及文档。发行状态以 [GitHub Releases](https://github.com/kinkuaien/am-cn/releases) 的对应标签和两个附件为准。

优先补验原生 Windows 11 x64 的首次联网安装和 Edge、Chrome 登录。用普通用户身份解压到含中文和空格的目录，执行 `install.cmd`、`login.cmd`，新开会话按上述验收条件检查。当前没有完成 Windows 实机的账户写入验证。Windows ARM64、Intel Mac 和企业浏览器策略未验证。遇到网页结构变化，先复查只读结果，再在授权的临时歌单测试。

## AM-03 · 2026-12-30 · Codex · 原生 Windows 验证中

基线为 main 的 0626257 和已发布 v0.3.0。目标是在 GitHub 托管的原生 Windows x64 机器上验证公开安装包及标准安装流程。验收需覆盖安装包 SHA-256、中文及空格路径、依赖安装、离线测试、独立配置中的 Codex 注册、七个工具握手、未登录拒绝、国区公开搜索、Edge 与 Chrome 的启动和隔离。全程不使用私人 Apple 账户，不上传浏览器资料。仅验证和文档变更沿用原版本和标签。
