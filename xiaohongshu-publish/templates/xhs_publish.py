# -*- coding: utf-8 -*-
"""Template: publish a video or image note to Xiaohongshu creator platform.

Copy this file together with ``xhs_session.py`` into the agent's own work
directory, then run. Nothing here hard-codes account paths or secrets:

  * login state  -> resolved by xhs_session.resolve_state_path()
  * run artifacts -> <workdir>/runs/<run_id>/  (isolated per run)
  * browser      -> throwaway context with injected state (no profile lock)

Flow: open publish page -> upload media -> title -> body -> topics ->
ready check -> cover -> original declaration -> preview screenshot ->
confirm (.go file or --publish) -> submit.

Examples
--------
  python xhs_publish.py --login-only
  python xhs_publish.py --check-login
  python xhs_publish.py --video a.mp4 --title "标题" --desc-file body.txt \
      --tags "光学,物理" --cover cover.png --original
  python xhs_publish.py --images "1.png,2.png" --title "标题" --desc-file body.txt
  python xhs_publish.py --video a.mp4 --title "标题" --publish
"""
import argparse
import sys
import time
import traceback
from pathlib import Path

from playwright.sync_api import TimeoutError as PWTimeoutError
from playwright.sync_api import sync_playwright

import xhs_session as sess

POSTED_API = "/api/galaxy/v2/creator/note/user/posted"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def clean_tags(raw: str) -> list[str]:
    out = []
    for t in (raw or "").split(","):
        t = t.strip().lstrip("#").strip()
        if t and t not in out:
            out.append(t)
    return out


def open_media_tab(page, kind: str) -> None:
    label = "上传图文" if kind == "image" else "上传视频"
    # 页面存在视口外的克隆标签，必须选在视口内的 div.creator-tab，用 JS 点击兜底。
    clicked = page.evaluate(
        """(label) => {
          const tabs = Array.from(document.querySelectorAll('div.creator-tab'));
          const t = tabs.find(el => (el.textContent || '').trim() === label
                                    && el.getBoundingClientRect().top >= 0);
          if (!t) return false;
          t.click();
          return true;
        }""",
        label,
    )
    if clicked:
        log(f"已切换到「{label}」标签。")
    else:
        log(f"未找到「{label}」标签，按当前页面继续。")
    page.wait_for_timeout(1200)


def _file_input(page, kind: str):
    inputs = page.locator('input[type="file"]')
    n = inputs.count()
    for i in range(n):
        acc = (inputs.nth(i).get_attribute("accept") or "").lower()
        if kind == "image" and ("image" in acc or ".jpg" in acc or ".png" in acc or ".webp" in acc):
            return inputs.nth(i)
        if kind == "video" and ("mp4" in acc or "video" in acc or ".mov" in acc):
            return inputs.nth(i)
    return inputs.first if n else None


def upload_media(page, video: Path | None, images: list[Path]) -> None:
    kind = "image" if images else "video"
    file_input = _file_input(page, kind)
    if file_input is None:
        sys.exit("未找到文件上传框。")
    file_input.wait_for(state="attached", timeout=60000)
    if images:
        log(f"上传图文 {len(images)} 张: {', '.join(p.name for p in images)}")
        file_input.set_input_files([str(p) for p in images])
    else:
        log(f"开始上传: {video.name} ({video.stat().st_size/1024/1024:.1f} MB)")
        file_input.set_input_files(str(video))
    page.locator('input[placeholder*="标题"]').first.wait_for(state="visible", timeout=20 * 60 * 1000)
    log("已进入编辑页。")


def fill_title(page, title_text: str) -> None:
    if not title_text:
        return
    if len(title_text) > 20:
        log(f"标题超过 20 字，已截断为: {title_text[:20]}")
        title_text = title_text[:20]
    title = page.locator('input[placeholder*="标题"]').first
    title.click()
    title.fill("")
    title.fill(title_text)
    log(f"已填标题: {title_text}")


def _editor(page):
    editor = page.locator('div.tiptap.ProseMirror, div.ProseMirror[contenteditable="true"]').first
    if editor.count() == 0:
        editor = page.locator('div[contenteditable="true"]').first
    return editor


def fill_body(page, desc: str) -> None:
    if not desc.strip():
        return
    editor = _editor(page)
    editor.wait_for(state="visible", timeout=30000)
    editor.click()
    page.wait_for_timeout(300)
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    for i, line in enumerate(desc.splitlines()):
        if line:
            page.keyboard.insert_text(line)
        if i < len(desc.splitlines()) - 1:
            page.keyboard.press("Enter")
    log(f"已填正文（{len(desc)} 字）。")


def insert_topics(page, tags: list[str]) -> None:
    if not tags:
        return
    log(f"插入话题: {', '.join(tags)}")
    for index, raw in enumerate(tags):
        tag = raw.lstrip("#").strip()
        if not tag:
            continue
        result = page.evaluate(
            """async ([tag, index]) => {
              const editor = document.querySelector('div.tiptap.ProseMirror, div.ProseMirror[contenteditable="true"]');
              if (!editor) return {ok: false, reason: 'editor_not_found'};
              const sleep = (ms) => new Promise(r => setTimeout(r, ms));
              const caretEnd = () => {
                editor.focus();
                const sel = window.getSelection();
                const range = document.createRange();
                range.selectNodeContents(editor); range.collapse(false);
                sel.removeAllRanges(); sel.addRange(range);
              };
              const insertText = (text) => {
                let done = false;
                try { done = document.execCommand('insertText', false, text); } catch (e) {}
                if (!done) {
                  const sel = window.getSelection();
                  if (sel && sel.rangeCount > 0) {
                    const range = sel.getRangeAt(0);
                    const node = document.createTextNode(text);
                    range.insertNode(node); range.setStartAfter(node); range.collapse(true);
                    sel.removeAllRanges(); sel.addRange(range);
                  } else { editor.appendChild(document.createTextNode(text)); }
                }
                editor.dispatchEvent(new Event('input', {bubbles: true}));
              };
              const pressEnter = () => {
                const evt = {key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true,cancelable:true};
                editor.dispatchEvent(new KeyboardEvent('keydown', evt));
                editor.dispatchEvent(new KeyboardEvent('keypress', evt));
                editor.dispatchEvent(new KeyboardEvent('keyup', evt));
              };
              caretEnd();
              insertText(index === 0 ? '\\n#' : '#');
              await sleep(200);
              for (const ch of tag) { insertText(ch); await sleep(70); }
              await sleep(3000);
              const norm = (s) => (s || '').replace(/^#/, '').trim().toLowerCase();
              const candSel = '.topic-item, .suggest-item, li[class*="topic"], li[class*="suggest"], div[class*="topic-item"], div[class*="suggest-item"]';
              const candEls = Array.from(document.querySelectorAll(candSel));
              const cands = candEls.map(el => (el.innerText || el.textContent || '').trim());
              const hit = candEls.find(el => norm(el.innerText || el.textContent || '') === norm(tag));
              let picked = false;
              if (hit) { hit.click(); picked = true; }
              // 无精确匹配：不回车、不落错候选；已输入的 #tag 作为普通文本留在正文。
              await sleep(500); insertText(' ');
              const anchors = Array.from(editor.querySelectorAll('a.tiptap-topic[data-topic]'));
              const names = anchors.map(a => {
                try { return JSON.parse(a.getAttribute('data-topic')).name || ''; } catch (e) { return ''; }
              });
              return {ok: names.includes(tag), names, cands, picked};
            }""",
            [tag, index],
        )
        if isinstance(result, dict) and result.get("ok"):
            log(f"  话题已选中: #{tag}")
        else:
            log(f"  话题可能未选中: #{tag} -> {result}")


def wait_upload_done(page) -> None:
    log("等待发布组件就绪…")
    deadline = time.time() + 20 * 60
    last = 0.0
    while time.time() < deadline:
        state = page.evaluate(
            """() => {
              const h = document.querySelector('xhs-publish-btn[is-publish="true"]');
              if (!h) return null;
              return {disabled: h.getAttribute('submit-disabled'), loading: h.getAttribute('submit-loading')};
            }"""
        )
        if state and state.get("disabled") != "true" and state.get("loading") != "true":
            page.wait_for_timeout(1500)
            log("发布组件已就绪。")
            return
        if time.time() - last > 15:
            log(f"等待中: {state}")
            last = time.time()
        page.wait_for_timeout(2000)
    raise RuntimeError("等待发布组件就绪超时。")


def _find_image_input(page, tries: int = 16):
    for _ in range(tries):
        inputs = page.locator('input[type="file"]')
        for i in range(inputs.count()):
            if "image" in (inputs.nth(i).get_attribute("accept") or ""):
                return inputs.nth(i)
        page.wait_for_timeout(500)
    return None


def _wait_modal_closed(page, timeout_ms: int = 8000) -> None:
    try:
        page.locator(".cover-modal").first.wait_for(state="hidden", timeout=timeout_ms)
    except PWTimeoutError:
        page.keyboard.press("Escape")
        page.wait_for_timeout(800)


def set_cover(page, cover_path: Path) -> None:
    log(f"设置自定义封面: {cover_path.name}")
    try:
        if page.locator(".default--ai-cover-layout").first.count():
            page.locator(".default--ai-cover-layout").first.hover()
            page.wait_for_timeout(500)
        page.get_by_text("编辑封面", exact=False).first.click(timeout=6000)
        page.wait_for_timeout(1200)
    except Exception as e:
        log(f"打开封面编辑器失败: {e}")
        return
    target = _find_image_input(page)
    if target is None:
        try:
            modal = page.locator(".cover-modal").first
            with page.expect_file_chooser(timeout=8000) as chooser:
                modal.get_by_text("上传", exact=True).last.click(timeout=4000)
            chooser.value.set_files(str(cover_path))
        except Exception as e:
            log(f"封面图片入口不可用: {e}")
            _wait_modal_closed(page)
            return
    else:
        target.set_input_files(str(cover_path))
    page.wait_for_timeout(3000)
    for label in ("完成", "确定", "使用", "应用"):
        try:
            btn = page.locator(".cover-modal").get_by_text(label, exact=True).last
            if btn.count() and btn.is_visible():
                btn.click(timeout=4000)
                break
        except Exception:
            continue
    _wait_modal_closed(page)
    log("封面流程结束。")


def set_original(page) -> None:
    log("开启原创声明…")
    try:
        mask = page.locator(".d-modal-mask")
        if mask.count() and mask.first.is_visible():
            page.keyboard.press("Escape")
            page.wait_for_timeout(800)
        switch = page.locator(".original-wrapper .d-switch").first
        switch.scroll_into_view_if_needed(timeout=5000)
        page.wait_for_timeout(400)
        switch.click(timeout=5000)
        page.wait_for_timeout(1400)
        modal = page.locator(".d-modal").filter(has_text="声明原创").last
        if not modal.count():
            log("未找到原创声明弹窗。")
            return
        agreement = page.evaluate(
            """() => {
              const m = document.querySelector('.d-modal');
              if (!m) return null;
              const cb = m.querySelector('.d-checkbox, .d-checkbox-box, [class*="checkbox"]');
              if (cb) { cb.click(); return 'clicked'; }
              return 'not_found';
            }"""
        )
        log(f"协议勾选: {agreement}")
        page.wait_for_timeout(600)
        for _ in range(8):
            confirm = modal.get_by_text("声明原创", exact=True).last
            try:
                if confirm.count() and confirm.is_enabled():
                    confirm.click(timeout=3000)
                    break
            except Exception:
                pass
            page.wait_for_timeout(500)
        page.wait_for_timeout(1500)
    except Exception as e:
        log(f"原创声明设置未完成: {e}")


def existing_titles(page) -> set[str]:
    try:
        data = page.evaluate(
            """async () => {
              const r = await fetch('""" + POSTED_API + """?page=1&page_size=50', {credentials:'include'});
              return r.ok ? await r.json() : null;
            }"""
        )
        notes = (data or {}).get("data", {}).get("notes", [])
        return {n.get("display_title", "").strip() for n in notes if n.get("display_title")}
    except Exception as e:
        log(f"拉取已发布列表失败，跳过查重: {e}")
        return set()


def wait_go(run_dir: Path, timeout_s: int) -> bool:
    go_file = run_dir / ".go"
    go_file.unlink(missing_ok=True)
    log(f"等待人工确认：在 {run_dir} 创建 .go 文件后自动发布（{timeout_s} 秒后放弃）…")
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if go_file.exists():
            go_file.unlink(missing_ok=True)
            return True
        time.sleep(1)
    return False


def publish(page) -> bool:
    log("触发发布…")
    ok = False
    dispatched = False
    try:
        with page.expect_response(lambda r: "/web_api/sns/v2/note" in r.url, timeout=90000) as info:
            dispatched = page.evaluate(
                """() => {
                  const host = document.querySelector('xhs-publish-btn[is-publish="true"]');
                  if (!host) return false;
                  if (host.getAttribute('submit-disabled')==='true' ||
                      host.getAttribute('submit-loading')==='true') return false;
                  host.dispatchEvent(new CustomEvent('publish', {bubbles:true, composed:true}));
                  return true;
                }"""
            )
        if not dispatched:
            log("发布组件未就绪，未触发发布。")
            return False
        resp = info.value
        ok = resp.status == 200 and '"success":true' in resp.text().replace(" ", "")
        log(f"发布接口响应: HTTP {resp.status}, success={ok}")
    except PWTimeoutError:
        log("未捕获到发布接口响应。")
    try:
        page.wait_for_url(__import__("re").compile("success"), timeout=30000)
        log("已跳转发布成功页。")
        ok = True
    except PWTimeoutError:
        pass
    return ok


def run(args, state_path: Path) -> None:
    run_dir = Path(args.run_dir) if args.run_dir else sess.make_run_dir(args.workdir, "post")
    video = None
    images: list[Path] = []
    if not args.login_only and not args.check_login:
        if args.images:
            images = [Path(x).expanduser().resolve() for x in args.images.split(",") if x.strip()]
            missing = [str(p) for p in images if not p.is_file()]
            if missing:
                sys.exit(f"找不到图片文件: {missing}")
        elif args.video:
            video = Path(args.video).expanduser().resolve()
            if not video.is_file():
                sys.exit(f"找不到视频文件: {video}")
        else:
            sys.exit("请用 --video 或 --images 指定素材。")

    with sync_playwright() as p:
        browser = ctx = None
        try:
            if args.login_only:
                sess.login_and_save(p, state_path, args.login_timeout)
                log(f"登录态已保存: {state_path}")
                return

            browser, ctx, page = sess.launch_context(p, state_path, headless=not args.headed)
            page.goto(sess.PUBLISH_URL, wait_until="domcontentloaded")

            if args.check_login:
                page.wait_for_timeout(6000)
                if sess.login_wall_present(page):
                    log("NOT_LOGGED_IN")
                    sys.exit(2)
                log("LOGGED_IN")
                return

            sess.wait_for_login(page, args.login_timeout)
            if "publish/publish" not in page.url:
                page.goto(sess.PUBLISH_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(2500)

            kind = "image" if images else "video"
            open_media_tab(page, kind)
            upload_media(page, video, images)
            fill_title(page, args.title or "")
            desc = args.desc or ""
            if args.desc_file:
                desc = Path(args.desc_file).read_text(encoding="utf-8")
            fill_body(page, desc)
            insert_topics(page, clean_tags(args.tags or ""))
            wait_upload_done(page)

            if args.cover:
                cover = Path(args.cover).expanduser().resolve()
                if cover.is_file():
                    set_cover(page, cover)
                else:
                    log(f"封面文件不存在: {cover}")
            if args.original:
                set_original(page)

            page.screenshot(path=str(run_dir / "preview.png"), full_page=True)
            log(f"预览截图: {run_dir / 'preview.png'}")

            if args.title and args.title.strip() in existing_titles(page):
                log(f"标题已存在，避免重复发布: {args.title.strip()}")
                sys.exit(3)

            if args.publish or wait_go(run_dir, args.confirm_timeout):
                ok = publish(page)
            else:
                log("等待确认超时，已放弃发布。")
                return
            page.wait_for_timeout(3000)
            if not ok:
                page.screenshot(path=str(run_dir / "last-error.png"))
                sys.exit(1)
        except SystemExit:
            raise
        except Exception:
            log("出错：")
            traceback.print_exc()
            try:
                page.screenshot(path=str(run_dir / "last-error.png"))
            except Exception:
                pass
            sys.exit(1)
        finally:
            if ctx:
                ctx.close()
            if browser:
                browser.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="小红书发布模板（凭据外置 / 并发隔离）")
    ap.add_argument("--video", default="")
    ap.add_argument("--images", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--desc", default="")
    ap.add_argument("--desc-file", default="")
    ap.add_argument("--tags", default="")
    ap.add_argument("--cover", default="")
    ap.add_argument("--original", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--confirm-timeout", type=int, default=900)
    ap.add_argument("--login-only", action="store_true")
    ap.add_argument("--check-login", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--workdir", default="", help="本次运行工作目录（产物落到其 runs/ 下）")
    ap.add_argument("--run-dir", default="", help="直接指定本次隔离目录")
    ap.add_argument("--state-file", default="", help="覆盖 storage_state 路径")
    ap.add_argument("--login-timeout", type=int, default=300)
    args = ap.parse_args()

    state_path = sess.resolve_state_path(args.state_file)
    run(args, state_path)


if __name__ == "__main__":
    main()
