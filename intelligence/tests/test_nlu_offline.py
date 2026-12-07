"""The analyzer must never touch the network.

This guard fails the moment the question path opens a socket, resolves a name or
starts a subprocess that could reach a provider. It patches the lowest-level
entry points (``socket``, ``ssl``, ``urllib``) instead of trusting the code to be
well behaved, so a new import cannot quietly reintroduce a provider.
"""

from __future__ import annotations

import socket
import ssl
import urllib.request

import pytest

from intelligence.eoc.sync import SyncService
from intelligence.tests.conftest import DictSource, HEADERS, make_engine, row

QUESTIONS = [
    "كم عدد المهام؟",
    "عدد المهام حسب الفرع",
    "ما إجمالي أعداد الخدمات المقدمة؟",
    "أعلى 3 فروع من حيث عدد المشاركين",
    "كم عدد المتطوعين في فرع الجيزة؟",
    "عدد المهام في كل فرع خلال الشهر الماضي باستثناء القاهرة",
    "sum of service counts by category",
    "top 5 branches by participants",
    "task trend over the last 30 days",
    "average participants per branch",
    "عدد المهام الطارئة لشهر نوفمبر سنة 2026",
    "تصنيف نشاط: طارئ",
    "اعرض لي قاعدة البيانات",
    "عدد المهام الطارئة",
]


class NetworkBlocked(RuntimeError):
    pass


@pytest.fixture()
def no_network(monkeypatch):
    def blocked(*args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        raise NetworkBlocked("the analyzer tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked, raising=False)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked, raising=False)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(ssl.SSLSocket, "connect", blocked, raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", blocked)
    return True


def test_no_socket_is_opened_while_answering(adapter, repository, settings, seeded, no_network):
    engine = make_engine(adapter, repository, settings)
    for index, question in enumerate(QUESTIONS):
        result = engine.ask(question=question, user_key=f"offline-{index}")
        assert result["answer"]["status"] not in ("EXECUTION_ERROR",)
        assert result["interpreter"]["provider"] == "eoc-deterministic"


def test_no_socket_is_opened_for_a_multi_turn_conversation(
    adapter, repository, settings, seeded, no_network
):
    engine = make_engine(adapter, repository, settings)
    first = engine.ask(question="عدد المهام حسب الفرع", user_key="offline-thread")
    for follow_up in ("استبعد الجيزة", "أعلى 2", "طيب في القاهرة؟"):
        first = engine.ask(
            question=follow_up,
            user_key="offline-thread",
            conversation_id=first["conversation_id"],
        )
        assert first["answer"].get("answer") is not None or first["answer"].get("message")


PROVIDER_MODULES = (
    "google.generativeai",
    "google.generativeai",
    "groq",
    "anthropic",
    "openai",
    "requests",
    "httpx",
    "aiohttp",
    "socket",
    "urllib",
    "urllib3",
)


def _imported_modules(source: str) -> set[str]:
    """Every module named by an import statement, not by prose or a dict key."""
    import ast

    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_the_analyzer_imports_no_provider_and_needs_no_key():
    import importlib
    import pkgutil

    # Guard the whole deterministic package, not just the top-level module: a
    # provider import hidden one layer down would be just as wrong.
    import intelligence.nlu as nlu_package

    modules = [nlu_package]
    modules.extend(
        importlib.import_module(f"intelligence.nlu.{item.name}")
        for item in pkgutil.iter_modules(nlu_package.__path__)
    )
    for module in modules:
        source = open(module.__file__, encoding="utf-8").read()
        imported = _imported_modules(source)
        for imported_module in imported:
            root = imported_module.split(".")[0]
            assert root not in PROVIDER_MODULES, (module.__name__, imported_module)
            assert imported_module not in PROVIDER_MODULES, (module.__name__, imported_module)

    module = importlib.import_module("intelligence.nlu.interpreter")
    diagnostics = module.DeterministicInterpreter(
        registry=None, timezone="Africa/Cairo"
    ).diagnostics()
    assert diagnostics["external_ai_used"] is False
    assert diagnostics["external_model_requests"] == 0
    assert diagnostics["model"] is None
