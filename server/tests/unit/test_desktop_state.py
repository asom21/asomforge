# 验证桌面状态契约与状态文件存储的读写往返和容错回退。
# @author tianjun
import json

import pytest
from pydantic import ValidationError

from asomforge.desktop.contracts import (
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    STATE_FILE_NAME,
    DesktopState,
    WindowBounds,
)
from asomforge.desktop.state import StateStore


def sample_state() -> DesktopState:
    return DesktopState(
        port=8765,
        window=WindowBounds(x=120, y=80, width=1440, height=900),
        last_directory="D:/projects/demo",
    )


def test_desktop_constants_match_contract():
    assert (DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT) == (1280, 820)
    assert (MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT) == (1024, 680)
    assert STATE_FILE_NAME == "desktop-state.json"


def test_defaults_describe_fresh_desktop_state():
    state = DesktopState()
    assert state.port == 0
    assert state.window is None
    assert state.last_directory == ""


def test_missing_state_file_returns_defaults(tmp_path):
    store = StateStore(tmp_path)
    assert store.path == tmp_path / STATE_FILE_NAME
    assert store.load() == DesktopState()


def test_state_round_trip_preserves_saved_fields(tmp_path):
    store = StateStore(tmp_path)
    state = sample_state()
    store.save(state)
    assert store.load() == state


def test_invalid_json_falls_back_to_defaults(tmp_path):
    store = StateStore(tmp_path)
    store.path.write_text("{not json", "utf-8")
    assert store.load() == DesktopState()


def test_wrong_field_type_falls_back_to_defaults(tmp_path):
    store = StateStore(tmp_path)
    store.path.write_text(json.dumps({"port": "abc"}), "utf-8")
    assert store.load() == DesktopState()


def test_save_creates_missing_directory_and_reloads(tmp_path):
    store = StateStore(tmp_path / "nested" / "data")
    state = sample_state()
    store.save(state)
    assert store.path.is_file()
    assert store.load() == state


def test_window_none_round_trip_stays_none(tmp_path):
    store = StateStore(tmp_path)
    state = DesktopState(port=5123, window=None, last_directory="")
    store.save(state)
    loaded = store.load()
    assert loaded == state
    assert loaded.window is None


def test_contracts_reject_unknown_fields():
    with pytest.raises(ValidationError):
        DesktopState(port=8765, extra=True)
    with pytest.raises(ValidationError):
        WindowBounds(x=0, y=0, width=1280, height=820, scale=1)
