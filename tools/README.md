# 维护这套笔记用的脚本

学习不需要用到这个目录。改了笔记之后，用这里的脚本检查和重新生成。

都在笔记的根目录运行。前六个只用标准库，这台机器上的命令是 `py -X utf8 tools/<脚本>`。

| 脚本 | 做什么 | 什么时候跑 |
|---|---|---|
| `check.py` | 总检查：编码、链接和锚点、每篇的结构、表格、公式、代码语法、用时和周计划是不是自洽、8.2 的索引、导航、`code/`、图 | 每次改完都跑，要求 0 个问题 |
| `nav.py` | 重新生成每篇末尾的“上一篇 / 下一篇” | 改了 README 的周计划或者目录之后 |
| `build_index.py` | 重新生成 8.2 第五节“全部题目的索引” | 改了任何一篇的“面试会怎么问”之后 |
| `extract_code.py` | 从笔记里把要存成文件的代码和数据抽到 `code/` | 改了笔记里的代码之后 |
| `figures.py` | 重新生成 `assets/` 里的图。每张图是脚本里的一个函数，图里的数字要和正文一致 | 改了图，或者改了正文里图上用到的数字之后 |
| `stats.py` | 每篇的字数、代码行数，和按公式估出来的用时 | 调整预计用时的时候 |
| `fake_llm.py` | 一个假的、兼容 OpenAI 接口的本地服务 | 被下面两个脚本调用，也可以单独启动 |
| `run_code.py` | 把笔记里的 Python 代码全部实跑一遍 | 改了代码，或者想确认新版本的包还能用 |
| `scenarios.py` | 用事先安排好的模型回答，核对 Agent 循环这类代码的每一条分支 | 由 `run_code.py` 调用 |

`nav.py`、`build_index.py`、`extract_code.py`、`figures.py` 都可以加 `--check`，只检查不改文件。`check.py` 会替你调用它们。

## 实跑代码

`run_code.py` 需要一个装好了第三方包的环境。包的清单是 `code/requirements.txt`。不要装到系统的 Python 里，建一个用完就删的虚拟环境：

```powershell
uv venv $env:TEMP\ai-notes-venv
uv pip install --python $env:TEMP\ai-notes-venv\Scripts\python.exe -r code\requirements.txt
& $env:TEMP\ai-notes-venv\Scripts\python.exe -X utf8 tools\run_code.py
Remove-Item -Recurse -Force $env:TEMP\ai-notes-venv
```

常用的参数：

- `--only 3.4 4.`：只跑 3.4 这一篇和第 4 阶段。
- `--keep`：跑完保留工作目录，每一项的输出在里面的 `out/`。
- `--no-scenarios`：不跑 `scenarios.py`。

它不需要 API key，模型是 `fake_llm.py` 假扮的。所以它能证明代码配上当前版本的 SDK 跑得通、分支的逻辑是对的，证明不了真实平台的接口地址、模型名、计费字段对不对。后者要用真的 key 把 `code/` 里的脚本跑一遍。

装的包要是和 `code/requirements.txt` 里记的版本不一样，`run_code.py` 会在开头提示。全部跑通之后，把 0.3“包的版本”那张清单改成新的版本，各篇“动手”开头提到的日期和版本也一起改。

两个要知道的地方：

- **电脑开着系统代理时**，`openai` 和 `httpx` 会把发给本机的请求也交给代理，返回 502。脚本已经给子进程设了 `NO_PROXY=127.0.0.1,localhost`。
- **8000 端口**：0.2、2.1、5.5 的服务要在这个端口上启动。端口被占着的话，这几项会跳过，不会去动占着端口的程序。

## 约定

- 笔记是唯一的来源。`code/`、`assets/` 里的图、每篇末尾的导航、8.2 的索引都是生成的，不要手改。
- 文件一律是 UTF-8、LF 换行、结尾有一个换行，`.gitattributes` 里已经写了。
- 模型名、价格、SDK 的用法这类会变的内容，笔记里都标了核实的日期。改之前重新对照官方文档，不要沿用旧的。
