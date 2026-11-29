"""用智谱的分词接口校准本地的 token 估算。

智谱的模型分词器没有公开，app/skills/tokens.py 里的系数是实测得到的。这个脚本把几段
已知内容的文本发给分词接口，打印实测值、估算值和偏差，用来验证或重新确定系数。

用法（在 backend/ 目录下，需要 backend/.env 里配置了 GLM_API_KEY）：

    python -m scripts.calibrate_tokens            # 默认模型 glm-5.3-flash
    python -m scripts.calibrate_tokens glm-4.5-flash

分词接口按 model 参数分词，不同模型的结果可能略有差异。
"""

import sys
from collections.abc import Callable

import httpx2

from app.config import PROJECT_ROOT, Settings
from app.skills.registry import load_snapshot
from app.skills.tokens import estimate_tokens

TOKENIZER_URL = "https://open.bigmodel.cn/api/paas/v4/tokenizer"

ENGLISH = (
    "Language models assign probabilities to sequences of tokens. A tokenizer splits raw text into these "
    "units, and the choice of tokenizer decides how many tokens a given sentence needs. Different vendors "
    "use different vocabularies, so the same text can cost a different number of tokens on each platform. "
)


def real_tokens(client: httpx2.Client, text: str, model: str) -> int:
    body = {"model": model, "messages": [{"role": "user", "content": text}]}
    response = client.post(TOKENIZER_URL, json=body)
    response.raise_for_status()
    return response.json()["usage"]["prompt_tokens"]


def main(model: str) -> None:
    settings = Settings()
    if not settings.api_key_configured:
        sys.exit("没有配置 GLM_API_KEY")
    snapshot = load_snapshot(settings.skill_sources, PROJECT_ROOT)
    descriptions = "".join(skill.description for skill in snapshot.skills)
    names = " ".join(skill.name for skill in snapshot.skills)

    samples: list[tuple[str, Callable[[], str]]] = [
        ("仓库里的 skill 描述（纯中文）", lambda: descriptions),
        ("仓库里的 skill 名字（英文标识符）", lambda: names),
        ("英文句子", lambda: ENGLISH),
        ("完整的 skill 索引（混合）", lambda: snapshot.index.text),
    ]

    with httpx2.Client(
        timeout=60, headers={"Authorization": f"Bearer {settings.glm_api_key.strip()}"}
    ) as client:
        # 消息模板自身也占 token，先量出来再扣除
        baseline = real_tokens(client, "x", model)
        print(f"模型 {model}，消息模板自身的开销 {baseline} tokens\n")
        print(f"{'样本':<28}{'估算':>8}{'实测':>8}{'偏差':>9}")
        for label, get_text in samples:
            text = get_text()
            if not text:
                continue
            estimated = estimate_tokens(text)
            measured = real_tokens(client, text, model) - baseline
            gap = f"{(estimated - measured) / measured:+.1%}"
            print(f"{label:<28}{estimated:>8}{measured:>8}{gap:>9}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "glm-5.3-flash")
