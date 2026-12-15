"""demo-01：最基础的评测模式  Dataset -> Solver -> Scorer"""

from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.scorer import includes
from inspect_ai.solver import generate


@task
def hello():
    return Task(
        # 1. Dataset：考题。input 是发给模型的问题，target 是标准答案
        dataset=[
            Sample(input="日本的首都是哪里？只回答城市名。", target="东京"),
            Sample(input="17 + 25 等于多少？只回答数字。", target="42"),
            Sample(input="水的化学式是什么？只回答化学式。", target="H2O"),
            Sample(input="单词 strawberry 里有几个字母 r？只回答数字。", target="3"),
            Sample(input="347 * 86 等于多少？只回答数字。", target="29842"),
        ],
        # 2. Solver：怎么答题。generate() 就是直接调用一次模型
        solver=generate(),
        # 3. Scorer：怎么判分。includes() 检查回答里是否包含 target
        scorer=includes(),
    )
