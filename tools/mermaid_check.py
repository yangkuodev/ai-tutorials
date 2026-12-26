"""用真的 Mermaid 库把笔记里的流程图逐张渲染一遍，找出写错了、显示不出来的图。

    py -X utf8 tools/mermaid_check.py
    py -X utf8 tools/mermaid_check.py --lib 别的版本的/mermaid.min.js

要两样东西：
- tools/vendor/mermaid.min.js：Mermaid 的发行文件，不进 git。没有的话，脚本会告诉你去哪下载。
- 本机的 Chrome 或者 Edge：用无界面模式打开一个临时的页面。用的是临时的用户目录，跑完就删，
  不碰你平时用的浏览器。浏览器不在默认的位置时，用环境变量 CHROME 指定 exe 的路径。

check.py 不调用它：它要启动浏览器，而且依赖笔记之外的东西。改了 Mermaid 图之后单独跑。
各个 Markdown 阅读器自带的 Mermaid 版本不一样。想知道老版本认不认这些图，用 --lib 换一个发行文件再跑。
退出码：0 是全部能渲染，1 是有图渲染不出来，2 是缺东西、没法检查。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import notes

LIB = notes.ROOT / "tools" / "vendor" / "mermaid.min.js"
LIB_URL = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"

# 页面把结果写进 <pre id="out">：一开始是 RUNNING，出错是 PAGE_ERROR 加原因，跑完是一段 JSON。
PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>mermaid check</title></head>
<body>
<pre id="out">RUNNING</pre>
<script>
const say = (text) => { document.getElementById("out").textContent = text; };
// 后面的脚本有语法错误，或者发行文件加载不了，都会走到这里
window.addEventListener("error", (e) => {
  say("PAGE_ERROR " + (e.message || "加载不了 " + ((e.target && e.target.src) || "某个文件")));
}, true);
</script>
<script src="__LIB__"></script>
<script>
const blocks = __BLOCKS__;

// Mermaid 没有公开的版本号属性。它有一种 info 图，画出来就是一行版本号，借它来问。
async function askVersion() {
  for (const [i, code] of ["info showInfo", "info\nshowInfo"].entries()) {
    try {
      const r = await mermaid.render("version" + i, code);
      const m = (typeof r === "string" ? r : r.svg).match(/v\s*(\d+\.\d+\.\d+)/);
      if (m) return m[1];
    } catch (e) {}
  }
  return null;
}

(async () => {
  if (typeof mermaid === "undefined") {
    say("PAGE_ERROR Mermaid 的发行文件没有加载成功");
    return;
  }
  try {
    mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
    const version = await askVersion();
    const items = [];
    for (const [i, b] of blocks.entries()) {
      const item = { file: b.file, line: b.line };
      try {
        await mermaid.parse(b.code);
        const r = await mermaid.render("g" + i, b.code);
        const svg = typeof r === "string" ? r : r.svg;
        item.ok = !svg.includes("Syntax error in text");
        if (!item.ok) item.err = "渲染出来的是一张“Syntax error”的错误图";
      } catch (e) {
        item.ok = false;
        item.err = String((e && e.message) || e).slice(0, 400);
      }
      items.push(item);
    }
    say(JSON.stringify({ version: version, items: items }));
  } catch (e) {
    say("PAGE_ERROR " + String((e && e.message) || e));
  }
})();
</script>
</body></html>
"""


def find_browser() -> Path | None:
    if os.environ.get("CHROME"):
        chosen = Path(os.environ["CHROME"])
        return chosen if chosen.is_file() else None
    roots = [os.environ.get(key) for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for name in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
        for root in roots:
            if root and (Path(root) / name).exists():
                return Path(root) / name
    for exe in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(exe):
            return Path(shutil.which(exe))
    return None


def diagrams() -> list[dict]:
    res = []
    for path in notes.note_files():
        found, _ = notes.blocks(notes.read(path))
        res += [{"file": notes.rel(path), "line": b.start, "code": b.body} for b in found if b.lang == "mermaid"]
    return res


def render(browser: Path, items: list[dict], lib: Path = LIB) -> dict | str:
    """返回 {"version": Mermaid 的版本, "items": 每张图的结果}。没跑出结果时，返回一段说明。"""
    work = Path(tempfile.mkdtemp(prefix="ai-notes-mermaid-"))
    try:
        payload = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")   # </script> 不能原样出现在内联脚本里
        page = work / "page.html"
        page.write_text(PAGE.replace("__LIB__", lib.resolve().as_uri()).replace("__BLOCKS__", payload), encoding="utf-8")
        done = subprocess.run(
            [str(browser), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
             "--disable-extensions", f"--user-data-dir={work / 'profile'}", "--virtual-time-budget=120000",
             "--dump-dom", page.as_uri()],
            capture_output=True, timeout=300)
        dom = done.stdout.decode("utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return "浏览器 5 分钟没有跑完"
    except OSError as e:
        return f"浏览器启动不了：{e}"
    finally:
        for _ in range(10):                      # 浏览器的子进程可能还占着临时目录，等它退出
            shutil.rmtree(work, ignore_errors=True)
            if not work.exists():
                break
            time.sleep(0.5)
    m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
    if not m:
        return "浏览器没有把页面交回来。它输出的开头：" + dom[:200].replace("\n", " ")
    out = html.unescape(m.group(1))
    if out == "RUNNING":
        return "页面里的脚本没有跑完"
    if out.startswith("PAGE_ERROR"):
        return "页面里的脚本出错了：" + out[len("PAGE_ERROR"):].strip()
    return json.loads(out)


def main() -> int:
    notes.utf8_stdout()
    parser = argparse.ArgumentParser(description="用真的 Mermaid 库把笔记里的流程图逐张渲染一遍")
    parser.add_argument("--lib", type=Path, default=LIB, help="换一个 Mermaid 的发行文件，比如老版本的")
    lib = parser.parse_args().lib
    items = diagrams()
    kinds = Counter(item["code"].split()[0] for item in items)
    print(f"Mermaid 图：{len(items)} 张（" + "，".join(f"{k} {v}" for k, v in kinds.most_common()) + "）")
    if not lib.is_file():
        if lib == LIB:
            print(f"缺少 {notes.rel(LIB)}。下载 {LIB_URL} ，存成这个文件再运行。")
        else:
            print(f"--lib 指的文件不存在：{lib}")
        return 2
    browser = find_browser()
    if browser is None:
        if os.environ.get("CHROME"):
            print(f"环境变量 CHROME 指的文件不存在：{os.environ['CHROME']}")
        else:
            print("没有找到 Chrome 或者 Edge。用环境变量 CHROME 指定浏览器 exe 的路径。")
        return 2

    out = render(browser, items, lib)
    if isinstance(out, str):
        print(out)
        return 2
    res = out["items"]
    print(f"Mermaid {out['version'] or '版本未知'}，浏览器 {browser.name}")
    if len(res) != len(items):
        print(f"页面只跑了 {len(res)} 张")
        return 2
    bad = [r for r in res if not r["ok"]]
    for r in bad:
        print(f"  渲染不出来：{r['file']}:{r['line']}\n    {r['err']}")
    print(f"能渲染 {len(res) - len(bad)} 张，渲染不出来 {len(bad)} 张")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
