"""demo-06：逐级增加同时使用人数，找出最大容量

流程：
  1. 预热：先问几题，让模型加载进显存（不计入结果）
  2. N = 1、2、4、8……逐级翻倍，每级跑一轮 Inspect（同时 N 个会话）
  3. 某一级不达标就停止翻倍，在“最后达标”和“第一个不达标”之间二分细找
  4. 调用 report.py 输出表格、图和结论

运行前先启动 Agent 服务（见 README），然后：python sweep.py
"""

import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

# ---- 可调参数 ----------------------------------------------------------
URL = "http://localhost:3000/api/chat"  # Agent 服务地址
START_LEVELS = [1, 2, 4, 8, 16, 32, 64]  # 先按翻倍测，找到大致范围
MIN_SAMPLES = 120  # 每级至少考几题（题库 12 题 x 10 遍）。题少了正确率波动很大
SAMPLES_PER_USER = 5  # 每级题数至少是 N 的几倍，减少“收尾”阶段的影响
TIME_LIMIT = 30  # 单题硬上限（秒），超过算超时

# 达标线：三条都满足才算达标
ACCURACY_MIN = 0.70  # 正确率最低多少。模拟 Agent 自身约 80%，换成你的 Agent 时按业务要求改
P95_MAX = 10.0  # 95% 的问题要在几秒内答完
ERROR_MAX = 0.05  # 出错 + 超时的比例最多多少
# -----------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
INSPECT = HERE.parent / ".venv" / "Scripts" / "inspect.exe"
RESULTS = HERE / "results"
QUESTIONS = sum(1 for _ in open(HERE / "questions.jsonl", encoding="utf-8"))


def check_service():
    try:
        r = httpx.post(URL, json={"message": "订单 A001 现在是什么状态？"}, timeout=60)
        r.raise_for_status()
    except Exception as e:
        sys.exit(f"连不上 Agent 服务 {URL}：{e}\n请先启动服务，见 README。")


def run_level(n: int) -> dict:
    samples = max(MIN_SAMPLES, SAMPLES_PER_USER * n)
    epochs = math.ceil(samples / QUESTIONS)
    log_dir = HERE / "logs" / f"users-{n:03d}"
    print(f"\n==== N = {n}：同时 {n} 个会话，共 {epochs * QUESTIONS} 题 ====", flush=True)
    subprocess.run(
        [
            str(INSPECT), "eval", str(HERE / "capacity_task.py"),
            "--model", "none",  # 模型调用发生在 Agent 服务里，Inspect 不直接调用模型
            "-T", f"url={URL}",
            "--max-samples", str(n),
            "--epochs", str(epochs),
            "--time-limit", str(TIME_LIMIT),
            "--log-dir", str(log_dir),
            "--display", "plain",
        ],
        check=True,
        cwd=HERE,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    # 用 report.py 里的同一套算法判定这一级
    sys.path.insert(0, str(HERE))
    from report import level_stats

    stats = level_stats(n)
    print(
        f"N = {n}：正确率 {stats['accuracy']:.0%}，p95 {stats['p95']:.1f} 秒，"
        f"出错+超时 {stats['fail_rate']:.0%} → {'达标' if stats['passed'] else '不达标'}",
        flush=True,
    )
    return stats


def main():
    RESULTS.mkdir(exist_ok=True)
    # 清掉上一轮的结果，避免新旧混在一起
    for old in (HERE / "logs").glob("users-*"):
        shutil.rmtree(old)
    (RESULTS / "config.json").write_text(json.dumps({
        "url": URL, "time_limit": TIME_LIMIT,
        "accuracy_min": ACCURACY_MIN, "p95_max": P95_MAX, "error_max": ERROR_MAX,
    }, indent=2), encoding="utf-8")

    print("预热中……", flush=True)
    for _ in range(3):
        check_service()

    tested = {}
    last_pass, first_fail = None, None

    # 1. 翻倍
    for n in START_LEVELS:
        tested[n] = run_level(n)
        if tested[n]["passed"]:
            last_pass = n
        else:
            first_fail = n
            break

    # 2. 二分细找
    while last_pass and first_fail and first_fail - last_pass > max(1, last_pass // 4):
        n = (last_pass + first_fail) // 2
        tested[n] = run_level(n)
        if tested[n]["passed"]:
            last_pass = n
        else:
            first_fail = n

    print(f"\n最大容量：N = {last_pass}（第一个不达标的是 N = {first_fail}）", flush=True)
    subprocess.run([sys.executable, str(HERE / "report.py")], check=True, cwd=HERE)


if __name__ == "__main__":
    main()
