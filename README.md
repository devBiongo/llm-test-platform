# llm-test-platform

用 [Inspect AI](https://inspect.aisi.org.uk/) 和 [GuideLLM](https://github.com/vllm-project/guidellm) 测试 LLM 和 Agent：从最简单的问答评测开始，逐步做到“最多支持多少人同时使用”的容量测试。所有 demo 都使用本机的 Ollama。

## 目录

| demo | 学什么 |
|---|---|
| [demo-01](demo-01/hello.py) | 最基础的评测：题目 → 答题 → 判分 |
| [demo-02](demo-02/agent.py) | Agent 评测：模型自己调用工具、分几步完成任务，同时检查结果和过程 |
| [demo-03](demo-03/scorers.py) | 判分方式对比：`includes`、`match`、让模型当裁判 |
| [demo-04](demo-04/README.md) | GuideLLM 加压的同时跑 Agent 评测，对比有无压力时的速度和正确率 |
| demo-05 | GuideLLM 按请求速率逐级加压（只跑了前两级就中止，代码保留） |
| [demo-06](demo-06/README.md) | **容量测试**：用 Agent 服务本身当“用户”，逐级增加同时使用人数，找出精度和等待时间都达标的最大人数 |

整体思路见 [压测与评测说明书.md](压测与评测说明书.md)。

## 准备

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install inspect-ai openai matplotlib
copy .env.example .env
ollama pull gemma4:e2b-it-qat
```

运行 demo-01：

```powershell
cd demo-01
inspect eval hello.py
inspect view
```

demo-04、demo-05 还需要在 WSL 里安装 GuideLLM，demo-06 还需要 Node.js，详见各自的 README。
