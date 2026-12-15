"""demo-06：Inspect 任务 —— 通过 HTTP 调用 Agent 服务（方式 B）

每个 sample 就是一个用户问一个问题。同时跑几个 sample（--max-samples N），就是几个人同时在用。

单独运行（N = 4）：
  inspect eval capacity_task.py --model none --max-samples 4
"""

import time

import httpx
from inspect_ai import Task, task
from inspect_ai.dataset import json_dataset
from inspect_ai.log import transcript
from inspect_ai.model import ChatMessageAssistant, ModelOutput
from inspect_ai.scorer import includes
from inspect_ai.solver import solver

DEFAULT_URL = "http://localhost:3000/api/chat"


# 接入层：把题目发给 Agent 服务，收回答案
#   换成你的 Next.js 服务时，按它的接口改这里的请求体和取答案的字段
@solver
def http_agent(url: str = DEFAULT_URL, timeout: float = 120):
    async def solve(state, generate):
        started = time.monotonic()
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json={"message": state.input_text})
        elapsed = time.monotonic() - started

        data = response.json()
        if response.status_code != 200 or "answer" not in data:
            # 抛出异常：这道题记为“出错”，不影响其他题继续跑
            raise RuntimeError(f"服务返回 {response.status_code}: {data.get('error', data)}")

        answer = data["answer"]
        state.output = ModelOutput.from_content(model="agent-service", content=answer)
        state.messages.append(ChatMessageAssistant(content=answer))

        # 服务返回的每一步耗时（切片），记进日志，inspect view 里能看到
        state.metadata["http_seconds"] = elapsed
        state.metadata["steps"] = data.get("steps", [])
        transcript().info({"HTTP 总耗时（秒）": round(elapsed, 3), "服务内部每一步": data.get("steps", [])})
        return state

    return solve


@task
def capacity(url: str = DEFAULT_URL, questions: str = "questions.jsonl"):
    return Task(
        dataset=json_dataset(questions),
        solver=http_agent(url),
        scorer=includes(),
        # 压力大时有题目出错是正常现象，要记下来，而不是让整轮测试中止
        fail_on_error=False,
    )
