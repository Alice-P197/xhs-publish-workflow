# -*- coding: utf-8 -*-
"""Template: build a Markdown report + CSV from a fetched stats_raw.json.

Copy with ``xhs_session.py`` into the agent's work directory. No fixed paths:
input raw JSON and output directory are passed by flag or resolved from the
workdir's newest run folder.

Usage
-----
  python xhs_analyze.py --input runs/<run_id>/stats_raw.json
  python xhs_analyze.py --workdir ./my-task          # newest run under it
  python xhs_analyze.py --input raw.json --out-dir ./out
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=8))


def ts(ms):
    if not ms:
        return "-"
    return datetime.fromtimestamp(ms / 1000, TZ).strftime("%m-%d %H:%M")


def cell(v, suffix=""):
    return "—" if v is None else f"{v}{suffix}"


def find_latest_raw(workdir: str) -> Path:
    base = Path(workdir).expanduser().resolve() if workdir else Path.cwd()
    candidates = sorted(base.glob("runs/**/stats_raw.json"), key=lambda p: p.stat().st_mtime)
    if not candidates:
        raise SystemExit("未找到 stats_raw.json，请先运行 xhs_fetch.py，或用 --input 指定。")
    return candidates[-1]


def load_body(raw: dict, sub: str):
    by: dict[str, list] = {}
    for r in raw["responses"]:
        by.setdefault(r["url"].split("?")[0], []).append(r)
    for key, items in by.items():
        if sub in key:
            return json.loads(items[-1]["body"])
    return {}


def main() -> None:
    ap = argparse.ArgumentParser(description="由抓取结果生成小红书分析报告与 CSV")
    ap.add_argument("--input", default="", help="stats_raw.json 路径")
    ap.add_argument("--out-dir", default="", help="报告/CSV 输出目录")
    ap.add_argument("--workdir", default="", help="任务工作目录（缺省找最新 run）")
    args = ap.parse_args()

    raw_path = Path(args.input).expanduser().resolve() if args.input else find_latest_raw(args.workdir)
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else raw_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(TZ).strftime("%Y-%m-%d")

    posted = load_body(raw, "/note/user/posted").get("data", {})
    posted_notes = {n["id"]: n for n in posted.get("notes", [])}
    analyze = load_body(raw, "/datacenter/note/analyze/list").get("data", {})
    notes = analyze.get("note_infos", [])
    seven = load_body(raw, "/datacenter/account/base").get("data", {}).get("seven", {})
    overall = load_body(raw, "fans/overall_new").get("data", {}).get("seven", {})
    portrait = load_body(raw, "fans_portrait_new").get("data", {})

    rows = []
    for n in notes:
        p = posted_notes.get(n["id"], {})
        reads = n.get("read_count")
        imps = n.get("imp_count")
        ctr = n.get("coverClickRate")
        engagement = (n.get("like_count") or 0) + (n.get("fav_count") or 0) + (n.get("comment_count") or 0)
        eng_rate = round(engagement / reads * 100, 2) if reads else None
        has_data = imps is not None and ctr is not None
        if n.get("audit_status") == 2:
            status = "审核中"
        elif not has_data:
            status = "新发·待数据"
        else:
            status = "已发布"
        title = (p.get("display_title") or n.get("title") or "(无标题)").replace("|", "／")
        posted_type = p.get("type")
        if posted_type == "video":
            note_type = "视频"
        elif posted_type == "normal":
            note_type = "图文"
        else:
            note_type = "视频" if n.get("type") == 1 else "图文"
        rows.append({
            "id": n["id"], "title": title,
            "type": note_type,
            "post": ts(n.get("post_time")), "post_ms": n.get("post_time"),
            "imp": imps, "read": reads,
            "ctr": round(ctr * 100, 1) if ctr is not None else None,
            "likes": n.get("like_count", 0), "favs": n.get("fav_count", 0),
            "comments": n.get("comment_count", 0), "shares": n.get("share_count", 0),
            "avg_view": n.get("view_time_avg"), "fans": n.get("increase_fans_count"),
            "eng_rate": eng_rate, "status": status,
        })
    rows.sort(key=lambda r: r["post_ms"] or 0, reverse=True)

    view7 = sorted((i["date"], i["count"]) for i in seven.get("view_list", []))
    total7 = sum(c for _, c in view7)

    L = []
    add = L.append
    add(f"# 小红书账号数据分析（{today}）\n")
    add("> 数据来源：创作服务平台接口真实抓取；范围为分析页当前页 + 近 7 天趋势。\n")

    add("## 一、账号近 7 天趋势\n")
    add("| 日期 | 阅读量 |")
    add("|---|---|")
    for d, c in view7:
        add(f"| {datetime.fromtimestamp(d/1000, TZ).strftime('%m-%d')} | {c} |")
    add("")
    add(f"- 7 天总阅读：**{total7}**；总曝光：**{seven.get('impl_count', '-')}**")
    add(f"- 点赞 **{seven.get('like_count', 0)}** · 收藏 **{seven.get('collect_count', 0)}** · "
        f"评论 **{seven.get('comment_count', 0)}** · 分享 **{seven.get('share_count', 0)}**")
    add(f"- 净涨粉 **{seven.get('net_rise_fans_count', 0)}**"
        f"（涨 {seven.get('rise_fans_count', 0)} / 掉 {seven.get('loss_fans_count', 0)}）；"
        f"粉丝总量 **{overall.get('fans_count', '-')}**")
    add(f"- 封面点击率 **{seven.get('cover_click_rate', '-')}%**；平均观看 **{seven.get('avg_view_time', '-')}s**；"
        f"发布 **{seven.get('publish_note_num', '-')}** 篇")
    add(f"- 环比：发布 **{seven.get('publish_note_num_rate', '-')}%** · "
        f"涨粉 **{seven.get('rise_fans_count_rate', '-')}%** · 分享 **{seven.get('share_count_rate', '-')}%**\n")

    if portrait:
        gender = " / ".join(f"{g['title']} {g['value']}%" for g in portrait.get("gender", []))
        age = " / ".join(f"{a['title']} {a['value']}%" for a in portrait.get("age", []))
        city = "、".join(f"{c['title']} {c['value']}%" for c in portrait.get("city", [])[:5])
        add("**粉丝画像**")
        add(f"- 性别：{gender}")
        add(f"- 年龄：{age}")
        add(f"- 城市 Top5：{city}\n")

    add("## 二、单篇笔记表现\n")
    add("| 发布时间 | 标题 | 类型 | 曝光 | 阅读 | 封面点击率 | 点赞 | 收藏 | 评论 | 平均观看(s) | 互动率 | 状态 |")
    add("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        add(f"| {r['post']} | {r['title']} | {r['type']} | {cell(r['imp'])} | {cell(r['read'])} | "
            f"{cell(r['ctr'], '%')} | {r['likes']} | {r['favs']} | {r['comments']} | "
            f"{cell(r['avg_view'])} | {cell(r['eng_rate'], '%')} | {r['status']} |")

    measured = [r for r in rows if r["ctr"] is not None]
    eng_pool = [r for r in rows if r["read"]]
    if eng_pool:
        add("\n## 三、关键发现\n")
        top_read = max(eng_pool, key=lambda r: r["read"])
        top_eng = max(eng_pool, key=lambda r: r["eng_rate"] or -1)
        top_fav = max(eng_pool, key=lambda r: r["favs"])
        add(f"1. **阅读量最高**：{top_read['title']} —— 阅读 {top_read['read']}，"
            f"曝光 {cell(top_read['imp'])}，封面点击率 {cell(top_read['ctr'], '%')}。")
        if measured:
            top_ctr = max(measured, key=lambda r: r["ctr"])
            low_ctr = min(measured, key=lambda r: r["ctr"])
            avg_ctr = sum(r["ctr"] for r in measured) / len(measured)
            add(f"2. **封面点击率最高**：{top_ctr['title']} —— {top_ctr['ctr']}%，阅读 {top_ctr['read']}。")
            add(f"3. 有数据笔记平均封面点击率 **{avg_ctr:.1f}%**；最高 {top_ctr['ctr']}%（{top_ctr['read']} 阅读）"
                f"对比最低 {low_ctr['ctr']}%（{low_ctr['read']} 阅读），封面标题杠杆最明显。")
        add(f"4. **互动率最高**：{top_eng['title']} —— {top_eng['eng_rate']}%（赞+藏+评 / 阅读）。")
        add(f"5. **收藏最多**：{top_fav['title']} —— {top_fav['favs']} 收藏，偏工具/干货属性。")
        total_eng = sum(r["likes"] + r["favs"] + r["comments"] for r in eng_pool)
        total_read = sum(r["read"] for r in eng_pool)
        if total_read:
            add(f"6. 全部有阅读笔记整体互动率 **{total_eng / total_read * 100:.2f}%**；评论普遍为 0，互动深度待加强。")

    fresh = [r for r in rows if r["status"] == "新发·待数据"]
    if fresh:
        add("\n## 四、近期新发（数据待生成）\n")
        for r in fresh:
            add(f"- 《{r['title']}》— {r['type']}，{r['post']} 发布，曝光/点击率尚未回传。")

    add("\n## 五、建议\n")
    add("1. 封面保持高对比 + 钩子标题；新笔记 48 小时内重点看封面点击率，明显低于均值可换封面。")
    add("2. 收藏率高的工具/实操选题可做成系列，固化预期。")
    add("3. 评论区主动抛问题，补齐评论这一最弱环节。")
    add("4. 保持稳定更新频率，比单篇爆款更能抬账号权重。\n")

    md = out_dir / f"数据分析-{today}.md"
    csv = out_dir / f"notes-{today}.csv"
    md.write_text("\n".join(L), encoding="utf-8")

    lines = ["title,type,post,imp,read,ctr_pct,likes,favs,comments,shares,avg_view_s,eng_rate_pct,status"]
    for r in rows:
        t = r["title"].replace('"', "'")
        lines.append(f'"{t}",{r["type"]},{r["post"]},{cell(r["imp"])},{cell(r["read"])},{cell(r["ctr"])},'
                     f'{r["likes"]},{r["favs"]},{r["comments"]},{r["shares"]},{cell(r["avg_view"])},'
                     f'{cell(r["eng_rate"])},{r["status"]}')
    csv.write_text("\n".join(lines), encoding="utf-8")
    print("wrote", md)
    print("wrote", csv)


if __name__ == "__main__":
    main()
