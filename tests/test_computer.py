"""Tests for Desktop Control Engine, coordinate scaling, vision diff, and UI region detection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image, ImageDraw

from app.computer.controller import DesktopController
from app.computer.screen import MonitorInfo, ScreenCapture
from app.computer.uia import parse_uia_json
from app.security.permissions import PermissionDeniedError, PermissionManager
from app.vision.analyzer import compute_image_diff, detect_ui_regions
from app.vision.annotator import annotate_set_of_marks, draw_action_marker
from app.agents.schemas import UIElement


def test_scale_point_from_resized_image() -> None:
    sc = ScreenCapture()
    fake_mon = MonitorInfo(index=1, left=0, top=0, width=1920, height=1080)
    with patch.object(sc, "list_monitors", return_value=[fake_mon]):
        gx, gy = sc.scale_point(640, 360, source_size=(1280, 720), monitor_index=1)
        assert (gx, gy) == (960, 540)


def test_scale_point_clamps_to_monitor_bounds() -> None:
    sc = ScreenCapture()
    fake_mon = MonitorInfo(index=2, left=1920, top=0, width=1920, height=1080)
    with patch.object(sc, "list_monitors", return_value=[fake_mon]):
        gx, gy = sc.scale_point(5000, -100, source_size=(1000, 1000), monitor_index=2)
        assert gx == 3839
        assert gy == 0


def test_detect_ui_regions_finds_drawn_button_and_input() -> None:
    img = Image.new("RGB", (600, 400), color=(240, 240, 240))
    draw = ImageDraw.Draw(img)
    # Button-like rectangle
    draw.rectangle((40, 60, 180, 105), outline=(20, 20, 20), width=3, fill=(59, 130, 246))
    # Input-like wide rectangle
    draw.rectangle((40, 150, 420, 190), outline=(40, 40, 40), width=3, fill=(255, 255, 255))

    elements = detect_ui_regions(img)
    assert len(elements) >= 2
    kinds = {el.kind for el in elements}
    assert kinds.intersection({"button", "input", "panel"})


def test_compute_image_diff_detects_change() -> None:
    a = Image.new("RGB", (320, 180), color=(10, 10, 10))
    b = a.copy()
    assert compute_image_diff(a, b) == 0.0
    draw = ImageDraw.Draw(b)
    draw.rectangle((0, 0, 160, 180), fill=(240, 240, 240))
    assert compute_image_diff(a, b) > 0.4


def test_desktop_controller_click_respects_revoked_permission(tmp_path: Path) -> None:
    perms = PermissionManager(computer_control_enabled=False)
    ctrl = DesktopController(permissions=perms, screenshots_dir=tmp_path)
    with pytest.raises(PermissionDeniedError):
        ctrl.click(100, 100)


def test_desktop_controller_observes_and_executes_mouse_actions(tmp_path: Path) -> None:
    perms = PermissionManager(require_confirmations=False)
    ctrl = DesktopController(permissions=perms, screenshots_dir=tmp_path, require_fresh_screenshot=True)

    fake_img = Image.new("RGB", (800, 600), color=(30, 30, 30))
    fake_mon = MonitorInfo(index=1, left=0, top=0, width=800, height=600)
    mock_pag = MagicMock()

    with (
        patch.object(ctrl.screen, "capture", return_value=(fake_img, b"png", str(tmp_path / "s.png"), fake_mon)),
        patch.object(ctrl.screen, "list_monitors", return_value=[fake_mon]),
        patch("app.computer.controller._get_pyautogui", return_value=mock_pag),
    ):
        res = ctrl.click(200, 150)
        assert res["x"] == 200 and res["y"] == 150
        mock_pag.click.assert_called_once_with(x=200, y=150, button="left")

        hk = ctrl.hotkey("ctrl+shift+s")
        assert hk["keys"] == ["ctrl", "shift", "s"]
        mock_pag.hotkey.assert_called_once_with("ctrl", "shift", "s")


def test_parse_uia_json_and_click_mark(tmp_path: Path) -> None:
    raw = '[{"kind":"button","label":"Save","x":120,"y":80,"width":60,"height":30}]'
    els = parse_uia_json(raw)
    assert len(els) == 1
    assert els[0].label == "Save"
    assert els[0].source == "uia"

    perms = PermissionManager(require_confirmations=False)
    ctrl = DesktopController(permissions=perms, screenshots_dir=tmp_path)
    ctrl.update_marks({1: ("Save", 150, 95)})
    mock_pag = MagicMock()
    with patch("app.computer.controller._get_pyautogui", return_value=mock_pag):
        res = ctrl.click_element_name("save")
        assert res["mark_id"] == 1
        assert res["x"] == 150 and res["y"] == 95
        mock_pag.click.assert_called_once_with(x=150, y=95, button="left")


def test_set_of_marks_annotator_and_action_crosshair(tmp_path: Path) -> None:
    img = Image.new("RGB", (400, 300), color=(25, 25, 30))
    el = UIElement(mark_id=1, kind="button", label="Run", x=40, y=60, width=90, height=34, source="uia")
    ann_img, png_bytes, ann_path = annotate_set_of_marks(img, [el], screenshots_dir=tmp_path, save=True)
    assert ann_img.size == (400, 300)
    assert len(png_bytes) > 0
    assert Path(ann_path).exists()

    overlay_path = draw_action_marker(img, 85, 77, label="Run", screenshots_dir=tmp_path)
    assert Path(overlay_path).exists()
