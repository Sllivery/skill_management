from app.skills.tokens import count_cjk, estimate_tokens


def han(count: int) -> str:
    return "剧" * count


def test_empty_text_is_zero():
    assert estimate_tokens("") == 0


def test_han_characters_use_the_measured_ratio():
    # 实测：156 个汉字约 100 个 token
    assert estimate_tokens(han(156)) == 100
    assert estimate_tokens(han(25)) == 16


def test_real_measurement_for_chinese_with_punctuation():
    # 2026-11-29 智谱分词接口（glm-5.3-flash）的实测：364 个汉字加 42 个全角标点是 275 个 token
    text = han(364) + "，" * 30 + "。" * 12
    assert estimate_tokens(text) == 275
    assert count_cjk(text) == 364


def test_english_words_are_about_five_characters_per_token():
    assert estimate_tokens("a" * 5) == 1
    assert estimate_tokens("a" * 11) == 3


def test_spaces_are_free_but_punctuation_and_newlines_cost_one():
    assert estimate_tokens("hello world") == 2
    assert estimate_tokens("hello, world!") == 4
    assert estimate_tokens("hello\nworld") == 3
    assert estimate_tokens("   ") == 0


def test_hyphens_inside_identifiers_count_as_word_characters():
    # 实测：8 个带连字符的 skill 名字共 165 个字符，是 35 个 token
    names = "short-drama-character short-drama-compliance short-drama-dialogue short-drama-hook short-drama-outline short-drama-script short-drama-shooting-plan short-drama-title"
    assert len(names) == 165
    assert abs(estimate_tokens(names) - 35) <= 4


def test_mixed_text():
    # 3 个汉字、5 个字母、2 个标点、1 个换行：1.92 + 1 + 2 + 1 = 5.92，向上取整
    assert estimate_tokens("- 技能: hello\n") == 6


def test_a_lone_hyphen_is_punctuation_not_part_of_a_word():
    assert estimate_tokens("- a") == 2  # 列表符号 1 个，字母 0.2 个，空格不计
    assert estimate_tokens("a-b") == 1  # 夹在字母之间的连字符和字母算作一类
