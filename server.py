#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PromptForge - 本地「命令 → 专属提示词」工作台

零第三方依赖，只用 Python 标准库。
  python server.py           启动服务
  python server.py --open    启动服务并打开独立应用窗口（首次/重复双击都安全）
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(BASE_DIR, "ui")
LEGACY_DATA = os.path.join(BASE_DIR, "data")          # 旧版把数据放在程序目录里


def _default_data_dir():
    """用户数据放系统目录，不污染代码库（可用 PROMPTFORGE_DATA 覆盖）。"""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PromptForge")


DATA_DIR = os.path.abspath(os.environ.get("PROMPTFORGE_DATA") or _default_data_dir())
PROJ_DIR = os.path.join(DATA_DIR, "projects")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
INDEX_PATH = os.path.join(DATA_DIR, "projects.json")
PORT_PATH = os.path.join(DATA_DIR, "port.txt")

APP_TAG = "promptforge"
DEFAULT_PORT = 8765
BG_SOFT_LIMIT = 7000          # 背景 md 注入上限（字符），超出则首尾保留


def migrate_legacy():
    """把旧版 data/ 里的工程与配置搬到新位置，只在目标不存在时复制，不覆盖。"""
    if not os.path.isdir(LEGACY_DATA) or os.path.abspath(LEGACY_DATA) == DATA_DIR:
        return False
    moved = False
    src_proj = os.path.join(LEGACY_DATA, "projects")
    if os.path.isdir(src_proj) and not os.path.isdir(PROJ_DIR):
        try:
            shutil.copytree(src_proj, PROJ_DIR)
            moved = True
        except Exception:
            pass
    for name in ("projects.json", "config.json"):
        src = os.path.join(LEGACY_DATA, name)
        dst = os.path.join(DATA_DIR, name)
        if os.path.isfile(src) and not os.path.exists(dst):
            try:
                shutil.copy2(src, dst)
                moved = True
            except Exception:
                pass
    return moved


os.makedirs(DATA_DIR, exist_ok=True)
migrate_legacy()
os.makedirs(PROJ_DIR, exist_ok=True)

DEFAULT_CONFIG = {
    "baseUrl": "https://api.deepseek.com/v1",
    "apiKey": "",
    "model": "deepseek-chat",
    "temperature": 0.3,
}

STYLES = {
    "tiny": {"limit": 250, "max_tokens": 420, "label": "极简"},
    "lean": {"limit": 450, "max_tokens": 720, "label": "精简"},
    "full": {"limit": 900, "max_tokens": 1400, "label": "完整"},
}

TASK_HINTS = {
    "code": "编码任务：约束段写技术栈、文件/模块位置、不能动的东西；完成标准写成能跑通、能看见的行为。",
    "design": "设计/美术任务：约束段写风格、参考物、尺寸比例、配色、禁止项；完成标准写成一眼睛就能判断的结果；不要出现代码路径和技术栈。",
    "writing": "文档/文案任务：约束段写读者、语气、篇幅、必须覆盖的要点；不要出现技术栈、文件路径、脚本名这类工程细节。",
    "ops": "流程/操作任务：做法段写清顺序和易错点；完成标准写成可核对的结果。",
    "auto": "",
}

SYSTEM_PROMPT = """你把用户的一句短命令，编译成一条可以直接交给 AI 执行的提示词。

【用户的项目背景】
{background}

【用户这次的命令】
{command}"""

USER_TEMPLATE = """把上面这句命令编译成可直接交给 AI 执行的提示词，按以下硬规则：

1. 背景只作参考，不复述。「背景」段默认不写；只有当某条信息既不属于约束、又不说 AI 就会做错时，才写 1-2 句。
2. 同一条信息全文只出现一次。路径、文件名、专有名词尤其只写一回，写在最需要它的那一段（通常是约束段）。
3. 命令里的数字、文件名、路径、版本号、时间、专有名词原样保留，一个字不改；但只留与本次任务相关的，无关的直接丢（比如写文案不需要技术栈）。
4. 不许编造背景和命令里没有的事实：具体的文件名、路径、资源名、版本号、配置项一律不许自己发明，写进「完成标准」里也不行；也不许改写状态（把「在 Blender 制作」写成「已导入」算编造）。拿不准的写进末尾「待确认」，最多 2 条，每条一行，不解释。
5. 禁止角色扮演、「确保高质量」这类空话、解释你改了什么、开场白、代码围栏。
6. 结构固定，没有内容就整段省略：
目标：一句话
背景：默认省略
约束：只写真正影响这次结果的
做法：默认省略。仅当命令含多个必须按顺序执行的步骤、顺序错会返工时写，最多 3 条，每条 30 字内
完成标准：只写本次任务特有的、一眼能验证的结果，最多 3 条；不写「无报错」「符合规范」这类谁做都适用的废话
7. 全文不超过 {limit} 字。超了先砍做法、再砍背景，绝不靠重复凑段落。宁可短，不要凑字数。
{task_hint}
直接输出提示词正文。"""


# ---------------------------------------------------------------- 存储层

def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(_read_json(CONFIG_PATH, {}) or {})
    return cfg


def public_config():
    cfg = load_config()
    return {
        "baseUrl": cfg.get("baseUrl", ""),
        "model": cfg.get("model", ""),
        "hasKey": bool(cfg.get("apiKey")),
        "keyTail": (cfg.get("apiKey") or "")[-4:] if cfg.get("apiKey") else "",
    }


def load_index():
    data = _read_json(INDEX_PATH, {"projects": []})
    if not isinstance(data, dict) or "projects" not in data:
        data = {"projects": []}
    return data


def save_index(data):
    _write_json(INDEX_PATH, data)


def project_path(pid):
    return os.path.join(PROJ_DIR, pid + ".md")


def read_project_md(pid):
    try:
        with open(project_path(pid), "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def write_project_md(pid, content):
    with open(project_path(pid), "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def find_project(pid):
    for p in load_index()["projects"]:
        if p["id"] == pid:
            return p
    return None


# ---------------------------------------------------------------- LLM 调用

def trim_background(text):
    text = (text or "").strip()
    if len(text) <= BG_SOFT_LIMIT:
        return text, False
    head = int(BG_SOFT_LIMIT * 0.72)
    tail = BG_SOFT_LIMIT - head
    return text[:head] + "\n\n…（中段已截断）…\n\n" + text[-tail:], True


def build_messages(background, command, style_key, task_type):
    style = STYLES.get(style_key, STYLES["lean"])
    bg, truncated = trim_background(background)
    system = SYSTEM_PROMPT.format(background=bg or "（未填写）", command=command)
    hint = TASK_HINTS.get(task_type, "")
    user = USER_TEMPLATE.format(limit=style["limit"], task_hint=("\n" + hint) if hint else "")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ], style, truncated


def call_llm(messages, max_tokens):
    cfg = load_config()
    if not cfg.get("apiKey"):
        raise ValueError("还没有配置 API Key。点右上角「设置」填入后再试。")
    base = (cfg.get("baseUrl") or "").rstrip("/")
    if not base:
        raise ValueError("还没有配置 API 地址（Base URL）。")
    url = base + "/chat/completions"
    payload = {
        "model": cfg.get("model") or "deepseek-chat",
        "messages": messages,
        "temperature": float(cfg.get("temperature", 0.3)),
        "max_tokens": max_tokens,
        "stream": False,
    }
    req = Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["apiKey"],
            "User-Agent": "PromptForge/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass
        raise ValueError("接口返回 %s：%s" % (e.code, detail or e.reason))
    except URLError as e:
        raise ValueError("连不上接口：%s（检查地址和网络）" % getattr(e, "reason", e))

    try:
        data = json.loads(raw)
    except Exception:
        raise ValueError("接口返回的不是 JSON：" + raw[:200])

    if "error" in data and data.get("error"):
        err = data["error"]
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise ValueError("接口报错：" + str(msg))

    choices = data.get("choices") or []
    if not choices:
        raise ValueError("接口没有返回内容：" + raw[:200])
    content = (choices[0].get("message") or {}).get("content") or ""
    content = clean_output(content)
    usage = data.get("usage") or {}
    return content, usage


def clean_output(text):
    text = (text or "").strip()
    # 去掉模型偶尔包上的代码围栏
    text = re.sub(r"^```[a-zA-Z]*\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    # 去掉"以下是优化后的提示词："这类开场白
    text = re.sub(r"^(以下是|下面是)[^\n]*[:：]\s*\n+", "", text)
    # 去掉行尾多余空格（markdown 硬换行痕迹）
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


# ---------------------------------------------------------------- 窗口启动

def _port_alive(port, timeout=0.35):
    try:
        with urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return data.get("app") == APP_TAG
    except Exception:
        return False


def _browser_exe():
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def open_app_window(port):
    url = "http://127.0.0.1:%d/" % port
    exe = _browser_exe()
    if exe:
        profile = os.path.join(DATA_DIR, "browser-profile")
        os.makedirs(profile, exist_ok=True)
        try:
            subprocess.Popen(
                [
                    exe,
                    "--app=" + url,
                    "--user-data-dir=" + profile,
                    "--window-size=1460,950",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-features=Translate",
                ],
                close_fds=True,
            )
            return True
        except Exception:
            pass
    try:
        import webbrowser

        webbrowser.open(url)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- HTTP 层

class Handler(BaseHTTPRequestHandler):
    server_version = "PromptForge/1.0"

    def log_message(self, fmt, *args):
        pass

    # -- helpers
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def _ok(self, data=None):
        self._send(200, {"ok": True, "data": data})

    def _err(self, msg, code=400):
        self._send(code, {"ok": False, "error": str(msg)})

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    # -- routes
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            self._log_open()
            return self._serve_file(os.path.join(UI_DIR, "index.html"), "text/html; charset=utf-8")

        if path == "/api/ping":
            return self._send(200, {"app": APP_TAG, "version": "1.0"})

        if path == "/api/init":
            idx = load_index()
            projects = sorted(idx["projects"], key=lambda p: p.get("updated", 0), reverse=True)
            return self._ok({"projects": projects, "settings": public_config(), "styles": STYLES})

        if path == "/api/projects/content":
            pid = (qs.get("id") or [""])[0]
            p = find_project(pid)
            if not p:
                return self._err("工程不存在", 404)
            return self._ok({"project": p, "content": read_project_md(pid)})

        return self._err("Not Found", 404)

    def do_POST(self):
        path = urlparse(self.path).path

        if path == "/api/projects/new":
            body = self._body()
            name = (body.get("name") or "").strip() or "未命名工程"
            pid = uuid.uuid4().hex[:10]
            now = time.time()
            item = {"id": pid, "name": name, "created": now, "updated": now}
            idx = load_index()
            idx["projects"].append(item)
            save_index(idx)
            write_project_md(pid, body.get("content") or "")
            return self._ok({"project": item, "content": body.get("content") or ""})

        if path == "/api/projects/save":
            body = self._body()
            pid = body.get("id") or ""
            p = find_project(pid)
            if not p:
                return self._err("工程不存在", 404)
            idx = load_index()
            for item in idx["projects"]:
                if item["id"] == pid:
                    if (body.get("name") or "").strip():
                        item["name"] = body["name"].strip()
                    item["updated"] = time.time()
            save_index(idx)
            write_project_md(pid, body.get("content") or "")
            return self._ok({"saved": True, "updated": time.time()})

        if path == "/api/projects/delete":
            body = self._body()
            pid = body.get("id") or ""
            idx = load_index()
            idx["projects"] = [p for p in idx["projects"] if p["id"] != pid]
            save_index(idx)
            try:
                os.remove(project_path(pid))
            except Exception:
                pass
            return self._ok({"deleted": True})

        if path == "/api/settings":
            body = self._body()
            cfg = load_config()
            for k in ("baseUrl", "model"):
                if k in body and body[k] is not None:
                    cfg[k] = str(body[k]).strip()
            if body.get("apiKey"):
                cfg["apiKey"] = str(body["apiKey"]).strip()
            if body.get("clearKey"):
                cfg["apiKey"] = ""
            _write_json(CONFIG_PATH, cfg)
            return self._ok(public_config())

        if path == "/api/test":
            try:
                content, usage = call_llm(
                    [
                        {"role": "system", "content": "只回复两个字：可用"},
                        {"role": "user", "content": "ping"},
                    ],
                    max_tokens=20,
                )
                return self._ok({"reply": content, "usage": usage})
            except Exception as e:
                return self._err(e)

        if path == "/api/convert":
            body = self._body()
            command = (body.get("command") or "").strip()
            if not command:
                return self._err("先输入一句命令")
            pid = body.get("projectId") or ""
            bg = read_project_md(pid) if pid else (body.get("background") or "")
            if not bg.strip():
                bg = body.get("background") or ""
            style = body.get("style") or "lean"
            task_type = body.get("taskType") or "auto"
            messages, style_cfg, truncated = build_messages(bg, command, style, task_type)
            t0 = time.time()
            try:
                content, usage = call_llm(messages, style_cfg["max_tokens"])
            except Exception as e:
                return self._err(e)
            return self._ok(
                {
                    "prompt": content,
                    "usage": usage,
                    "elapsed": round(time.time() - t0, 2),
                    "truncated": truncated,
                }
            )

        return self._err("Not Found", 404)

    def _log_open(self):
        """记录窗口打开时间，便于排查"双击没反应"。"""
        try:
            p = os.path.join(DATA_DIR, "access.log")
            if os.path.exists(p) and os.path.getsize(p) > 200_000:
                os.remove(p)
            with open(p, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " open ui\n")
        except Exception:
            pass

    def _serve_file(self, path, ctype):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            return self._err("文件缺失: " + os.path.basename(path), 404)
        self._send(200, data, ctype)


def pick_port(start):
    for port in range(start, start + 30):
        if _port_alive(port):
            return port, True
        import socket

        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return port, False
        except OSError:
            s.close()
            continue
    return start, False


def main():
    want_open = "--open" in sys.argv

    port, running = pick_port(DEFAULT_PORT)
    if running:
        if want_open:
            open_app_window(port)
        return

    try:
        with open(PORT_PATH, "w", encoding="utf-8") as f:
            f.write(str(port))
    except Exception:
        pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    if want_open:
        threading.Thread(target=lambda: (time.sleep(0.7), open_app_window(port)), daemon=True).start()
    print("PromptForge 已启动: http://127.0.0.1:%d" % port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    main()
