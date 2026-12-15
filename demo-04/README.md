# demo-04：压力下的 Agent 评测

GuideLLM 在 WSL 里不断向本地模型发请求，制造背景压力；Inspect AI 同时跑 demo-02 的订单 Agent，记录每一步的耗时和对错。最后对比有压力和无压力两次评测的结果。

- **Inspect AI**：判断 Agent 答得对不对，并记录每一步（切片）的耗时
- **GuideLLM**：衡量模型服务在压力下的延迟和吞吐

> 图是用 Mermaid 写的。在 VSCode 里按 `Ctrl+Shift+P`，执行 `Mermaid: Preview` 查看；推送到 GitHub 后也会自动显示成图。

---

## 1. 架构图

```mermaid
flowchart LR
    subgraph WIN["Windows 主机"]
        RUN["run_demo.py<br/>编排脚本"]
        subgraph INS["Inspect AI（项目 .venv）"]
            AGENT["demo-02/agent.py<br/>react() 循环"]
            TOOLS["get_order / get_price<br/>在本进程内执行"]
            AGENT <--> TOOLS
        end
        OLLAMA[("Ollama :11434<br/>gemma4:e2b-it-qat<br/>同一个模型、同一块显卡")]
        LOGS[/"logs/baseline<br/>logs/load<br/>（.eval 日志）"/]
        CMP["compare.py<br/>对比脚本"]
    end

    subgraph WSL["WSL Ubuntu（镜像网络，localhost 与 Windows 共用）"]
        GL["GuideLLM<br/>2 路并发 · 180 秒"]
    end

    JSON[/"results/guidellm.json"/]

    RUN -- "① ③ inspect eval" --> AGENT
    RUN -- "② wsl.exe 启动" --> GL
    RUN -- "④ 最后调用" --> CMP

    AGENT -- "Agent 请求<br/>/v1/chat/completions" --> OLLAMA
    GL -- "背景请求（随机文本）<br/>/v1/chat/completions" --> OLLAMA

    AGENT -- "每一步的时间戳和耗时" --> LOGS
    GL -- "经 /mnt/c 写入" --> JSON

    LOGS --> CMP
    JSON --> CMP

    style OLLAMA fill:#ffd84a,stroke:#101418,color:#101418
```

**关键点**：两条请求流汇入同一个 Ollama（黄色）。Inspect 只知道自己每一步慢了多少，GuideLLM 只知道服务整体有多忙；`compare.py` 用两份记录里的时间戳，确认 Inspect 的模型调用确实发生在加压期间，再把两边的结果放在一起看。

---

## 2. 调用时序图（整个 demo）

```mermaid
sequenceDiagram
    autonumber
    participant R as run_demo.py
    participant I as Inspect AI
    participant O as Ollama
    participant G as GuideLLM（WSL）
    participant C as compare.py

    Note over R,O: 阶段 1：无压力
    R->>I: inspect eval agent.py --epochs 2 --log-dir logs/baseline
    loop 3 道题 × 2 遍，每题约 3 轮
        I->>O: chat/completions
        O-->>I: 回答或 tool_calls
    end
    I-->>R: 结束，写出 logs/baseline/*.eval

    Note over R,G: 阶段 2：开始加压
    R->>G: wsl.exe 启动 guidellm run（后台运行）
    activate G
    loop 180 秒内始终保持 2 个请求在途
        G->>O: chat/completions（随机文本）
        O-->>G: 流式回答
    end
    R->>R: 等待 20 秒，让压力稳定

    Note over R,O: 阶段 3：有压力
    R->>I: inspect eval agent.py --epochs 2 --log-dir logs/load
    loop 3 道题 × 2 遍（和 GuideLLM 的请求争抢 Ollama）
        I->>O: chat/completions
        O-->>I: 回答或 tool_calls（明显变慢）
    end
    I-->>R: 结束，写出 logs/load/*.eval

    R->>G: 等待它跑满 180 秒
    G-->>R: 写出 results/guidellm.json
    deactivate G

    Note over R,C: 阶段 4：对比
    R->>C: python compare.py
    C->>C: 读取两份 .eval 和 guidellm.json，按时间戳对齐
    C-->>R: 输出 3 张对比表
```

---

## 3. 单道题内部的调用图（一个“切片”是什么）

以第 2 题“订单 A002 的总金额是多少元？”为例。每一次模型调用、每一次工具调用都是一个切片，Inspect 会记录它的开始时间和耗时。

```mermaid
sequenceDiagram
    autonumber
    participant S as react()（Inspect 内）
    participant O as Ollama
    participant T as 工具（Python 函数）

    S->>O: 切片 1：模型调用（system + 题目 + 工具清单）
    O-->>S: tool_calls: get_order("A002")
    S->>T: 切片 2：执行 get_order
    T-->>S: 显示器，数量 3

    S->>O: 切片 3：模型调用（附上工具结果）
    O-->>S: tool_calls: get_price("显示器")
    S->>T: 切片 4：执行 get_price
    T-->>S: 1480

    S->>O: 切片 5：模型调用
    O-->>S: tool_calls: submit("4440")
    S->>T: 切片 6：执行 submit，结束循环
```

实测耗时（第 1 遍）：

| 切片 | 步骤 | 无压力 | 有压力 |
|---|---|---|---|
| 1 | 模型调用 | 9.56 秒 | 29.33 秒 |
| 2 | 工具 get_order | 0.00 秒 | 0.00 秒 |
| 3 | 模型调用 | 11.92 秒 | 33.59 秒 |
| 4 | 工具 get_price | 0.00 秒 | 0.00 秒 |
| 5 | 模型调用 | 13.30 秒 | 34.44 秒 |
| 6 | 工具 submit | 0.00 秒 | 0.00 秒 |

时间几乎全花在模型调用上，压力只影响这一部分。

---

## 4. 数据流：谁写、谁读

```mermaid
flowchart LR
    I["Inspect AI"] -- 写 --> B[/"logs/baseline/*.eval"/]
    I -- 写 --> L[/"logs/load/*.eval"/]
    G["GuideLLM"] -- 写 --> J[/"results/guidellm.json"/]
    G -- 写 --> GLOG[/"results/guidellm.log<br/>运行日志，排查问题用"/]
    R["run_demo.py"] -- 写 --> M[/"results/run_meta.json<br/>各阶段的开始、结束时间"/]

    B --> C["compare.py"]
    L --> C
    J --> C
    B --> V["inspect view<br/>逐题查看"]
    L --> V
```

| 文件 | 内容 | 怎么看 |
|---|---|---|
| `logs/baseline/*.eval` | 无压力评测：每题的回答、得分和每一步的耗时 | `inspect view --log-dir logs\baseline` |
| `logs/load/*.eval` | 有压力评测，内容同上 | `inspect view --log-dir logs\load` |
| `results/guidellm.json` | GuideLLM 的全部统计：延迟、首 token 时间、吞吐等 | `python compare.py` |
| `results/guidellm.log` | GuideLLM 的运行输出 | 出错时打开看 |
| `results/run_meta.json` | 各阶段的开始、结束时间 | 直接打开 |

---

## 5. 文件说明

| 文件 | 作用 |
|---|---|
| [run_demo.py](run_demo.py) | 编排脚本，按顺序执行 4 个阶段 |
| [compare.py](compare.py) | 读取结果，输出 3 张对比表 |
| [architecture.html](architecture.html) | 网页版架构图和实测结果 |
| [../demo-02/agent.py](../demo-02/agent.py) | 被测的订单 Agent（直接复用，没有复制） |

`run_demo.py` 顶部的可调参数：

| 参数 | 默认值 | 含义 |
|---|---|---|
| `MODEL` | `gemma4:e2b-it-qat` | Ollama 里的模型名 |
| `EPOCHS` | `2` | 每道题考几遍 |
| `LOAD_STREAMS` | `2` | GuideLLM 同时保持几个请求，相当于几个背景用户 |
| `LOAD_SECONDS` | `180` | 加压时长，必须比有压力那次评测更长 |
| `WARMUP_SECONDS` | `20` | GuideLLM 启动后等多久再开始评测 |

---

## 6. 运行

```powershell
cd c:\ntt-data\inspect-ai-demo\demo-04
..\.venv\Scripts\activate
python run_demo.py      # 全程约 4 分钟
python compare.py       # 只重看对比结果，不重跑
```

## 7. 实测结果（2026-12-15，一次运行）

| 指标 | 无压力 | 有压力 |
|---|---|---|
| 结果正确（includes） | 6/6 | 6/6 |
| 过程正确（used_tools） | 6/6 | 6/6 |
| 每道题平均耗时 | 34.1 秒 | 99.0 秒 |
| 每次模型调用平均耗时 | 11.2 秒 | **32.9 秒** |
| 最慢的一次模型调用 | 18.8 秒 | 37.7 秒 |

GuideLLM 在 2 路并发下：单个请求平均 23.4 秒，首 token 时间 13.2 秒，每秒输出 84.5 个 token。

**结论**：有压力时每一步慢了约 3 倍，但 Agent 的答案和过程都没有变差。这次运行的加压时长是 300 秒，现已改为 180 秒；模型每次回答不同，数字会有浮动。

---

## 8. 环境准备和注意事项

| 问题 | 处理方式 |
|---|---|
| GuideLLM 不能在 Windows 上运行（工作进程用了 Linux 才有的管道操作） | 装在 WSL Ubuntu 的 `~/guidellm-venv` 里 |
| WSL 默认访问不到 Windows 上的 Ollama | `%USERPROFILE%\.wslconfig` 里设置 `networkingMode=mirrored`。删掉这行并执行 `wsl --shutdown` 即可撤销 |
| Ollama 没有 `/health` 地址，GuideLLM 启动检查会失败 | 设置 `validate_backend=false` 跳过检查 |
| GuideLLM 需要 Hugging Face 分词器来生成随机文本，Ollama 的模型名不能用 | 借用公开的 `Qwen/Qwen3-4B` 分词器，token 数会有少量偏差 |
| `max_tokens=150` 限不住 Gemma 的思考内容 | 实际每个请求输出约 1,400 个 token，压力比参数看起来更大 |
