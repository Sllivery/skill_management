"""构造用于接口测试的客户端。放在单独模块里，避免 fakes 与 app 互相导入。"""

from starlette.testclient import TestClient

from app.api.chat import get_llm_client, get_settings
from app.config import Settings
from app.main import create_app


def make_test_client(settings: Settings, fake_client=None) -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    if fake_client is not None:
        app.dependency_overrides[get_llm_client] = lambda: fake_client
    return TestClient(app)
