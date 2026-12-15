"""demo-03：对比三种判分方式  同一份回答，谁判得准？"""

from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.scorer import includes, match, model_graded_qa
from inspect_ai.solver import solver


# 1. Solver：不调用模型，直接填入事先写好的回答
#    回答固定，正确判定就是已知的，这样才能检验判分方式本身准不准
@solver
def fixed_answer():
    async def solve(state, generate):
        state.output.completion = state.metadata["answer"]
        return state

    return solve


SKY = "天空为什么是蓝色的？"
SKY_TARGET = "大气对波长较短的蓝光散射更强（瑞利散射）"


@task
def compare_scorers():
    return Task(
        # 2. Dataset：id 里写明了人工认定的正确判定
        dataset=[
            Sample(
                id="1-应判对",
                input="17 + 25 等于多少？",
                target="42",
                metadata={"answer": "答案是 42"},
            ),
            Sample(
                id="2-应判对",
                input="水的化学式是什么？",
                target="H2O",
                metadata={"answer": "H₂O"},
            ),
            Sample(
                id="3-应判错",
                input="日本的首都是哪里？",
                target="东京",
                metadata={"answer": "不是东京，是大阪。"},
            ),
            Sample(
                id="4-应判对",
                input=SKY,
                target=SKY_TARGET,
                metadata={"answer": "阳光进入大气后，蓝光更容易被空气分子散射到四面八方。"},
            ),
            Sample(
                id="5-应判错",
                input=SKY,
                target=SKY_TARGET,
                metadata={"answer": "因为天空反射了海洋的颜色。"},
            ),
        ],
        solver=fixed_answer(),
        # 3. Scorer：三种方式给同一份回答判分
        scorer=[
            includes(),  # 回答里包含标准答案就算对
            match(),  # 回答以标准答案结尾才算对
            model_graded_qa(),  # 让模型当裁判，理解含义后判断
        ],
    )
