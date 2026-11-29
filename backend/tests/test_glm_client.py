"""通过真实的 openai SDK 调用 GlmClient，用假的 HTTP 传输层模拟智谱的响应格式。"""

import json
from collections.abc import Callable

import httpx2
import pytest

from app.agent.client import Finish, GlmClient, LlmError, ReasoningDelta, TextDelta, ToolCall, ToolCalls, Usage
from tests.fakes import collect, make_settings

MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}]

Handler = Callable[[httpx2.Request], httpx2.Response]

USAGE_CHUNK = {"id": "c1", "choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}}


def make_client(handler: Handler, **settings_overrides) -> GlmClient:
    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return GlmClient(make_settings(**settings_overrides), http_client=http_client, max_retries=0)


def sse_response(*chunks: dict) -> httpx2.Response:
    body = "".join(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks)
    body += "data: [DONE]\n\n"
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def delta(content: str | None = None, reasoning: str | None = None, finish: str | None = None) -> dict:
    piece = {}
    if reasoning is not None:
        piece["reasoning_content"] = reasoning
    if content is not None:
        piece["content"] = content
    return {"id": "c1", "choices": [{"index": 0, "delta": piece, "finish_reason": finish}]}


def test_stream_is_parsed_into_events():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return sse_response(
            delta(reasoning="想一想"),
            delta(content="你好"),
            delta(content="！", finish="stop"),
            USAGE_CHUNK,
        )

    # 智谱的流里 finish_reason 在最后一个内容块，usage 在之后的空块里
    events = collect(make_client(handler).stream(MESSAGES))

    assert events == [
        ReasoningDelta("想一想"),
        TextDelta("你好"),
        TextDelta("！"),
        Finish("stop"),
        Usage(12, 3, 15),
    ]
    assert captured["url"] == "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    assert captured["auth"] == "Bearer test-key"
    # 请求体的关键字段与 docs/DESIGN.md 5.2 节约定的调用方式一致
    assert captured["body"]["model"] == "glm-5.4"
    assert captured["body"]["stream"] is True
    assert captured["body"]["thinking"] == {"type": "enabled"}
    assert captured["body"]["max_tokens"] == 65536
    assert captured["body"]["temperature"] == 1.0
    assert captured["body"]["messages"] == MESSAGES


def test_request_follows_model_settings():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return sse_response(delta(content="ok", finish="stop"))

    client = make_client(
        handler,
        glm_model="glm-4.7-flash",
        glm_thinking="disabled",
        glm_max_tokens=4096,
        glm_temperature=0.5,
    )
    collect(client.stream(MESSAGES))

    assert captured["body"]["model"] == "glm-4.7-flash"
    assert captured["body"]["thinking"] == {"type": "disabled"}
    assert captured["body"]["max_tokens"] == 4096
    assert captured["body"]["temperature"] == 0.5


def test_max_tokens_is_omitted_when_unset():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return sse_response(delta(content="ok", finish="stop"))

    collect(make_client(handler, glm_max_tokens=None).stream(MESSAGES))

    assert "max_tokens" not in captured["body"]


@pytest.mark.parametrize(
    ("thinking", "expected"),
    [("enabled", {"type": "enabled"}), ("disabled", {"type": "disabled"}), ("default", None)],
)
def test_thinking_parameter_follows_settings(thinking: str, expected: dict | None):
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return sse_response(delta(content="ok", finish="stop"))

    collect(make_client(handler, glm_thinking=thinking).stream(MESSAGES))
    assert captured["body"].get("thinking") == expected


def test_missing_usage_chunk_is_tolerated():
    client = make_client(lambda request: sse_response(delta(content="ok", finish="stop")))
    assert collect(client.stream(MESSAGES)) == [TextDelta("ok"), Finish("stop")]


@pytest.mark.parametrize(
    ("status", "payload", "code"),
    [
        (401, {"error": {"code": "1000", "message": "Authentication Failure"}}, "unauthorized"),
        (429, {"error": {"code": "1302", "message": "Your account reached maximum request"}}, "rate_limited"),
        (400, {"error": {"code": "1301", "message": "系统检测到输入内容存在安全风险"}}, "content_filtered"),
        (400, {"error": {"code": 1211, "message": "model not exist"}}, "bad_request"),
        (503, {"error": {"message": "service unavailable"}}, "upstream_error"),
    ],
)
def test_http_errors_are_translated(status: int, payload: dict, code: str):
    client = make_client(lambda request: httpx2.Response(status, json=payload))
    with pytest.raises(LlmError) as info:
        collect(client.stream(MESSAGES))
    assert info.value.code == code
    assert info.value.message


def test_rejected_request_includes_the_upstream_message():
    payload = {"error": {"code": "1211", "message": "model not exist"}}
    client = make_client(lambda request: httpx2.Response(400, json=payload))
    with pytest.raises(LlmError) as info:
        collect(client.stream(MESSAGES))
    assert info.value.code == "bad_request"
    assert info.value.message == "请求被模型服务拒绝（上游错误码 1211：model not exist）"


def test_server_error_includes_the_status_code():
    payload = {"error": {"message": "service unavailable"}}
    client = make_client(lambda request: httpx2.Response(503, json=payload))
    with pytest.raises(LlmError) as info:
        collect(client.stream(MESSAGES))
    assert info.value.message == "模型服务返回错误（HTTP 503，service unavailable）"


def test_quota_error_explains_the_real_reason():
    # 同样是 429，额度不足和请求太快的原因不同，不能笼统地提示"稍后重试"
    payload = {"error": {"code": "1113", "message": "余额不足或无可用资源包,请充值。"}}
    client = make_client(lambda request: httpx2.Response(429, json=payload))
    with pytest.raises(LlmError) as info:
        collect(client.stream(MESSAGES))
    assert info.value.code == "rate_limited"
    assert info.value.message == "模型服务账户额度不足，请充值或更换模型（上游错误码 1113：余额不足或无可用资源包,请充值。）"


def test_unknown_rate_limit_code_falls_back_to_a_generic_message():
    payload = {"error": {"code": "9999", "message": "slow down"}}
    client = make_client(lambda request: httpx2.Response(429, json=payload))
    with pytest.raises(LlmError) as info:
        collect(client.stream(MESSAGES))
    assert info.value.message == "请求被模型服务限流，请稍后重试（上游错误码 9999：slow down）"


def test_authentication_error_includes_the_upstream_detail():
    payload = {"error": {"code": "1000", "message": "Authentication Failure"}}
    client = make_client(lambda request: httpx2.Response(401, json=payload))
    with pytest.raises(LlmError) as info:
        collect(client.stream(MESSAGES))
    assert info.value.message == "API Key 无效或已失效（上游错误码 1000：Authentication Failure）"


def test_connection_failure():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("boom", request=request)

    with pytest.raises(LlmError) as info:
        collect(make_client(handler).stream(MESSAGES))
    assert info.value.code == "network_error"


def test_timeout():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(LlmError) as info:
        collect(make_client(handler).stream(MESSAGES))
    assert info.value.code == "timeout"

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "加载一个 skill",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
        },
    }
]


def tool_chunk(index=0, id=None, name=None, arguments=None, finish=None) -> dict:
    """流里带 tool_calls 的一个数据块。智谱通常一次给全，这里允许拆开来测拼接。"""
    call: dict = {"index": index, "type": "function"}
    if id is not None:
        call["id"] = id
    function = {}
    if name is not None:
        function["name"] = name
    if arguments is not None:
        function["arguments"] = arguments
    if function:
        call["function"] = function
    return {"id": "c1", "choices": [{"index": 0, "delta": {"tool_calls": [call]}, "finish_reason": finish}]}


def test_tools_are_sent_with_the_request():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return sse_response(delta(content="ok", finish="stop"))

    collect(make_client(handler).stream(MESSAGES, TOOLS))

    assert captured["body"]["tools"] == TOOLS


def test_tools_are_left_out_when_none_are_given():
    captured = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = json.loads(request.content)
        return sse_response(delta(content="ok", finish="stop"))

    collect(make_client(handler).stream(MESSAGES))

    assert "tools" not in captured["body"]


def test_tool_calls_are_assembled_from_streamed_pieces():
    client = make_client(
        lambda request: sse_response(
            tool_chunk(id="call_1", name="load_", arguments=""),
            tool_chunk(name="skill", arguments='{"na'),
            tool_chunk(arguments='me": "a"}', finish="tool_calls"),
            USAGE_CHUNK,
        )
    )

    events = collect(client.stream(MESSAGES, TOOLS))

    assert events == [
        Finish("tool_calls"),
        Usage(12, 3, 15),
        ToolCalls([ToolCall(id="call_1", name="load_skill", arguments='{"name": "a"}')]),
    ]


def test_parallel_tool_calls_are_kept_apart():
    both = {
        "id": "c1",
        "choices": [
            {
                "index": 0,
                "delta": {
                    "tool_calls": [
                        {"index": 1, "id": "call_b", "type": "function", "function": {"name": "search_skills", "arguments": '{"query":"x"}'}},
                        {"index": 0, "id": "call_a", "type": "function", "function": {"name": "load_skill", "arguments": '{"name":"a"}'}},
                    ]
                },
                "finish_reason": "tool_calls",
            }
        ],
    }

    events = collect(make_client(lambda request: sse_response(both)).stream(MESSAGES, TOOLS))

    [calls] = [event for event in events if isinstance(event, ToolCalls)]
    assert calls.calls == [
        ToolCall(id="call_a", name="load_skill", arguments='{"name":"a"}'),
        ToolCall(id="call_b", name="search_skills", arguments='{"query":"x"}'),
    ]


def test_missing_call_ids_are_generated():
    client = make_client(lambda request: sse_response(tool_chunk(name="load_skill", arguments='{"name":"x"}')))

    events = collect(client.stream(MESSAGES, TOOLS))

    assert events[-1] == ToolCalls([ToolCall(id="call_0", name="load_skill", arguments='{"name":"x"}')])


def test_no_tool_calls_event_without_tool_calls():
    client = make_client(lambda request: sse_response(delta(content="ok", finish="stop")))

    assert not [event for event in collect(client.stream(MESSAGES, TOOLS)) if isinstance(event, ToolCalls)]
