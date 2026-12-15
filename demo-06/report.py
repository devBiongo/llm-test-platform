"""demo-06：汇总每一级的结果，判定达标与否，输出表格、图和结论

读取：logs/users-NNN/（Inspect 日志）、results/config.json（达标线）
写出：results/summary.json、results/chart.png
"""

import json
from pathlib import Path
from statistics import mean, median

from inspect_ai.log import list_eval_logs, read_eval_log
from rich.console import Console
from rich.table import Table

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
console = Console()

# ---- 换算成同时在线人数的假设（要换成真实的使用数据） --------------------
ASK_INTERVAL = 120  # 每个用户平均每隔几秒问一次
# -----------------------------------------------------------------------


def config():
    return json.loads((RESULTS / "config.json").read_text(encoding="utf-8"))


def percentile(values, p):
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def level_stats(n: int) -> dict:
    cfg = config()
    log = read_eval_log(list_eval_logs(str(HERE / "logs" / f"users-{n:03d}"))[0])
    samples = log.samples
    total = len(samples)
    errors = sum(1 for s in samples if s.error)
    timeouts = sum(1 for s in samples if s.limit and s.limit.type == "time")
    correct = sum(1 for s in samples if s.scores and s.scores["includes"].value == "C")
    times = [s.total_time for s in samples]
    llm_ms = [st["ms"] for s in samples for st in s.metadata.get("steps", []) if st["type"] == "llm"]
    wall = (log.stats.completed_at and log.stats.started_at) and (
        _ts(log.stats.completed_at) - _ts(log.stats.started_at)
    )

    stats = {
        "n": n,
        "samples": total,
        "accuracy": correct / total,
        "errors": errors,
        "timeouts": timeouts,
        "fail_rate": (errors + timeouts) / total,
        "p50": median(times),
        "p95": percentile(times, 0.95),
        "mean": mean(times),
        "llm_step_ms": mean(llm_ms) if llm_ms else None,
        "per_minute": total / wall * 60 if wall else None,
    }
    stats["passed"] = (
        stats["accuracy"] >= cfg["accuracy_min"]
        and stats["p95"] <= cfg["p95_max"]
        and stats["fail_rate"] <= cfg["error_max"]
    )
    return stats


def _ts(value):
    from datetime import datetime

    return datetime.fromisoformat(value).timestamp()


def main():
    cfg = config()
    levels = sorted(int(p.name.split("-")[1]) for p in (HERE / "logs").glob("users-*"))
    rows = [level_stats(n) for n in levels]
    passed = [r for r in rows if r["passed"]]
    best = max(passed, key=lambda r: r["n"]) if passed else None
    (RESULTS / "summary.json").write_text(
        json.dumps({"config": cfg, "levels": rows, "max_users": best and best["n"]}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    table = Table(title=f"容量测试结果（达标线：正确率 ≥ {cfg['accuracy_min']:.0%}，p95 ≤ {cfg['p95_max']:.0f} 秒，"
                        f"出错+超时 ≤ {cfg['error_max']:.0%}）")
    for col in ["同时使用\n人数 N", "题数", "正确率", "出错+超时", "p50 耗时", "p95 耗时",
                "单次模型\n调用耗时", "每分钟\n答完几题", "结果"]:
        table.add_column(col, justify="right")
    for r in rows:
        table.add_row(
            str(r["n"]), str(r["samples"]), f"{r['accuracy']:.0%}", f"{r['fail_rate']:.0%}",
            f"{r['p50']:.1f} 秒", f"{r['p95']:.1f} 秒",
            f"{r['llm_step_ms'] / 1000:.2f} 秒" if r["llm_step_ms"] else "-",
            f"{r['per_minute']:.0f}" if r["per_minute"] else "-",
            "[green]达标[/green]" if r["passed"] else "[red]不达标[/red]",
        )
    console.print(table)

    if best:
        online = best["n"] * ASK_INTERVAL / best["mean"]
        console.print(
            f"\n[bold]最大容量：同时使用 {best['n']} 人[/bold]（这一级每题平均 {best['mean']:.1f} 秒）。"
            f"\n假设每人每 {ASK_INTERVAL} 秒问一次，约合同时在线 [bold]{online:.0f} 人[/bold]"
            f"（= {best['n']} × {ASK_INTERVAL} ÷ {best['mean']:.1f}）。"
        )
    else:
        console.print("\n[red]N = 1 也没有达标：先检查 Agent 本身的正确率和速度。[/red]")
    draw(rows, cfg, best)


def draw(rows, cfg, best):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.family"] = ["Microsoft YaHei", "sans-serif"]
    ink, muted, grid, blue, limit = "#191919", "#666666", "#e6e6e6", "#257de0", "#ec4647"

    x = list(range(len(rows)))
    labels = [str(r["n"]) for r in rows]
    acc = [100 * r["accuracy"] for r in rows]
    p95 = [r["p95"] for r in rows]

    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    for ax in (a, b):
        ax.set_xticks(x, labels)
        ax.set_xlabel("同时使用人数 N", color=muted)
        ax.grid(axis="y", color=grid, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(grid)
        ax.tick_params(colors=muted)
        if best:
            ax.axvspan(-0.5, rows.index(best) + 0.5, color="#257de0", alpha=0.06, linewidth=0)

    a.plot(x, acc, color=blue, linewidth=2, marker="o", markersize=7)
    a.axhline(100 * cfg["accuracy_min"], color=limit, linewidth=1.2, linestyle="--")
    a.annotate(f"达标线 {cfg['accuracy_min']:.0%}", (x[-1], 100 * cfg["accuracy_min"]), xytext=(0, -14),
               textcoords="offset points", ha="right", color=limit, fontsize=9)
    a.set_ylim(0, 105)
    a.set_ylabel("%", color=muted)
    a.set_title("正确率", color=ink, loc="left", fontsize=13)
    for xi, v in zip(x, acc):
        a.annotate(f"{v:.0f}", (xi, v), xytext=(0, 8), textcoords="offset points", ha="center", color=ink, fontsize=9)

    b.plot(x, p95, color=blue, linewidth=2, marker="o", markersize=7)
    b.axhline(cfg["p95_max"], color=limit, linewidth=1.2, linestyle="--")
    b.annotate(f"上限 {cfg['p95_max']:.0f} 秒", (0, cfg["p95_max"]), xytext=(0, 6),
               textcoords="offset points", color=limit, fontsize=9)
    b.set_ylim(0, max(max(p95), cfg["p95_max"]) * 1.2)
    b.set_ylabel("秒", color=muted)
    b.set_title("p95 耗时（95% 的用户等待不超过）", color=ink, loc="left", fontsize=13)
    for xi, v in zip(x, p95):
        b.annotate(f"{v:.1f}", (xi, v), xytext=(0, 8), textcoords="offset points", ha="center", color=ink, fontsize=9)

    title = f"最大容量：同时使用 {best['n']} 人" if best else "没有达标的级别"
    fig.suptitle(f"{title}（浅蓝底色为达标范围）", x=0.01, ha="left", color=ink, fontsize=14)
    fig.tight_layout()
    fig.savefig(RESULTS / "chart.png", facecolor="white")
    console.print(f"图已保存：{RESULTS / 'chart.png'}")


if __name__ == "__main__":
    main()
