"""demo-04：压力下的 Agent 评测

同一份考卷（demo-02 的订单 Agent）考两次：
  1. 无压力：只有 Inspect 在用模型
  2. 有压力：GuideLLM 在 WSL 里持续发请求，Inspect 同时考试
最后用 compare.py 对比正确率、速度和每一步（切片）的耗时。

运行：python run_demo.py
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# ---- 可调参数 ----------------------------------------------------------
MODEL = "gemma4:e2b-it-qat"  # Ollama 里的模型名
EPOCHS = 2  # 每道题考几遍，3 道题 x 2 = 6 次
LOAD_STREAMS = 2  # GuideLLM 同时保持几个请求，相当于几个“背景用户”
LOAD_SECONDS = 180  # GuideLLM 加压多久，要比有压力那次考试更长（实测约 110 秒）
WARMUP_SECONDS = 20  # GuideLLM 启动后等多久再开考，让压力先稳定下来
# -----------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
TASK = HERE.parent / "demo-02" / "agent.py"
INSPECT = HERE.parent / ".venv" / "Scripts" / "inspect.exe"
RESULTS = HERE / "results"
GUIDELLM = "~/guidellm-venv/bin/guidellm"  # 装在 WSL Ubuntu 里


def now():
    return datetime.now(timezone.utc).isoformat()


def wsl_path(path: Path) -> str:
    """C:\\a\\b -> /mnt/c/a/b，让 WSL 里的 GuideLLM 能写到 Windows 目录"""
    drive, rest = path.as_posix().split(":", 1)
    return f"/mnt/{drive.lower()}{rest}"


def run_inspect(name: str):
    print(f"\n==== Inspect 评测：{name} ====", flush=True)
    subprocess.run(
        [
            str(INSPECT), "eval", str(TASK),
            "--model", f"ollama/{MODEL}",
            "--epochs", str(EPOCHS),
            "--log-dir", str(HERE / "logs" / name),
            "--display", "plain",
        ],
        check=True,
        env={**os.environ, "PYTHONUTF8": "1"},
    )


def start_guidellm() -> subprocess.Popen:
    output = wsl_path(RESULTS / "guidellm.json")
    command = " ".join([
        GUIDELLM, "run", "--disable-console",
        f"--backend kind=openai_http,target=http://localhost:11434,model={MODEL},validate_backend=false,max_tokens=150",
        # Ollama 的模型名不是 Hugging Face 的名字，借用公开分词器来生成指定长度的测试文本
        "--tokenizer kind=huggingface_auto,model=Qwen/Qwen3-4B",
        f"--profile kind=concurrent,streams={LOAD_STREAMS}",
        "--data kind=synthetic_text,prompt_tokens=200,output_tokens=100",
        f"--constraint kind=max_duration,seconds={LOAD_SECONDS}",
        f"--output kind=json,path={output}",
    ])
    print(f"\n==== GuideLLM 加压：{LOAD_STREAMS} 路并发，{LOAD_SECONDS} 秒 ====", flush=True)
    log = open(RESULTS / "guidellm.log", "w", encoding="utf-8")
    return subprocess.Popen(
        ["wsl.exe", "-d", "Ubuntu", "--", "bash", "-lc", command],
        stdout=log,
        stderr=subprocess.STDOUT,
    )


def main():
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "guidellm.json").unlink(missing_ok=True)
    meta = {}

    # 1. 无压力
    meta["baseline"] = {"start": now()}
    run_inspect("baseline")
    meta["baseline"]["end"] = now()

    # 2. 有压力：先启动 GuideLLM，等压力稳定后再开考
    load = start_guidellm()
    meta["guidellm"] = {"start": now(), "streams": LOAD_STREAMS, "seconds": LOAD_SECONDS}
    time.sleep(WARMUP_SECONDS)
    meta["load"] = {"start": now()}
    run_inspect("load")
    meta["load"]["end"] = now()

    if load.poll() is not None:
        print("\n注意：考试结束前 GuideLLM 已停止，后半段没有压力。请调大 LOAD_SECONDS。")
    print("\n等待 GuideLLM 跑完并写出结果……", flush=True)
    load.wait()
    meta["guidellm"]["end"] = now()
    (RESULTS / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # 3. 对比
    subprocess.run([sys.executable, str(HERE / "compare.py")], check=True)


if __name__ == "__main__":
    main()
