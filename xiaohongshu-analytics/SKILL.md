---
name: xiaohongshu-analytics
name_en: Xiaohongshu Analytics
name_zh: 小红书数据分析
version: 2.0.0
description: Read-only analysis of the Xiaohongshu creator account — 7-day trends, per-note impressions/reads/cover CTR/engagement/watch time, fan profile. Uses external reusable login state; templates run from the agent's own work directory with isolated outputs and no shared profile.
description_zh: 只读分析小红书创作账号：近 7 天趋势、逐篇曝光/阅读/封面点击率/互动/观看时长、粉丝画像。登录态外置复用；模板在智能体自身目录运行，产物按次隔离，不锁共享 profile。
argument-hint: Ask about account performance, specific notes, or a date range
argument-hint-en: Ask about account performance, specific notes, or a date range
argument-hint-zh: 说明要看账号趋势、哪些笔记或时间范围
metadata:
  owner: local
---

# 小红书数据分析（模板化 / 凭据外置 / 并发隔离）

## 何时使用

- 复盘账号数据、比较笔记表现、寻找选题方向。
- 导出笔记指标表（CSV）或生成分析报告。

## 设计原则（先读）

- **技能不绑定固定仓库路径**。`templates/` 是起点模板；调用时由智能体复制到**自己的工作目录**再执行，不假设脚本住在某个固定文件夹。
- **凭据外置**。与发布技能共用同一份 `storage_state` JSON；解析顺序：`--state-file` → `XHS_STATE_FILE` → `XHS_CREDENTIAL_DIR/xhs-state.json` → `~/.xhs/xhs-state.json`。技能与模板不保存任何 cookie/账号。
- **并发安全**。抓取用临时浏览器上下文注入登录态，不绑持久 profile；原始 JSON、截图、报告、CSV 都落在自己工作目录的 `runs/<run_id>/`，多智能体可同时分析，互不覆盖。

## 模板文件

`templates/`：

- `xhs_session.py`：凭据解析与隔离上下文助手。
- `xhs_fetch.py`：只读抓取接口与页面截图，存 `stats_raw.json`。
- `xhs_analyze.py`：读 `stats_raw.json` 生成 Markdown 报告与 CSV。

使用时把三个文件一起复制到本次任务工作目录；接口样式或字段变动时，按本文件「接口与口径」就地调整模板。

## 工作流

1. **检查登录态**（复用发布技能的状态文件）：
   ```
   python xhs_fetch.py --check-login   # 若模板未提供检查入口，打开主页判断是否出现登录墙
   ```
   失效时先按发布技能 `--login-only` 扫码生成状态文件。
2. **抓取**（只读，无头默认）：
   ```
   python xhs_fetch.py --workdir ./my-task
   ```
   产物在 `./my-task/runs/<run_id>/`：`stats_raw.json` + 看板/笔记截图。
3. **分析出报告**：
   ```
   python xhs_analyze.py --workdir ./my-task
   ```
   自动取最新 run 的 `stats_raw.json`；也可用 `--input` 指定、`--out-dir` 指定输出目录。
4. 按下方口径解读，结论回传给调用方。

## 接口清单（creator.xiaohongshu.com，携带登录 cookie）

| 用途 | 路径 |
|---|---|
| 账号近 7 日趋势 | `/api/galaxy/v2/creator/datacenter/account/base` |
| 逐篇分析列表 | `/api/galaxy/creator/datacenter/note/analyze/list` |
| 已发布列表 | `/api/galaxy/v2/creator/note/user/posted` |
| 单篇日曲线 | `/api/galaxy/creator/datacenter/note/base?note_id=...` |
| 粉丝总量 | `/api/galaxy/creator/data/fans/overall_new` |
| 粉丝画像 | `/api/galaxy/creator/data/fans_portrait_new` |
| 活跃粉丝 | `/api/galaxy/creator/data/active_fans_new` |
| 粉丝来源 | `/api/galaxy/creator/data/fans_source` |

抓取方式：打开对应页面监听 JSON 响应（`content-type` 含 json、URL 含 note/stat/data/analy/overview/fans），留存响应体；需要单篇曲线时再按 `note_id` 拉取。

## 字段口径

- **封面点击率 CTR** = 阅读 / 曝光；接口 `coverClickRate` 为小数，展示时 ×100 保留 1 位。
- **互动率** =（点赞 + 收藏 + 评论）/ 阅读。
- **平均观看时长**：`view_time_avg`，单位秒。
- **净涨粉** = 新增关注 − 取消关注。
- 曝光 `imp_count`、阅读 `read_count`、赞 `like_count`、藏 `fav_count`、评 `comment_count`、分享 `share_count`、涨粉 `increase_fans_count`。
- 新发布笔记接口可能暂缺曝光/CTR/观看，展示为「—」，不计入 CTR 均值。

## 分析方法

- **横向**：按 CTR、阅读、互动率排序，定位 Top 与 Bottom；收藏高的选题标记为工具/干货型。
- **纵向**：单篇 2h / 24h / 72h 曲线（用单篇日曲线接口扩展）。
- **归因**：
  - CTR 低 → 封面/标题问题；
  - CTR 高但互动低 → 内容与承诺不符；
  - 收藏高 → 工具/实操选题，可系列化；
  - 评论长期为 0 → 引导互动不足。
- **输出**：趋势表、单篇表、关键发现、下周动作建议。

## 局限与扩展

- 默认只取分析页第 1 页（最近约 10 篇）；全量历史需在列表接口翻页扩展。
- 响应体大于约 400KB 时截断；单篇明细按需单独拉取。
- 模板只做只读抓取，不触发任何发布/互动动作。

## 并发与隔离规则

- 每个智能体/每次任务独立工作目录，产物只写自己的 `runs/<run_id>/`。
- 不绑定共享持久 profile；临时上下文之间不共享磁盘状态。
- 分析为只读，可与其他只读任务并行；不要与扫码登录步骤并发。

## 组合技能

- 发布后的表现数据回到本技能复盘；选题与封面方向可交回发布/视频制作类技能。
