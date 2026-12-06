# -*- coding: utf-8 -*-
"""Template: read-only scrape of Xiaohongshu creator stats.

Copy this file together with ``xhs_session.py`` into the agent's own work
directory. Raw JSON and screenshots go to an isolated ``runs/<run_id>/``
folder; the browser uses a throwaway context injected with saved login state,
so concurrent agents do not share a profile or overwrite each other's output.

Usage
-----
  python xhs_fetch.py                      # headless, auto run dir
  python xhs_fetch.py --headed             # show window
  python xhs_fetch.py --workdir ./my-task  # outputs under ./my-task/runs/
  python xhs_fetch.py --out raw.json       # explicit raw JSON path
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

import xhs_session as sess

responses: list[dict] = []


def on_response(resp) -> None:
    try:
        url = resp.url
        ctype = resp.headers.get("content-type", "")
        if (
            "json" in ctype
            and "creator.xiaohongshu.com" in url
            and any(k in url.lower() for k in ("note", "stat", "data", "analy", "overview", "fans"))
        ):
            body = resp.text()
            if len(body) < 400_000:
                responses.append({"url": url, "status": resp.status, "body": body})
    except Exception:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description="抓取小红书创作平台数据（只读 / 隔离运行）")
    ap.add_argument("--workdir", default="", help="本次任务工作目录")
    ap.add_argument("--run-dir", default="", help="直接指定隔离目录")
    ap.add_argument("--state-file", default="", help="覆盖 storage_state 路径")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--out", default="", help="覆盖原始 JSON 输出路径")
    args = ap.parse_args()

    state_path = sess.resolve_state_path(args.state_file)
    run_dir = Path(args.run_dir) if args.run_dir else sess.make_run_dir(args.workdir, "stats")
    run_dir.mkdir(parents=True, exist_ok=True)
    out_json = Path(args.out) if args.out else (run_dir / "stats_raw.json")

    with sync_playwright() as p:
        browser, ctx, page = sess.launch_context(p, state_path, headless=not args.headed)
        page.on("response", on_response)
        try:
            page.goto(sess.CREATOR_HOME, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            print("landing url:", page.url)
            texts: dict[str, object] = {}

            try:
                page.get_by_text("数据看板", exact=False).first.click(timeout=6000)
                page.wait_for_timeout(4500)
                texts["dashboard_url"] = page.url
                texts["dashboard_text"] = page.locator("body").inner_text()[:6000]
                page.screenshot(path=str(run_dir / "stats-dashboard.png"))
                for label in ("笔记数据", "内容分析", "流量分析", "粉丝数据"):
                    try:
                        loc = page.get_by_text(label, exact=False)
                        if loc.count() and loc.first.is_visible():
                            loc.first.click(timeout=3000)
                            page.wait_for_timeout(3000)
                            texts[f"dashboard_{label}_text"] = page.locator("body").inner_text()[:6000]
                            page.screenshot(path=str(run_dir / f"stats-{label}.png"))
                    except Exception:
                        pass
            except Exception as e:
                print("dashboard failed:", e)

            try:
                page.get_by_text("笔记管理", exact=False).first.click(timeout=6000)
                page.wait_for_timeout(4500)
                texts["notes_url"] = page.url
                texts["notes_text"] = page.locator("body").inner_text()[:8000]
                page.screenshot(path=str(run_dir / "stats-notes.png"))
                for _ in range(3):
                    page.mouse.wheel(0, 600)
                    page.wait_for_timeout(1200)
                texts["notes_text_after_scroll"] = page.locator("body").inner_text()[:10000]
            except Exception as e:
                print("notes failed:", e)

            data = {"texts": texts, "responses": responses}
            out_json.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"saved {out_json} ({out_json.stat().st_size/1024:.0f} KB), responses={len(responses)}")
            print(f"run_dir={run_dir}")
        finally:
            ctx.close()
            browser.close()


if __name__ == "__main__":
    main()
