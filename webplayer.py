"""Isolated browser for the Apple Music web player. No exported login state."""

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from cloud import Library, RequestError

HOME = "https://music.apple.com/cn/new"
LOGIN = "请先运行 login.cmd，在独立浏览器中完成国区 Apple Music 登录"
READY = """() => {
    try {
        return location.origin === 'https://music.apple.com'
            && !!window.MusicKit?.getInstance()?.isAuthorized;
    } catch { return false; }
}"""

# Narrow transport: only an allowlisted MusicKit operation, never caller-supplied code.
# Project only the metadata used by our seven tools. No raw page state or headers.
REQUEST = """async ({method, path, body}) => {
  if (location.origin !== 'https://music.apple.com') return {status:401};
  const instance = window.MusicKit?.getInstance();
  if (!instance?.isAuthorized) return {status:401};
  const run = async () => {
    try {
      const api = instance.api;
      const response = method === 'get' ? await api.get(path, {cache:'no-store'})
        : body == null ? await api[method](path)
        : await api[method](path, {body: JSON.stringify(body)});
      const payload = response?.json ?? response;
      let items = payload?.data ?? response?.data;
      let meta = payload;
      if (path.endsWith('?include=tracks')) {
        const owner = items?.[0];
        meta = owner && path === '/v1/me/library/playlists/' + owner.id + '?include=tracks'
          ? owner.relationships?.tracks : null;
        items = meta?.data;
      }
      const data = Array.isArray(items) ? items.map(item => {
        const a = item.attributes ?? {}, p = a.playParams ?? {};
        return {id:item.id, type:item.type, name:a.name, artist:a.artistName,
          album:a.albumName, canEdit:a.canEdit, collaboration:a.hasCollaboration,
          catalog_id:p.catalogId, global_id:p.globalId, isPublic:a.isPublic};
      }) : null;
      return {status:response?.status ?? 200, data,
        next:!!meta?.next, total:meta?.meta?.total};
    } catch (e) {
      return {status: Number(e?.response?.status ?? e?.status ??
        e?.errors?.[0]?.status ?? 0)};
    }
  };
  return Promise.race([run(),new Promise(done => setTimeout(()=>done({status:0}),15000))]);
}"""
PL = r"/v1/me/library/playlists"
PID = r"p\.[A-Za-z0-9_-]{1,128}"
TRACKS = PL + "/" + PID + "/tracks"
ROUTES = {
    "get": rf"(?:/v1/me/storefront|(?:{PL}(?:/{PID}(?:/tracks)?)?|/v1/me/library/songs)(?:\?(?:limit=\d+&offset=\d+|include=tracks|ids=[A-Za-z0-9.,_-]+))?|/v1/catalog/cn/songs\?ids=[0-9,]+)",
    "post": rf"(?:{PL}|{TRACKS})",
    "patch": PL + "/" + PID,
    "delete": TRACKS + r"\?ids%5Blibrary-songs%5D=i\.[A-Za-z0-9_-]{1,128}&mode=all",
}


class MusicKit:
    def __init__(self, page):
        self.page = page

    def __call__(self, method, path, body=None):
        if method not in ROUTES or not re.fullmatch(ROUTES[method], path):
            raise ValueError("拒绝未声明的 Apple Music 操作")
        result = self.send([{"method": method, "path": path, "body": body}])
        return self.checked(method, result[0])

    def read_pages(self, paths):
        if not 1 <= len(paths) <= 4 or any(
            not re.fullmatch(ROUTES["get"], p) for p in paths
        ):
            raise ValueError("批量读取的路径或页数无效")
        return [
            self.checked("get", r)
            for r in self.send([{"method": "get", "path": p} for p in paths])
        ]

    def send(self, requests):
        from playwright.sync_api import Error

        script = "requests => Promise.all(requests.map(" + REQUEST + "))"
        try:
            return self.page.evaluate(script, requests)
        except Error:
            raise RequestError(0) from None

    @staticmethod
    def checked(method, obj):
        status = obj.get("status") if isinstance(obj, dict) else None
        if not isinstance(status, int):
            raise RequestError(0)
        if not 200 <= status < 300:
            raise RequestError(status)
        if method == "get" and not isinstance(obj.get("data"), list):
            raise RequestError(0)
        return obj


def channel():
    explicit = os.environ.get("AM_CN_BROWSER")
    if explicit:
        if explicit not in ("chrome", "msedge"):
            raise RuntimeError("AM_CN_BROWSER 仅支持 msedge 或 chrome")
        return explicit
    if sys.platform == "win32":
        roots = [
            Path(os.environ[k])
            for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
            if k in os.environ
        ]
        roots.extend(
            Path(os.getenv("SYSTEMDRIVE", "C:") + "/") / d
            for d in ("Program Files", "Program Files (x86)")
        )
        if any(
            (root / "Microsoft/Edge/Application/msedge.exe").is_file() for root in roots
        ):
            return "msedge"
        if not any(
            (root / "Google/Chrome/Application/chrome.exe").is_file() for root in roots
        ):
            return "msedge"
    return "chrome"


def storage():
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else Path.home() / "AppData" / "Local"
    else:
        base = Path.home() / "Library/Application Support"
    return base / "am-cn"


def profile(browser):
    return storage() / ("browser-" + browser)


def require_cn(api):
    regions = api("get", "/v1/me/storefront")["data"]
    if len(regions) != 1 or regions[0].get("id") != "cn":
        raise RuntimeError("当前 Apple Music 账户不是中国大陆区，未执行操作")


@contextmanager
def session(interactive=False):
    try:
        from playwright.sync_api import Error, TimeoutError, sync_playwright
    except ImportError:
        raise RuntimeError("缺少 Playwright，请重新运行 install.cmd") from None
    browser = channel()
    directory = profile(browser)
    if not interactive and not directory.exists():
        raise RuntimeError(LOGIN)
    try:
        with sync_playwright() as runner:
            ctx = runner.chromium.launch_persistent_context(
                str(directory),
                channel=browser,
                headless=not interactive,
                locale="zh-CN",
                no_viewport=True,
                chromium_sandbox=True,
                timeout=15000,
            )
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                # Playwright routing disables the browser HTTP cache. Never log headers.
                page.route("**/v1/me/library/**", lambda route: route.continue_())
                page.goto(HOME, wait_until="domcontentloaded", timeout=20000)
                try:
                    page.wait_for_function(
                        READY, timeout=600000 if interactive else 12000
                    )
                except TimeoutError:
                    raise RuntimeError(LOGIN) from None
                api = MusicKit(page)
                require_cn(api)
                yield Library(api)
            finally:
                ctx.close()
    except TimeoutError:
        raise RuntimeError(
            "加载国区网页超时，请检查网络。若正在写入，请先回读歌单"
        ) from None
    except Error:
        raise RuntimeError(
            f"无法使用 {browser}，请检查安装、网络和独立登录窗口是否已关闭"
        ) from None


def invoke(operation, **args):
    def call():
        with session() as library:
            return getattr(library, operation)(**args)

    # Sync Playwright must run outside the asyncio loop used by FastMCP.
    with ThreadPoolExecutor(max_workers=1) as worker:
        return worker.submit(call).result()


if __name__ == "__main__":
    if sys.argv[1:] not in (["login"], ["check"]):
        raise SystemExit("usage: webplayer.py login | check")
    interactive = sys.argv[1] == "login"
    if interactive:
        print(
            "请在新窗口登录国区 Apple Music。仅在 Apple 页面输入验证码。验证成功后窗口会自动关闭。",
            flush=True,
        )
    try:
        with session(interactive) as library:
            library.list_playlists()
            print("登录有效，已验证中国大陆区及云端歌单读取。", flush=True)
            if interactive:
                import time

                time.sleep(3)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
