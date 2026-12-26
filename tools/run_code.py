"""把笔记里的 Python 代码实跑一遍。不需要 API key：模型是 tools/fake_llm.py 假扮的。

要用一个装好了第三方包的环境来运行（包的清单是 code/requirements.txt）：

    <虚拟环境>\\Scripts\\python -X utf8 tools/run_code.py              # 全部
    <虚拟环境>\\Scripts\\python -X utf8 tools/run_code.py --only 3.4   # 只跑某一篇或某一阶段
    <虚拟环境>\\Scripts\\python -X utf8 tools/run_code.py --keep       # 跑完保留工作目录，方便看输出

做两件事：
1. 每个 Python 代码块当脚本跑一遍，核对退出码和关键的输出。需要前面的代码、输入文件、
   正在运行的服务的块，在下面的 SPECS 里写了怎么跑。
2. 运行 tools/scenarios.py：用事先安排好的模型回答，核对 Agent 这类代码的每一条分支。

它证明的是：代码配上当前版本的 SDK 能跑通，分支的逻辑是对的。
它证明不了：真实平台的模型名、接口地址、计费字段对不对。那要用真的 key 跑一次。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

import fake_llm
import notes

LONG = "我想去云南玩七天，预算一万，喜欢自然风光，不喜欢人多的地方。" * 12     # 够长，能触发 4.2 的压缩


def png() -> bytes:
    """一张 1×1 的 PNG。假模型不看图，只要文件在。"""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + chunk(b"IEND", b""))


RECEIPT = ('好的，提取结果如下：\n```json\n{"merchant": "示例便利店", "date": "2026-12-20", "total": 23.5, '
           '"items": ["矿泉水", "面包"], "unreadable_fields": []}\n```')

# 需要特殊处理的代码块。键是“存成的文件名”，或者“篇号#这一篇里第几个 Python 块”。
#   after   先接上同一篇里前面的哪几个块（这一块用到了它们定义的名字）
#   stdin   喂给标准输入的内容        argv    命令行参数
#   files   运行之前要准备的文件       script  事先安排好的模型回答（见 fake_llm.set_script）
#   expect  输出里必须出现的文字       code    预期的退出码（默认 0）
#   skip    不在这里跑的原因（在别处测）
SPECS: dict[str, dict] = {
    "0.2#3": {"expect": ["登录失败", "validation error"]},
    "0.2#6": {"expect": ["问题三 的回答"]},
    "0.2#10": {"expect": ["[1, 2, 3]"]},
    "hello.py": {"expect": ["stop", "prompt_tokens"]},
    "stream.py": {"expect": ["CompletionUsage"]},
    "1.1#1": {"expect": ["个输入 token"]},
    "1.1#4": {"expect": ["T=0.5 [0.88 0.1  0.02 0.  ]", "T=1.0 top_p=0.8 {'好': 753, '不错': 247, '热': 0, '糟': 0}"]},
    "1.2#1": {"expect": ["(4, 8)"]},
    "1.3#1": {"expect": ["1.151", "3.16"]},
    "1.3#2": {"expect": ["0.39"]},
    "1.4#1": {"expect": ["(4, 1024)"]},
    "1.5#2": {"after": [1], "expect": ["【不加约束】", "【允许说不知道】"]},
    "1.5#3": {"after": [1], "expect": ["退款多久到账？ ->", "换货的运费谁承担？ ->"]},
    "1.6#1": {"expect": ["2088", "5520", "25200"]},
    "2.1#1": {"stdin": "你好\n再说一遍\n\n", "expect": ["助手：", "[输入 "]},
    "2.1#3": {"expect": ["物流很快，包装也好", "超出预期！"]},
    "2.1#5": {"skip": "要先启动 server.py，在 server_21 这一项里测"},
    "2.3#2": {"after": [1], "expect": ['"category": "漏水"', '"urgency": "高"']},
    "2.3#3": {"after": [1, 2], "expect": ["category='漏水'"]},
    "2.4#1": {"expect": ["[工具] get_order(", "没有找到订单 12345"]},
    "2.5#2": {"files": {"screenshot.png": png()}, "expect": ["这是什么应用的界面"]},
    "2.5#3": {"files": {"receipt.jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"},
              "script": [{"content": RECEIPT}], "expect": ['"merchant": "示例便利店"', '"total": 23.5']},
    "rag_min.py": {"expect": ["共 9 个片段", "问： 电脑坏了找谁？"]},
    "chunking.py": {"expect": ["200", "189", "137"]},
    "3.3#1": {"expect": ["nprobe=100  recall@10=1.00"]},
    "store.py": {"expect": ["库里有 9 个片段", "只在“3 报销”这一章里找"]},
    "hybrid.py": {"expect": ["融合", "重排 "]},
    "3.4#3": {"expect": ["电脑开不了机怎么办"]},
    "eval_retrieval.py": {"expect": ["Hit@1", "Hit@5", "MRR"]},
    "3.5#2": {"expect": ["忠实的回答：", "夹带了编造的内容："]},
    "agentic_rag.py": {"expect": ["[检索]", "问： 公司有食堂吗？"]},
    "agent_demo.py": {"expect": ["--- 运行记录 ---"]},
    "compact.py": {"stdin": "\n".join([LONG] * 5) + "\n\n", "expect": ["[压缩]", "条旧消息"]},
    "4.2#2": {"expect": ['"fact"']},
    "mcp_agent.py": {"expect": ["发现的工具： ['get_order', 'get_logistics']", "[MCP] get_order("]},
    "4.4#1": {"expect": ["[类别]", "[检查]"]},
    "4.4#2": {"expect": ["== 安全 ==", "== 性能 ==", "== 规范 =="]},
    "4.4#3": {"expect": ["[子 Agent]", "主 Agent 自己用了"]},
    "4.5#1": {"expect": ["Tool Calls", "get_order"]},
    "4.5#2": {"after": [1], "expect": ["调用模型的次数： 2"]},
    "reliable.py": {"expect": ["R0002", "2 次"]},
    "inject_demo.py": {"expect": ["--- Agent 调用了哪些工具 ---"]},
    "4.6#4": {"skip": "是替换 inject_demo.py 里一段代码的补丁，在 scenarios.py 里测"},
    "evals.py": {"argv": ["3"], "expect": ["全部"]},
    "judge_agreement.py": {"expect": ["0.87", "0.60", "0.71", "0.57"]},
    "trace.py": {"expect": ["你们几点下班？ ->"]},
    "trace_report.py": {"expect": ["请求数：3", "answer [request]"]},
    "cost.py": {"expect": ["0.042", "0.0092", "0.00348", "0.00105", "4200", "920", "348", "105",
                           "187500", "0.3990", "0.1358", "0.058", "0.191", "0.682", "2.564"]},
    "cache_check.py": {"expect": ["命中缓存 0", "命中缓存 10"]},
    "ttft.py": {"expect": ["首 token", "token/s"]},
    "pii.py": {"expect": ["张三"]},
    "guard.py": {"expect": ["命中规则", "去掉了外链图片", "PHONE"]},
    "stream_guard.py": {"expect": ["[内容不符合规范，已停止生成]"]},
    "vram.py": {"expect": ["7.0", "1.1", "10.7"]},
    "check_dataset.py": {"expect": ["第 6 行：最后一条必须是 assistant", "第 7 行：assistant 的内容是空的",
                                    "完全重复的：1 条", "输入相同、回答不同的：1 组", "系统提示词有 2 种"]},
    "mini_coder.py": {"skip": "要和模型来回很多轮，在 scenarios.py 里测"},
    "claudemd_lint.py": {"skip": "要在放着样例的目录里跑，在 claudemd_lint 这一项里测"},
    "make_practice.py": {"skip": "在 make_practice 这一项里测"},
    "protect_files.py": {"skip": "要从标准输入读钩子的事件，在 protect_files 这一项里测"},
    "review_staged.py": {"skip": "会调用 claude 命令，在 review_staged 这一项里用替身测"},
    "diff_flags.py": {"skip": "在 diff_flags 这一项里测"},
}


class Runner:
    def __init__(self, work: Path, only: list[str]) -> None:
        self.work, self.only = work, only
        self.lab, self.out = work / "lab", work / "out"
        self.results: list[tuple[str, str, str]] = []      # （名字，通过 / 失败 / 跳过，说明）
        self.server, self.base_url = fake_llm.start()
        self.env = dict(os.environ)
        self.env.update(
            LLM_BASE_URL=self.base_url, LLM_API_KEY="sk-fake", LLM_MODEL="qwen3.8-flash",
            EMBED_MODEL="text-embedding-v4", PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONPATH=str(self.lab),
            NO_PROXY="127.0.0.1,localhost",    # 开着系统代理时，发给本机的请求不要走代理
        )
        for key in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
            self.env.pop(key, None)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.blocks: dict[str, list[notes.Block]] = {}      # 篇号 -> 这一篇的 Python 块

    # ------------------------------------------------------------------ 基础
    def wanted(self, aid: str) -> bool:
        return not self.only or any(aid.startswith(o) for o in self.only)

    def record(self, name: str, problems: list[str], skipped: str = "") -> None:
        status = "跳过" if skipped else ("失败" if problems else "通过")
        self.results.append((name, status, skipped or "；".join(problems)))
        print(f"  [{status}] {name}" + (f"  —— {skipped or '；'.join(problems)}" if skipped or problems else ""), flush=True)

    def run(self, argv: list[str], *, cwd: Path | None = None, stdin: str | bytes = "", env: dict | None = None,
            timeout: int = 120) -> tuple[int, str, str]:
        data = stdin.encode("utf-8") if isinstance(stdin, str) else stdin
        try:
            done = subprocess.run([sys.executable, "-X", "utf8", *argv], cwd=cwd or self.lab, env=env or self.env,
                                  input=data, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return -9, "", f"超过 {timeout} 秒没有结束"
        return (done.returncode, done.stdout.decode("utf-8", "replace").replace("\r\n", "\n"),
                done.stderr.decode("utf-8", "replace").replace("\r\n", "\n"))

    def judge(self, name: str, code: int, out: str, err: str, *, expect: list[str] = (), want_code: int = 0,
              text: str | None = None) -> None:
        (self.out / (name.replace(" ", "_").replace("#", "_") + ".txt")).write_text(
            f"退出码 {code}\n--- 标准输出\n{out}\n--- 标准错误\n{err}\n", encoding="utf-8")
        shown = out if text is None else text
        flat = shown.replace(",", "")
        problems = []
        if code != want_code:
            last = [line for line in err.strip().split("\n") if line.strip()][-1:] or [""]
            problems.append(f"退出码是 {code}，预期 {want_code}。{last[0][:200]}")
        problems += [f"输出里没有 {needle!r}" for needle in expect if needle not in shown and needle not in flat]
        self.record(name, problems)

    def setup(self) -> None:
        for d in (self.lab, self.out, self.work / "blocks"):
            d.mkdir(parents=True, exist_ok=True)
        shutil.copytree(notes.ROOT / "code", self.lab, dirs_exist_ok=True)
        for path in notes.readme_order():
            found = [b for b in notes.blocks(notes.read(path))[0] if b.lang == "python"]
            if found:
                self.blocks[notes.article_id(path)] = found

    def text_block(self, aid: str, marker: str) -> str:
        """某一篇里，前一行带着 marker 的那个代码块的内容（笔记里列出来的预期输出）。"""
        path = next(p for p in notes.readme_order() if notes.article_id(p) == aid)
        for b in notes.blocks(notes.read(path))[0]:
            if marker in b.prev:
                return b.body
        raise LookupError(f"{aid} 里没有前一行带着“{marker}”的代码块")

    # ------------------------------------------------------------------ 第一部分：逐块运行
    def run_blocks(self) -> None:
        print("== 逐个代码块运行 ==")
        for aid, found in self.blocks.items():
            if not self.wanted(aid):
                continue
            for n, b in enumerate(found, start=1):
                m = notes.SAVE_AS.search(b.prev)
                key = f"{m.group(2)}.py" if m else f"{aid}#{n}"
                name = f"{aid} {key}" if m else key
                spec = SPECS.get(key, {})
                if "skip" in spec:
                    self.record(name, [], spec["skip"])
                    continue
                if m and not spec.get("after"):
                    script = self.lab / key
                else:
                    body = "\n\n".join(found[i - 1].body for i in spec.get("after", [])) + "\n\n" + b.body
                    script = self.work / "blocks" / f"{aid}_{n}.py"
                    script.write_text(body.strip("\n") + "\n", encoding="utf-8", newline="\n")
                for rel, data in spec.get("files", {}).items():
                    (self.lab / rel).write_bytes(data)
                fake_llm.SCRIPT = list(spec["script"]) if "script" in spec else None
                code, out, err = self.run([str(script), *spec.get("argv", [])], stdin=spec.get("stdin", ""))
                fake_llm.SCRIPT = None
                self.judge(name, code, out, err, expect=spec.get("expect", []), want_code=spec.get("code", 0))

    # ------------------------------------------------------------------ 第二部分：要另外搭环境的几项
    def wait_port(self, port: int, proc: subprocess.Popen, seconds: float = 30) -> bool:
        end = time.time() + seconds
        while time.time() < end and proc.poll() is None:
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    return True
            time.sleep(0.2)
        return False

    def serve(self, app: str, port: int = 8000, cwd: Path | None = None) -> subprocess.Popen | None:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return None                                  # 端口被别的程序占着，不去动它
        proc = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "uvicorn", app, "--port", str(port), "--log-level", "warning"],
                                cwd=cwd or self.lab, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if not self.wait_port(port, proc):
            self.stop(proc, port)
            raise RuntimeError(f"{app} 没有启动起来：{(proc.stdout.read() or b'').decode('utf-8', 'replace')[-400:]}")
        return proc

    def stop(self, proc: subprocess.Popen, port: int = 8000) -> None:
        """停掉 serve 启动的服务，并且等到端口真的空出来。

        Windows 上虚拟环境的 python.exe 是个启动器，真正的解释器是它的子进程，所以要连子进程一起停。
        """
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            proc.kill()
        proc.wait()
        end = time.time() + 15
        while time.time() < end:
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", port)) != 0:
                    return
            time.sleep(0.2)

    def http(self, method: str, url: str, payload: dict | None = None) -> tuple[int, str]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def test_server_21(self) -> None:
        """2.1：启动 server.py，用笔记里的客户端去连。"""
        proc = self.serve("server:app")
        if proc is None:
            return self.record("2.1 server.py 加客户端", [], "8000 端口被别的程序占着")
        try:
            block = self.blocks["2.1"][4]
            script = self.work / "blocks" / "2.1_client.py"
            script.write_text(block.body + "\n", encoding="utf-8", newline="\n")
            code, out, err = self.run([str(script)])
            self.judge("2.1 server.py 加客户端", code, out, err, expect=['data: {"text": "', "data: [DONE]"])
        finally:
            self.stop(proc)

    def test_fastapi_02(self) -> None:
        """0.2：把 FastAPI 的那一段存成 main.py 启动起来，调一次接口。"""
        d = self.work / "fastapi_02"
        d.mkdir(exist_ok=True)
        block = next(b for b in self.blocks["0.2"] if "FastAPI()" in b.body)
        (d / "main.py").write_text(block.body + "\n", encoding="utf-8", newline="\n")
        proc = self.serve("main:app", cwd=d)
        if proc is None:
            return self.record("0.2 FastAPI 的例子能启动、能调用", [], "8000 端口被别的程序占着")
        try:
            problems = []
            status, body = self.http("POST", "http://127.0.0.1:8000/ask", {"question": "在吗"})
            if status != 200 or json.loads(body) != {"answer": "你问的是：在吗"}:
                problems.append(f"/ask 返回 {status} {body[:100]}")
            status, body = self.http("POST", "http://127.0.0.1:8000/ask", {"q": "字段名不对"})
            if status != 422:
                problems.append(f"字段名不对时应该返回 422，实际是 {status}")
            status, body = self.http("GET", "http://127.0.0.1:8000/docs")
            if status != 200:
                problems.append(f"/docs 返回 {status}")
            self.record("0.2 FastAPI 的例子能启动、能调用", problems)
        finally:
            self.stop(proc)

    def test_app_55(self) -> None:
        """5.5：启动 app.py，核对健康检查、流式回答、输入校验。"""
        proc = self.serve("app:app")
        if proc is None:
            return self.record("5.5 app.py 的三个接口行为", [], "8000 端口被别的程序占着")
        try:
            problems = []
            status, body = self.http("GET", "http://127.0.0.1:8000/healthz")
            if (status, json.loads(body)) != (200, {"status": "ok"}):
                problems.append(f"/healthz 返回 {status} {body[:80]}")
            status, body = self.http("POST", "http://127.0.0.1:8000/chat", {"message": "你好"})
            if status != 200 or 'data: {"text": "' not in body or not body.rstrip().endswith("data: [DONE]"):
                problems.append(f"/chat 返回 {status} {body[:120]!r}")
            for bad in ("", "长" * 4001):
                status, body = self.http("POST", "http://127.0.0.1:8000/chat", {"message": bad})
                if status != 422:
                    problems.append(f"长度是 {len(bad)} 的输入应该返回 422，实际是 {status}")
            self.record("5.5 app.py 的三个接口行为", problems)
        finally:
            self.stop(proc)

    def test_dotenv(self) -> None:
        """0.3：不设环境变量，只靠 .env 文件，而且从别的目录运行。"""
        d = self.work / "dotenv"
        d.mkdir(exist_ok=True)
        for name in ("llm.py", "hello.py"):
            shutil.copy(self.lab / name, d / name)
        (d / ".env").write_text(f"LLM_BASE_URL={self.base_url}\nLLM_API_KEY=sk-fake\nLLM_MODEL=qwen3.8-flash\n"
                                "NO_PROXY=127.0.0.1,localhost\n", encoding="utf-8")
        env = {k: v for k, v in self.env.items()
               if not k.startswith(("LLM_", "EMBED_")) and k.upper() not in ("PYTHONPATH", "NO_PROXY")}
        code, out, err = self.run([str(d / "hello.py")], cwd=self.work, env=env)
        self.judge("0.3 只靠 .env 文件（连 NO_PROXY 也写在里面），从别的目录运行 hello.py", code, out, err, expect=["stop"])

    def test_claudemd_lint(self) -> None:
        code, out, err = self.run([str(self.lab / "claudemd_lint.py")], cwd=self.lab / "claudemd_demo")
        problems = [] if out.strip() == self.text_block("6.2", "应该报出 6 个问题").strip() else ["输出和笔记里列的不一样"]
        self.judge("6.2 claudemd_lint.py 检查样例", code, out, err, want_code=1)
        if problems:
            self.record("6.2 claudemd_lint.py 的输出和笔记一致", problems)

    def test_diff_flags(self) -> None:
        code, out, err = self.run([str(self.lab / "diff_flags.py"), "-"], stdin=(self.lab / "sample.diff").read_bytes())
        self.judge("6.5 diff_flags.py 检查样例", code, out, err)
        if out.strip() != self.text_block("6.5", "应该得到").strip():
            self.record("6.5 diff_flags.py 的输出和笔记一致", ["输出和笔记里列的不一样"])

    def test_make_practice(self) -> None:
        d = self.work / "practice_run"
        d.mkdir(exist_ok=True)
        code, out, err = self.run([str(self.lab / "make_practice.py")], cwd=d)
        self.judge("6.3 make_practice.py 生成练习项目", code, out, err)
        code, out, err = self.run(["-m", "unittest", "-q"], cwd=d / "practice")
        self.judge("6.3 练习项目自带的两个测试能通过", code, out, err, expect=["Ran 2 tests", "OK"], text=out + err)
        probe = ("from textkit import slugify, truncate; print(repr(slugify('Hello, World!'))); "
                 "r = truncate('abcdefgh', 5); print(repr(r), len(r))")
        code, out, err = self.run(["-c", probe], cwd=d / "practice")
        self.judge("6.3 两个故意留的 bug 确实在", code, out, err, expect=["'hello-world-'", "'abcde...' 8"])

    def test_protect_files(self) -> None:
        script = str(self.lab / "protect_files.py")
        for label, path, want in (("受保护的文件被拦下", "app/.env", 2), ("普通文件放行", "app/main.py", 0)):
            event = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": path}})
            code, out, err = self.run([script], stdin=event)
            self.judge(f"6.4 protect_files.py：{label}", code, out, err, want_code=want,
                       expect=["已拦截"] if want else [], text=err)
        code, out, err = self.run([script], stdin="不是 JSON")
        self.judge("6.4 protect_files.py：读不懂输入时拦下", code, out, err, want_code=2, expect=["读不到钩子的输入"], text=err)

    def test_review_staged(self) -> None:
        """6.4：用一个替身 claude 命令测脚本自己的逻辑。真的 claude 命令没有调用。"""
        d = self.work / "review"
        (d / "bin").mkdir(parents=True, exist_ok=True)
        stub = d / "bin" / "claude_stub.py"
        stub.write_text(
            "import json, os, sys\n"
            "sys.stdin.read()\n"
            "args = sys.argv[1:]\n"
            "assert '-p' in args and '--json-schema' in args and '--output-format' in args, args\n"
            "print(os.environ['STUB_REPLY'])\n", encoding="utf-8")
        if os.name == "nt":
            (d / "bin" / "claude.cmd").write_text(f'@"{sys.executable}" "%~dp0claude_stub.py" %*\r\n', encoding="utf-8")
        else:
            launcher = d / "bin" / "claude"
            launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/claude_stub.py" "$@"\n', encoding="utf-8")
            launcher.chmod(0o755)
        repo = d / "repo"
        repo.mkdir(exist_ok=True)
        git = shutil.which("git")
        if git is None:
            return self.record("6.4 review_staged.py", [], "这台机器上没有 git")
        quiet = {"capture_output": True, "cwd": repo}
        subprocess.run([git, "init", "-q"], **quiet)
        script = str(self.lab / "review_staged.py")
        env = dict(self.env, PATH=str(d / "bin") + os.pathsep + self.env.get("PATH", ""))

        code, out, err = self.run([script], cwd=repo, env=env)
        self.judge("6.4 review_staged.py：暂存区是空的时候提示", code, out, err, want_code=1, expect=["暂存区是空的"], text=err)

        (repo / "a.py").write_text("print('hi')\n", encoding="utf-8")
        subprocess.run([git, "add", "a.py"], **quiet)
        cases = (
            ("低风险时退出码是 0", {"is_error": False, "total_cost_usd": 0.0123,
                              "structured_output": {"risk": "low", "issues": ["没有测试"]}}, 0, ["风险：low", "0.0123", " - 没有测试"], "out"),
            ("高风险时退出码是 1", {"is_error": False, "structured_output": {"risk": "high", "issues": ["SQL 拼接"]}}, 1,
             ["风险：high", " - SQL 拼接"], "out"),
            ("运行出错时不用结果", {"is_error": True, "result": "额度用完了"}, 1, ["运行出错：额度用完了"], "err"),
            ("没有结构化结果时报错", {"is_error": False, "result": "一段文字"}, 1, ["没有拿到结构化的结果"], "err"),
        )
        for label, reply, want, expect, where in cases:
            code, out, err = self.run([script], cwd=repo, env=dict(env, STUB_REPLY=json.dumps(reply, ensure_ascii=False)))
            self.judge(f"6.4 review_staged.py：{label}", code, out, err, want_code=want, expect=expect,
                       text=out if where == "out" else err)

    def run_extras(self) -> None:
        print("== 要另外搭环境的几项 ==")
        extras = (("0.2", self.test_fastapi_02), ("0.3", self.test_dotenv), ("2.1", self.test_server_21), ("5.5", self.test_app_55),
                  ("6.2", self.test_claudemd_lint), ("6.3", self.test_make_practice), ("6.4", self.test_protect_files),
                  ("6.4", self.test_review_staged), ("6.5", self.test_diff_flags))
        for aid, fn in extras:
            if self.wanted(aid):
                try:
                    fn()
                except Exception as e:      # 一项搭不起来，不影响后面的
                    self.record(fn.__name__, [f"{type(e).__name__}: {e}"])

    def run_scenarios(self) -> None:
        print("== 按事先安排好的模型回答，核对各条分支（tools/scenarios.py） ==", flush=True)
        argv = [str(notes.ROOT / "tools" / "scenarios.py"), str(self.work / "scenarios"), *self.only]
        code, out, err = self.run(argv, cwd=self.work, timeout=600)
        (self.out / "scenarios.txt").write_text(out + "\n--- 标准错误\n" + err, encoding="utf-8")
        seen = False
        for line in out.split("\n"):
            if line.startswith("  [通过] ") or line.startswith("  [失败] "):
                seen = True
                name, _, detail = line[7:].partition("  —— ")
                self.results.append((name, line[3:5], detail))
            print(line)
        if code != 0 and not any(r[1] == "失败" for r in self.results) or not seen:
            self.record("scenarios.py 本身", [f"退出码 {code}。{err.strip()[-300:]}"])


def versions() -> list[str]:
    from importlib import metadata

    names = ["openai", "python-dotenv", "numpy", "pydantic", "fastapi", "uvicorn", "httpx", "jieba", "chromadb",
             "mcp", "langchain", "langgraph", "langchain-openai", "langfuse"]
    res = []
    for name in names:
        try:
            res.append(f"{name}=={metadata.version(name)}")
        except metadata.PackageNotFoundError:
            res.append(f"{name}（没有安装）")
    return res


def remove_tree(path: Path) -> None:
    """删掉整个目录。git 写的对象文件在 Windows 上是只读的，rmtree 删不动，要先去掉只读再删。"""
    def make_writable_and_retry(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if not path.exists():
        return
    try:
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=make_writable_and_retry)
        else:
            shutil.rmtree(path, onerror=make_writable_and_retry)
    except OSError as e:
        print(f"没有删干净：{path}（{e}）")


def main() -> int:
    notes.utf8_stdout()
    parser = argparse.ArgumentParser(description="实跑笔记里的 Python 代码")
    parser.add_argument("--only", nargs="*", default=[], help="只跑这些篇号或阶段，比如 3.4 或 4.")
    parser.add_argument("--work", help="工作目录，默认建一个临时目录")
    parser.add_argument("--keep", action="store_true", help="跑完不删工作目录")
    parser.add_argument("--no-scenarios", action="store_true", help="不跑 scenarios.py")
    args = parser.parse_args()

    problem = subprocess.run([sys.executable, "-X", "utf8", str(notes.ROOT / "tools" / "extract_code.py"), "--check"],
                             capture_output=True)
    if problem.returncode != 0:
        print("code/ 和笔记不一致，先运行 tools/extract_code.py")
        return 1
    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="ai-notes-run-"))
    if args.work and work.exists():
        for child in ("lab", "out", "blocks", "dotenv", "fastapi_02", "practice_run", "review", "scenarios"):
            remove_tree(work / child)
    runner = Runner(work, args.only)
    print(f"Python {sys.version.split()[0]}，工作目录 {work}")
    print("包的版本：" + "，".join(versions()))
    pinned = notes.ROOT / "code" / "requirements.txt"
    if pinned.exists():
        want = {line.split("#")[0].strip().replace("[standard]", "").replace("[cli]", "")
                for line in notes.read(pinned).split("\n") if "==" in line.split("#")[0]}
        differ = sorted(want - set(versions()))
        if differ:
            print("注意：下面这些和 code/requirements.txt 里记的版本不一样，核实完要把 0.3 里的清单改过来：" + "，".join(differ))
    runner.setup()
    runner.run_blocks()
    runner.run_extras()
    if not args.no_scenarios:
        runner.run_scenarios()
    runner.server.shutdown()

    count = {s: sum(1 for r in runner.results if r[1] == s) for s in ("通过", "失败", "跳过")}
    print(f"\n共 {len(runner.results)} 项：通过 {count['通过']}，失败 {count['失败']}，跳过 {count['跳过']}（跳过的在别的项里测）")
    for name, status, detail in runner.results:
        if status == "失败":
            print(f"  失败：{name} —— {detail}")
    if args.keep or args.work:
        print(f"每一项的输出在 {work / 'out'}")
    else:
        remove_tree(work)
    return 1 if count["失败"] else 0


if __name__ == "__main__":
    sys.exit(main())
