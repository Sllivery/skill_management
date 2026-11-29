"""构造用于接口测试的客户端。放在单独模块里，避免 fakes 与 app 互相导入。"""

from starlette.testclient import TestClient

from app.api.chat import get_llm_client, get_settings
from app.config import Settings
from app.main import create_app


def make_test_client(settings: Settings, fake_client=None) -> TestClient:
    # 没有显式指定 skill 来源的测试不去扫描仓库里真实的 skills/ 目录：
    # 启动流程会加载它们，对话的 system prompt 就会随仓库内容变化。
    # 需要真实目录的测试（例如验证仓库里的样例）自己传入 skill_sources
    if "skill_sources" not in settings.model_fields_set:
        settings.skill_sources = []
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    if fake_client is not None:
        app.dependency_overrides[get_llm_client] = lambda: fake_client
    return TestClient(app)
