"""Rich FileProxy recursion guard: self-referencing proxy unwrapped."""

import sys
from types import SimpleNamespace

from src.main import _unwrap_rich_file_proxy


def test_unwrap_self_referencing_proxy(monkeypatch):
    proxy_cls = type("FileProxy", (), {})
    proxy = proxy_cls()
    proxy.__dict__["_FileProxy__file"] = proxy  # self-reference = recursion
    monkeypatch.setattr(sys, "stdout", proxy)
    _unwrap_rich_file_proxy()
    assert sys.stdout is sys.__stdout__


def test_unwrap_normal_proxy(monkeypatch):
    proxy_cls = type("FileProxy", (), {})
    proxy = proxy_cls()
    proxy.__dict__["_FileProxy__file"] = sys.__stdout__
    monkeypatch.setattr(sys, "stdout", proxy)
    _unwrap_rich_file_proxy()
    assert sys.stdout is sys.__stdout__


def test_plain_stream_untouched(monkeypatch):
    monkeypatch.setattr(sys, "stdout", sys.__stdout__)
    _unwrap_rich_file_proxy()
    assert sys.stdout is sys.__stdout__
