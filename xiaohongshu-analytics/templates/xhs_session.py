# -*- coding: utf-8 -*-
"""Shared login-state and isolated browser-context helpers (template).

This module bundles NO secrets and NO fixed account paths. The login state is a
Playwright ``storage_state`` JSON (cookies + localStorage) resolved at runtime:

    --state-file argument  ->  XHS_STATE_FILE env  ->  <XHS_CREDENTIAL_DIR>/xhs-state.json
                            ->  ~/.xhs/xhs-state.json

Everyday runs use a throwaway ``browser.new_context`` injected with that state;
they do NOT bind a persistent on-disk profile, so multiple agents can run
concurrently from their own working directories without a profile lock fight.

Copy this file next to the per-task script in the agent's own work directory.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

CREATOR_HOME = "https://creator.xiaohongshu.com"
PUBLISH_URL = "https://creator.xiaohongshu.com/publish/publish"


def resolve_state_path(explicit: str = "") -> Path:
    """Locate the storage_state JSON, without hard-coding any user directory."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("XHS_STATE_FILE")
    if env:
        return Path(env).expanduser().resolve()
    cred_dir = os.environ.get("XHS_CREDENTIAL_DIR")
    if cred_dir:
        return Path(cred_dir).expanduser().resolve() / "xhs-state.json"
    return Path.home() / ".xhs" / "xhs-state.json"


def make_run_dir(workdir: str = "", label: str = "run") -> Path:
    """Fresh isolated output directory for one run; never a shared folder."""
    base = Path(workdir).expanduser().resolve() if workdir else Path.cwd()
    run = base / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{label}"
    run.mkdir(parents=True, exist_ok=True)
    return run


def _stamp(context) -> None:
    context.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
    )


def launch_context(p, state_path: Path, headless: bool = True):
    """Launch a browser and a throwaway context with saved login state.

    Returns (browser, context, page). Close both when finished.
    """
    browser = p.chromium.launch(
        headless=headless,
        args=["--disable-blink-features=AutomationControlled"],
    )
    kwargs: dict = {"viewport": {"width": 1440, "height": 900}, "locale": "zh-CN"}
    if state_path.is_file():
        kwargs["storage_state"] = str(state_path)
    ctx = browser.new_context(**kwargs)
    _stamp(ctx)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.set_default_timeout(30000)
    return browser, ctx, page


def login_wall_present(page) -> bool:
    if "login" in page.url:
        return True
    try:
        return page.get_by_text(re.compile("扫码登录|手机号登录")).count() > 0
    except Exception:
        return False


def wait_for_login(page, timeout_s: int = 300) -> None:
    """Block until the login wall clears (human scans QR if needed)."""
    clear = 0
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if login_wall_present(page):
            clear = 0
        else:
            clear += 1
            if "creator.xiaohongshu.com" in page.url and clear >= 4:
                return
        page.wait_for_timeout(2000)
    raise RuntimeError("等待登录超时。请重新完成扫码登录。")


def login_and_save(p, state_path: Path, timeout_s: int = 300) -> Path:
    """Open a visible browser for QR scan, then persist state for reuse.

    Uses a throwaway persistent profile under the credential dir; this is the
    ONLY step that touches a persistent dir, and it must not run concurrently.
    """
    state_path.parent.mkdir(parents=True, exist_ok=True)
    login_profile = state_path.parent / "login-profile"
    ctx = p.chromium.launch_persistent_context(
        str(login_profile),
        headless=False,
        viewport={"width": 1440, "height": 900},
        locale="zh-CN",
        args=["--disable-blink-features=AutomationControlled"],
    )
    _stamp(ctx)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(CREATOR_HOME, wait_until="domcontentloaded")
    wait_for_login(page, timeout_s)
    ctx.storage_state(path=str(state_path))
    ctx.close()
    return state_path
