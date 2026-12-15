"""demo-04：对比无压力和有压力两次评测

读取三份记录：
  logs/baseline/  Inspect 无压力评测日志
  logs/load/      Inspect 有压力评测日志
  results/guidellm.json  GuideLLM 压测结果
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from inspect_ai.log import list_eval_logs, read_eval_log
from rich.console import Console
from rich.table import Table

HERE = Path(__file__).resolve().parent
console = Console()


def latest_log(name):
    logs = list_eval_logs(str(HERE / "logs" / name))
    return read_eval_log(logs[0]) if logs else None


def model_calls(log):
    """所有模型调用（切片）"""
    return [e for s in log.samples for e in s.events if e.event == "model"]


def accuracy(log, scorer):
    values = [s.scores[scorer].value == "C" for s in log.samples]
    return f"{sum(values)}/{len(values)}"


def inspect_summary(base, load):
    table = Table(title="① Inspect：Agent 的质量和速度（每个模型调用 = 一个切片）")
    table.add_column("指标")
    table.add_column("无压力", justify="right")
    table.add_column("有压力", justify="right")
    rows = [
        ("结果正确（includes）", lambda l: accuracy(l, "includes")),
        ("过程正确（used_tools）", lambda l: accuracy(l, "used_tools")),
        ("每道题平均耗时", lambda l: f"{mean(s.total_time for s in l.samples):.1f} 秒"),
        ("模型调用次数", lambda l: str(len(model_calls(l)))),
        ("每次模型调用平均耗时", lambda l: f"{mean(e.working_time for e in model_calls(l)):.1f} 秒"),
        ("最慢的一次模型调用", lambda l: f"{max(e.working_time for e in model_calls(l)):.1f} 秒"),
        ("出错的题目", lambda l: str(sum(1 for s in l.samples if s.error))),
    ]
    for name, fn in rows:
        table.add_row(name, fn(base), fn(load) if load else "-")
    console.print(table)


def guidellm_summary(bench):
    m = bench["metrics"]
    get = lambda key: m[key]["successful"]["mean"]
    totals = m["request_totals"]
    table = Table(title="② GuideLLM：模型服务在压力下的表现")
    table.add_column("指标")
    table.add_column("数值", justify="right")
    table.add_row("背景并发数", str(bench["config"]["strategy"]["streams"]))
    table.add_row("加压时长", f"{bench['duration']:.0f} 秒")
    table.add_row("完成 / 未完成 / 出错", f"{totals['successful']} / {totals['incomplete']} / {totals['errored']}")
    table.add_row("单个请求平均耗时", f"{get('request_latency'):.1f} 秒")
    table.add_row("首 token 时间（含思考）", f"{get('time_to_first_token_ms') / 1000:.1f} 秒")
    table.add_row("首个正式输出时间（思考结束后）", f"{get('time_to_first_output_token_ms') / 1000:.1f} 秒")
    table.add_row("每秒输出 token", f"{m['output_tokens_per_second']['successful']['mean']:.1f}")
    console.print(table)


def slices(sample):
    """一道题的每一步：模型调用和工具调用"""
    for e in sample.events:
        if e.event == "model":
            yield "模型调用", e.working_time
        elif e.event == "tool":
            yield f"工具 {e.function}", e.working_time


def slice_detail(base, load):
    pick = lambda log: next(s for s in log.samples if s.id == 2 and s.epoch == 1)
    a, b = list(slices(pick(base))), list(slices(pick(load)))
    table = Table(title="③ 切片明细：第 2 题（A002 总金额）第 1 遍的每一步")
    table.add_column("#", justify="right")
    table.add_column("无压力：步骤")
    table.add_column("耗时", justify="right")
    table.add_column("有压力：步骤")
    table.add_column("耗时", justify="right")
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else ("", None)
        y = b[i] if i < len(b) else ("", None)
        fmt = lambda t: "" if t is None else f"{t:.2f} 秒"
        table.add_row(str(i + 1), x[0], fmt(x[1]), y[0], fmt(y[1]))
    console.print(table)


def overlap(load, bench):
    """确认有压力那次的模型调用，确实发生在 GuideLLM 加压期间"""
    start = datetime.fromtimestamp(bench["start_time"], timezone.utc)
    end = datetime.fromtimestamp(bench["end_time"], timezone.utc)
    calls = model_calls(load)
    inside = sum(1 for e in calls if start <= e.timestamp and e.completed <= end)
    console.print(f"有压力那次的 {len(calls)} 次模型调用中，{inside} 次完全处在 GuideLLM 加压期间。")


def main():
    base, load = latest_log("baseline"), latest_log("load")
    if base is None:
        console.print("没有找到评测日志，请先运行 python run_demo.py")
        return
    inspect_summary(base, load)

    gl_file = HERE / "results" / "guidellm.json"
    bench = json.loads(gl_file.read_text(encoding="utf-8"))["benchmarks"][0] if gl_file.exists() else None
    if bench:
        guidellm_summary(bench)
    if load:
        slice_detail(base, load)
        if bench:
            overlap(load, bench)


if __name__ == "__main__":
    main()
