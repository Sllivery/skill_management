"""token 数的本地估算。

GLM 的分词器没有公开，本地算不出精确值，这里按字符类型估算。系数来自 2026-11-29 对智谱
分词接口（POST /paas/v4/tokenizer，模型 glm-5.3-flash）的实测，可以用 scripts/calibrate_tokens.py 重新验证：

    类别            每个 token 的字符数    说明
    汉字、假名、韩文    约 1.56            与智谱官方说的"token 与字数约 1 : 1.6"吻合
    字母、数字          5                  连字符、下划线夹在中间时和字母算作一类
    标点、符号          1                  每个标点基本就是一个 token
    空格               不计                通常和相邻的词合并成一个 token
    换行               每个换行 1 个

估算值用于展示和预算控制。每轮对话的真实用量以接口返回的 usage 为准。
"""

import math
import re

# 每个字符折合多少个 token
CJK_TOKENS_PER_CHAR = 0.64
WORD_TOKENS_PER_CHAR = 0.2

# 汉字、日文假名、韩文，以及扩展区里的表意文字
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002ebea\U00030000-\U0003134a]")
# 字母、数字，以及夹在它们之间的连字符和下划线。单独出现的连字符（例如列表符号）按标点算
_WORD = re.compile(r"[A-Za-z0-9]|(?<=[A-Za-z0-9])[-_](?=[A-Za-z0-9])")


def count_cjk(text: str) -> int:
    return len(_CJK.findall(text))


def estimate_tokens(text: str) -> int:
    """估算一段文本的 token 数，向上取整。"""
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    rest = _CJK.sub("", text)
    words = len(_WORD.findall(rest))
    newlines = rest.count("\n")
    # 空格不计，剩下的非字母数字字符都按标点算，每个 1 个 token
    punctuation = sum(1 for char in rest if not char.isspace()) - words
    return math.ceil(cjk * CJK_TOKENS_PER_CHAR + words * WORD_TOKENS_PER_CHAR + punctuation + newlines)
