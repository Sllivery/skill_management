from types import SimpleNamespace

from app.agent.client import Finish, LlmError, TextDelta, Usage
from app.agent.prompt import BASE_SYSTEM_PROMPT
from app.api.chat import get_llm_client
from tests.app_helpers import make_test_client
from tests.fakes import FakeClient, make_settings, parse_sse

HI = [{"role": "user", "content": "hi"}]


def ask(client, messages=None):
    """发送一轮对话，返回响应对象和完整的 SSE 文本。"""
    with client.stream("POST", "/api/chat", json={"messages": messages or HI}) as response:
        return response, "".join(response.iter_text())


def test_health_reports_key_state():
    response = make_test_client(make_settings()).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model": "glm-5.4", "api_key_configured": True}


def test_missing_api_key_is_reported_before_the_stream_starts():
    client = make_test_client(make_settings(glm_api_key=""))
    response = client.post("/api/chat", json={"messages": HI})
    assert response.status_code == 500
    assert "GLM_API_KEY" in response.json()["detail"]


def test_empty_conversation_is_rejected():
    client = make_test_client(make_settings(), FakeClient([]))
    assert client.post("/api/chat", json={"messages": []}).status_code == 422


def test_last_message_must_come_from_the_user():
    client = make_test_client(make_settings(), FakeClient([]))
    body = {"messages": [*HI, {"role": "assistant", "content": "hello"}]}
    assert client.post("/api/chat", json=body).status_code == 422


def test_unknown_role_is_rejected():
    client = make_test_client(make_settings(), FakeClient([]))
    assert client.post("/api/chat", json={"messages": [{"role": "system", "content": "hi"}]}).status_code == 422


def test_reply_is_streamed_as_sse_events():
    fake = FakeClient([TextDelta("你"), TextDelta("好"), Usage(10, 2, 12), Finish("stop")])
    with make_test_client(make_settings(), fake) as client:
        response, raw = ask(client)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"

    events = parse_sse(raw)
    assert [name for name, _ in events] == ["turn_start", "delta", "delta", "usage", "turn_end"]
    assert set(events[0][1]) == {"turn_id"}
    assert events[1][1] == {"content": "你"}
    assert events[2][1] == {"content": "好"}
    assert events[3][1] == {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
    assert events[4][1] == {"finish_reason": "stop"}


def test_upstream_error_is_sent_as_an_error_event():
    message = "模型服务账户额度不足，请充值或更换模型（上游错误码 1113：余额不足或无可用资源包,请充值。）"
    fake = FakeClient([LlmError("rate_limited", message)])
    with make_test_client(make_settings(), fake) as client:
        response, raw = ask(client)

    # 开流之后出错，HTTP 状态码仍然是 200，错误通过事件传达
    assert response.status_code == 200
    events = parse_sse(raw)
    assert [name for name, _ in events] == ["turn_start", "error"]
    assert events[1][1] == {"code": "rate_limited", "message": message}


def test_only_recent_history_is_sent_to_the_model():
    fake = FakeClient([TextDelta("ok"), Finish("stop")])
    conversation = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(9)]
    with make_test_client(make_settings(max_history_messages=4), fake) as client:
        ask(client, conversation)

    # system + 最近 4 条历史 + 本轮输入
    assert [item["content"] for item in fake.requests[0]] == [
        BASE_SYSTEM_PROMPT, "m4", "m5", "m6", "m7", "m8",
    ]


def test_model_client_is_created_once_and_reused():
    settings = make_settings()
    app = make_test_client(settings).app
    request = SimpleNamespace(app=app)

    first = get_llm_client(request, settings)
    second = get_llm_client(request, settings)

    assert first is second
    assert app.state.llm_client is first
