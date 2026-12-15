"""demo-05：逐级加压，看 Agent 的质量和速度怎么变化

每一级压力下都考同一份考卷（demo-02 的订单 Agent）：
  第 0 级：没有背景请求
  之后每级：GuideLLM 按固定速率（每秒 N 个请求，随机到达）持续发请求，
           等压力稳定后，Inspect 开考
Inspect 一次只考一道题（相当于 1 个真实用户），每道题限时 TIME_LIMIT 秒，超时算失败。

运行：python run_sweep.py      全程约 25 分钟
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# ---- 可调参数 ----------------------------------------------------------
MODEL = "gemma4:e2b-it-qat"
RATES = [0.02, 0.05, 0.1]  # 背景请求速率（每秒几个请求），第 0 级自动加上
EPOCHS = 2  # 每道题考几遍：3 道题 x 2 = 每级 6 次
TIME_LIMIT = 60  # 每道题限时（秒），代表用户最多愿意等多久
WARMUP_SECONDS = 20  # GuideLLM 启动后等多久再开考
# -----------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
TASK = HERE.parent / "demo-02" / "agent.py"
INSPECT = HERE.parent / ".venv" / "Scripts" / "inspect.exe"
RESULTS = HERE / "results"
GUIDELLM = "~/guidellm-venv/bin/guidellm"  # 装在 WSL Ubuntu 里

SAMPLES = 3 * EPOCHS
# GuideLLM 中途无法停下并保存结果，所以加压时长要覆盖整场考试的最长可能时间
LOAD_SECONDS = WARMUP_SECONDS + SAMPLES * TIME_LIMIT + 20


def now():
    return datetime.now(timezone.utc).isoformat()


def wsl_path(path: Path) -> str:
    drive, rest = path.as_posix().split(":", 1)
    return f"/mnt/{drive.lower()}{rest}"


def level_name(rate):
    return f"rate-{rate}"


def run_inspect(name: str):
    print(f"\n==== Inspect 评测：{name} ====", flush=True)
    subprocess.run(
        [
            str(INSPECT), "eval", str(TASK),
            "--model", f"ollama/{MODEL}",
            "--epochs", str(EPOCHS),
            "--max-samples", "1",  # 一次只考一道题：Inspect 只算 1 个用户
            "--time-limit", str(TIME_LIMIT),
            "--log-dir", str(HERE / "logs" / name),
            "--display", "plain",
        ],
        check=True,
        env={**os.environ, "PYTHONUTF8": "1"},
    )


def start_guidellm(rate) -> subprocess.Popen:
    name = level_name(rate)
    command = " ".join([
        GUIDELLM, "run", "--disable-console",
        f"--backend kind=openai_http,target=http://localhost:11434,model={MODEL},validate_backend=false,max_tokens=150",
        "--tokenizer kind=huggingface_auto,model=Qwen/Qwen3-4B",
        # poisson：平均每秒 rate 个请求，到达时间随机，更像真实用户
        f"--profile kind=poisson,rate={rate}",
        "--data kind=synthetic_text,prompt_tokens=200,output_tokens=100",
        f"--constraint kind=max_duration,seconds={LOAD_SECONDS}",
        f"--output kind=json,path={wsl_path(RESULTS / f'guidellm-{name}.json')}",
    ])
    print(f"\n==== GuideLLM 加压：每秒 {rate} 个请求，{LOAD_SECONDS} 秒 ====", flush=True)
    log = open(RESULTS / f"guidellm-{name}.log", "w", encoding="utf-8")
    return subprocess.Popen(
        ["wsl.exe", "-d", "Ubuntu", "--", "bash", "-lc", command],
        stdout=log,
        stderr=subprocess.STDOUT,
    )


def main():
    RESULTS.mkdir(exist_ok=True)
    meta = {"model": MODEL, "epochs": EPOCHS, "time_limit": TIME_LIMIT, "levels": []}

    # 第 0 级：没有背景请求
    level = {"rate": 0, "inspect_start": now()}
    run_inspect(level_name(0))
    level["inspect_end"] = now()
    meta["levels"].append(level)

    for rate in RATES:
        (RESULTS / f"guidellm-{level_name(rate)}.json").unlink(missing_ok=True)
        load = start_guidellm(rate)
        level = {"rate": rate, "load_start": now(), "load_seconds": LOAD_SECONDS}
        time.sleep(WARMUP_SECONDS)
        level["inspect_start"] = now()
        run_inspect(level_name(rate))
        level["inspect_end"] = now()
        if load.poll() is not None:
            print("注意：考试结束前 GuideLLM 已停止。")
        print("等待 GuideLLM 跑完并写出结果……", flush=True)
        load.wait()
        level["load_end"] = now()
        meta["levels"].append(level)
        (RESULTS / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    (RESULTS / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    subprocess.run([sys.executable, str(HERE / "report.py")], check=True)


if __name__ == "__main__":
    main()
