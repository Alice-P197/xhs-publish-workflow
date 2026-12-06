# XHS Publish Workflow

一套面向小红书创作服务平台（creator.xiaohongshu.com）的 **半自动发布** 与 **只读数据分析** 脚本工作流。基于 Playwright 驱动无头/有头浏览器，凭据外置、按次隔离产物，发布前默认停下等待人工确认；分析侧只做抓取与报表，不触发任何发布或互动动作。

> 本仓库为独立脚本模板集合，**非小红书官方项目**。平台页面结构、选择器与接口可能随改版调整，遇到失效时请按本文「平台机制」一节核对并就地更新模板。

---

## 目录结构

```text
xhs-publish-workflow/
├── xiaohongshu-publish/
│   ├── SKILL.md                 # 发布流程说明、平台机制、风控规则
│   ├── .skill-metadata.yaml     # 触发示例与提示词模板
│   └── templates/
│       ├── xhs_session.py       # 凭据解析、隔离浏览器上下文、登录保存共用助手
│       └── xhs_publish.py       # 上传素材、填写标题/正文/话题/封面、原创声明、提交发布
└── xiaohongshu-analytics/
    ├── SKILL.md                 # 分析口径、接口清单、归因方法
    ├── .skill-metadata.yaml      # 复盘/对比/导出示例
    └── templates/
        ├── xhs_session.py       # 与发布侧共用同一份登录态解析逻辑
        ├── xhs_fetch.py         # 只读监听 JSON 响应并落盘 stats_raw.json 与页面截图
        └── xhs_analyze.py       # 读取 stats_raw.json，生成 Markdown 报告与 CSV
```

两套技能共用同一份 `storage_state` 登录态；发布侧负责把素材送到平台，分析侧负责回收表现数据。

---

## 环境要求

- Python 3.10+
- [Playwright](https://playwright.dev/python/) 及其 Chromium 浏览器

安装依赖（在你自己的项目虚拟环境中执行）：

```bash
pip install playwright
playwright install chromium
```

脚本不绑定固定仓库路径：使用时把对应 `templates/` 下的文件复制到本次任务的工作目录，在该目录下运行。

---

## 凭据与登录态

### 凭据外置设计

脚本与模板内**不保存**任何 cookie、账号、密码或本地用户目录。登录态是一份可复用的 Playwright `storage_state` JSON（cookies + localStorage），运行时按以下顺序解析：

1. 命令行 `--state-file`
2. 环境变量 `XHS_STATE_FILE`
3. 环境变量 `XHS_CREDENTIAL_DIR` 下的 `xhs-state.json`
4. 当前用户家目录 `~/.xhs/xhs-state.json`

### 检查登录态（无头，不弹窗）

```bash
python xhs_publish.py --check-login
```

- 退出码 `0`：登录态有效；
- 退出码 `2`：登录态失效，需要重新扫码。

### 首次登录 / 失效后扫码（可见窗口）

```bash
python xhs_publish.py --login-only
```

扫码成功后脚本把 `storage_state` 写到解析出的状态文件，之后长期复用。该步骤使用临时持久目录，**不要并发执行**。

> **安全提醒**：状态文件属于敏感数据——不要提交进 Git、不要上传到同步盘、不要在日志或回复里打印其内容。本仓库内不包含任何状态文件、cookie 或令牌。

---

## 发布流程

### 1. 准备素材

- 成片：MP4（建议 H.264、`yuv420p`、BT.709、faststart）；或一组图文图片。
- 封面：按平台安全框制作，图文/视频封面比例以发布页为准。

### 2. 复制模板并确认登录态

把 `xhs_session.py` 与 `xhs_publish.py` 一起复制到本次任务的工作目录。

### 3. 上传并填写（默认停在发布前）

视频笔记：

```bash
python xhs_publish.py \
  --video a.mp4 \
  --title "不超过 20 字的标题" \
  --desc-file body.txt \
  --tags "example-topic,tag" \
  --cover cover.png \
  --original
```

图文笔记：把 `--video` 换成 `--images "1.png,2.png"`。

### 4. 人工复核

脚本生成 `runs/<run_id>/preview.png` 后停下，人工核对标题、正文、话题、封面与原创声明。

### 5. 确认发布

确认方式二选一：

- 在本次 `runs/<run_id>/` 目录创建 `.go` 文件触发发布；
- 或调用时直接带 `--publish`，填完即发（仅限已人工复核的场景）。

### 成功判定

捕获发布接口 `POST /web_api/sns/v2/note` 返回 HTTP 200 且响应体含 `success: true`；随后可到「笔记管理」核对审核状态。

### 命令参数

| 参数 | 说明 |
|---|---|
| `--video` | 视频文件路径（与 `--images` 二选一） |
| `--images` | 逗号分隔的图片路径列表 |
| `--title` | 标题，超过 20 字自动截断 |
| `--desc` | 正文文本（与 `--desc-file` 二选一） |
| `--desc-file` | 正文文本文件路径（UTF-8） |
| `--tags` | 逗号分隔的话题名列表 |
| `--cover` | 自定义封面图路径 |
| `--original` | 开启原创声明 |
| `--publish` | 填完即发；不加则等待 `.go` 文件确认 |
| `--check-login` | 仅检查登录态后退出 |
| `--login-only` | 打开扫码窗口并保存登录态 |
| `--headed` | 使用可见浏览器窗口运行 |
| `--workdir` | 本次运行工作目录，产物落到其 `runs/` 下 |
| `--state-file` | 覆盖默认登录态文件路径 |
| `--login-timeout` | 等待扫码/登录超时秒数，默认 300 |

---

## 数据分析流程

### 1. 抓取（只读，无头默认）

```bash
python xhs_fetch.py --workdir ./my-task
```

产物落在 `./my-task/runs/<run_id>/`：`stats_raw.json` 加上看板/笔记页面截图。

### 2. 生成报告

```bash
python xhs_analyze.py --workdir ./my-task
```

脚本自动取最新一次 run 的 `stats_raw.json`；也可用 `--input` 指定原始 JSON、`--out-dir` 指定输出目录。输出：

- `数据分析-<日期>.md`：账号趋势、单篇表现、关键发现与建议；
- `notes-<日期>.csv`：标题、类型、发布时间、曝光、阅读、封面点击率、赞藏评、平均观看时长、互动率、状态。

### 接口清单（携带登录 cookie）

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

### 指标口径

- **封面点击率 CTR** = 阅读 / 曝光；接口 `coverClickRate` 为小数，展示时 ×100 保留 1 位。
- **互动率** =（点赞 + 收藏 + 评论）/ 阅读。
- **平均观看时长**：`view_time_avg`，单位秒。
- **净涨粉** = 新增关注 − 取消关注。
- 曝光 `imp_count`、阅读 `read_count`、赞 `like_count`、藏 `fav_count`、评 `comment_count`、分享 `share_count`、涨粉 `increase_fans_count`。
- 新发布笔记接口可能暂缺曝光/CTR/观看，展示为「—」，不计入 CTR 均值。

---

## 平台机制要点（改版时据此更新模板）

- **发布按钮**：`xhs-publish-btn` 自定义组件（closed shadow DOM）。读取 `submit-disabled` / `submit-loading`，就绪后在宿主元素上派发 `new CustomEvent('publish', { bubbles: true, composed: true })`；普通 `<button>` 选择器找不到它。
- **话题**：TipTap 编辑器输入 `#` + 话题名 → 等待补全列表 → 回车选中（空格无效）；校验 `a.tiptap-topic[data-topic]`。话题名要精确，避免误选近似话题。
- **封面**：悬停缩略图 →「编辑封面」→ 找图片输入框 `input[accept*=image]` → 上传 → 点「完成」；找不到输入框时用文件选择器兜底。
- **原创声明**：点 `.original-wrapper .d-switch` → 弹窗勾选 `.d-checkbox` → 点「声明原创」→ 校验勾选状态。
- **弹窗遮挡**：等 `.d-modal-mask` 消失或按 Escape，再操作下一个控件。

---

## 并发与隔离规则

- 每个智能体/每次任务使用独立工作目录；产物只写自己的 `runs/<run_id>/`。
- 日常运行用临时浏览器上下文注入登录态，**不绑定磁盘持久 profile**；多个进程可同时各自发布/分析，互不覆盖、互不抢锁。
- `.go` 确认信号只放本次 run 目录，不放全局共享位置。
- 发布前按标题与已发布列表查重，避免重试或并发导致重复发文。
- 分析为只读，可与其他只读任务并行；不要与扫码登录步骤并发。

---

## 风控与合规

- 低频使用，建议每天 ≤ 1–2 条；当日触发发布上限（返回 `result: -14000`）不要当日重试。
- 发布前必须人工复核标题、正文、封面；脚本默认停在发布前，不自动提交。
- 不在产物、日志、提交信息里写入凭据、内网地址或个人隐私。
- 分析脚本只做只读抓取，不触发任何发布、点赞、评论或关注动作。

---

## 常见故障排查

- **话题没变成标签**：补全等待不足或话题名不精确；检查 `data-topic` 校验结果，必要时延长等待。
- **封面弹窗关不掉**：依次重试「完成 / 确定 / 使用 / 应用」，再用 Escape 兜底。
- **原创开关置灰**：先关闭遮挡弹窗，再滚动到开关；确认协议复选框已勾选。
- **登录态频繁失效**：检查状态文件是否被多进程覆盖；重新 `--login-only` 生成。

---

## 扩展建议

- 列表接口默认只取第 1 页（最近约 10 篇）；全量历史可在列表接口翻页扩展。
- 响应体大于约 400 KB 时截断；单篇明细按需单独拉取。
- 新增平台字段时，在 `xhs_analyze.py` 的行结构与输出表头同步补充。
