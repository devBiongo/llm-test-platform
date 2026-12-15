"""demo-05：汇总每一级压力下的结果，输出表格和图

读取：logs/rate-*/（Inspect）、results/guidellm-rate-*.json（GuideLLM）
写出：results/summary.json、results/chart.png
"""

import json
from pathlib import Path
from statistics import mean

from inspect_ai.log import list_eval_logs, read_eval_log
from rich.console import Console
from rich.table import Table

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
console = Console()

# ---- 折算成用户数的假设（要换成真实的使用数据） --------------------------
ASK_INTERVAL = 120  # 每个用户平均多少秒问一次
CALLS_PER_QUESTION = 3  # 每个问题 Agent 调用模型几次
# -----------------------------------------------------------------------


def inspect_stats(rate):
    logs = list_eval_logs(str(HERE / "logs" / f"rate-{rate}"))
    if not logs:
        return None
    samples = read_eval_log(logs[0]).samples
    calls = [e.working_time for s in samples for e in s.events if e.event == "model"]
    return {
        "samples": len(samples),
        "correct": sum(s.scores["includes"].value == "C" for s in samples),
        "timeouts": sum(1 for s in samples if s.limit and s.limit.type == "time"),
        "errors": sum(1 for s in samples if s.error),
        "sample_time": mean(s.total_time for s in samples),
        "call_time": mean(calls) if calls else None,
    }


def guidellm_stats(rate):
    path = RESULTS / f"guidellm-rate-{rate}.json"
    if rate == 0 or not path.exists():
        return None
    m = json.loads(path.read_text(encoding="utf-8"))["benchmarks"][0]["metrics"]
    ok = lambda key: m[key]["successful"]["mean"]
    return {
        "done_per_sec": ok("requests_per_second"),
        "concurrency": m["request_concurrency"]["successful"]["mean"],
        "latency": ok("request_latency"),
        "ttft": ok("time_to_first_token_ms") / 1000,
        "totals": m["request_totals"],
    }


def main():
    meta = json.loads((RESULTS / "run_meta.json").read_text(encoding="utf-8"))
    rows = []
    for level in meta["levels"]:
        rate = level["rate"]
        rows.append({
            "rate": rate,
            "users": rate * ASK_INTERVAL / CALLS_PER_QUESTION,
            "inspect": inspect_stats(rate),
            "guidellm": guidellm_stats(rate),
        })
    (RESULTS / "summary.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    table = Table(title=f"逐级加压结果（每道题限时 {meta['time_limit']} 秒）")
    for col in ["背景速率\n（请求/秒）", "折算背景\n用户数", "GuideLLM\n实际并发", "GuideLLM\n平均延迟",
                "Inspect\n答对", "Inspect\n超时", "每次模型\n调用耗时", "每道题\n耗时"]:
        table.add_column(col, justify="right")
    for r in rows:
        i, g = r["inspect"], r["guidellm"]
        sec = lambda v: "-" if v is None else f"{v:.1f} 秒"
        table.add_row(
            str(r["rate"]),
            f"约 {r['users']:.1f}",
            f"{g['concurrency']:.1f}" if g else "-",
            sec(g["latency"]) if g else "-",
            f"{i['correct']}/{i['samples']}",
            f"{i['timeouts']}/{i['samples']}",
            sec(i["call_time"]),
            sec(i["sample_time"]),
        )
    console.print(table)
    console.print(
        f"折算背景用户数 = 背景速率 × {ASK_INTERVAL} 秒 ÷ {CALLS_PER_QUESTION} 次调用"
        f"（假设每人每 {ASK_INTERVAL} 秒问一次，每题调用模型 {CALLS_PER_QUESTION} 次）。"
        "Inspect 自己另算 1 个用户。"
    )
    draw(rows, meta["time_limit"])


def draw(rows, time_limit):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.family"] = ["Microsoft YaHei", "sans-serif"]
    ink, muted, grid = "#191919", "#666666", "#e6e6e6"
    blue, orange = "#257de0", "#f47230"

    labels = [str(r["rate"]) for r in rows]
    x = range(len(rows))
    pct = lambda key: [100 * r["inspect"][key] / r["inspect"]["samples"] for r in rows]
    correct, timeout = pct("correct"), pct("timeouts")
    calls = [r["inspect"]["call_time"] or 0 for r in rows]

    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    for ax in (a, b):
        ax.set_xticks(list(x), labels)
        ax.set_xlabel("背景请求速率（每秒请求数）", color=muted)
        ax.grid(axis="y", color=grid, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(grid)
        ax.tick_params(colors=muted)

    a.plot(x, correct, color=blue, linewidth=2, marker="o", markersize=7, label="答对率")
    a.plot(x, timeout, color=orange, linewidth=2, marker="s", markersize=7, label="超时率")
    a.set_ylim(-5, 110)
    a.set_ylabel("%", color=muted)
    a.set_title("回答质量", color=ink, loc="left", fontsize=13)
    a.legend(frameon=False, loc="center left")
    a.annotate(f"{correct[-1]:.0f}%", (x[-1], correct[-1]), xytext=(8, 0), textcoords="offset points", color=ink, va="center")
    a.annotate(f"{timeout[-1]:.0f}%", (x[-1], timeout[-1]), xytext=(8, 0), textcoords="offset points", color=ink, va="center")

    b.plot(x, calls, color=blue, linewidth=2, marker="o", markersize=7)
    b.set_ylim(0, max(calls) * 1.25)
    b.set_ylabel("秒", color=muted)
    b.set_title("每次模型调用的平均耗时", color=ink, loc="left", fontsize=13)
    for xi, v in zip(x, calls):
        b.annotate(f"{v:.1f}", (xi, v), xytext=(0, 9), textcoords="offset points", ha="center", color=ink)

    fig.suptitle(f"压力越大，Agent 表现如何（每道题限时 {time_limit} 秒）", x=0.01, ha="left", color=ink, fontsize=14)
    fig.tight_layout()
    fig.savefig(RESULTS / "chart.png", facecolor="white")
    console.print(f"图已保存：{RESULTS / 'chart.png'}")


if __name__ == "__main__":
    main()
