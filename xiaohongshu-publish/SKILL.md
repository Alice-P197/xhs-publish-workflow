---
name: xiaohongshu-publish
name_en: Xiaohongshu Publish
name_zh: 小红书发布
version: 2.0.0
description: Semi-automatically publish a video or image note to the Xiaohongshu creator platform. Login state is an external reusable credential; templates run from the agent's own working directory with isolated per-run outputs and no shared profile lock. Use when publishing to 小红书/创作服务平台, or fixing stuck topics / cover upload / original declaration.
description_zh: 半自动发布小红书视频/图文笔记。登录态作为外置可复用凭据；模板脚本在智能体自身工作目录运行，产物按次隔离，不锁共享 profile。用于发布笔记，或排查话题、封面、原创声明卡住的问题。
argument-hint: Provide the media path, title, body and cover
argument-hint-en: Provide the media path, title, body and cover
argument-hint-zh: 提供视频/图片、标题、正文与封面
metadata:
  owner: local
---

# 小红书半自动发布（模板化 / 凭据外置 / 并发隔离）

## 何时使用

- 发布视频或图文笔记到创作服务平台。
- 更换封面、补话题、开启原创声明。
- 检查登录态；处理发布卡在话题、封面、原创声明的问题。

## 设计原则（先读）

- **技能不绑定固定仓库路径**。`templates/` 下是起点模板；调用时由智能体把模板复制到**自己的工作目录**再执行，不假设脚本住在某个固定文件夹。
- **凭据外置**。技能与模板内不保存任何 cookie、账号、密码，也不写死用户目录。登录态是一份可复用的 `storage_state` JSON（cookies + localStorage），运行时按下列顺序解析：
  1. 命令行 `--state-file`
  2. 环境变量 `XHS_STATE_FILE`
  3. 环境变量 `XHS_CREDENTIAL_DIR` 下的 `xhs-state.json`
  4. 当前用户家目录 `~/.xhs/xhs-state.json`
- **并发安全**。日常运行用临时浏览器上下文注入登录态，**不绑定磁盘持久 profile**；每次运行产物落在自己工作目录的 `runs/<run_id>/` 下，多个智能体可同时各自发布/分析，互不覆盖、互不抢锁。唯一不能并发的步骤是扫码登录。

## 模板文件

`templates/`：

- `xhs_session.py`：凭据解析、隔离上下文、登录保存的共用助手。
- `xhs_publish.py`：发布流程脚本。

使用时把这两个文件一起复制到本次任务的工作目录（或子目录），在该目录运行；需要改选择器/字段时以本文件「平台机制」一节为准就地调整。

## 凭据：检查与创建

1. **检查登录态**（无头，不弹窗）：
   ```
   python xhs_publish.py --check-login
   ```
   退出码 0 = 有效；退出码 2 = 失效，需要重新登录。
2. **首次/失效后登录**（可见窗口扫码）：
   ```
   python xhs_publish.py --login-only
   ```
   扫码成功后脚本把 `storage_state` 写到解析出的状态文件，之后长期复用。该步骤使用临时持久目录，**不要并发执行**。
3. 状态文件属于敏感数据：不要提交 git、不要上传同步盘、不要在日志或回复里打印其内容。

## 标准发布流程

1. 准备素材：成片 mp4（yuv420p / bt709）或一组图片；封面按平台安全框制作（图文/视频封面比例以发布页为准）。
2. 复制模板到工作目录，确认登录态有效。
3. 上传并填写（停在发布前等待确认）：
   ```
   python xhs_publish.py --video a.mp4 --title "≤20字标题" --desc-file body.txt \
       --tags "example-topic,tag" --cover cover.png --original
   ```
   图文用 `--images "1.png,2.png"` 替代 `--video`。
4. 脚本生成 `runs/<run_id>/preview.png` 后停下；人工核对标题/正文/话题/封面/原创。
5. 确认方式二选一：
   - 在本次 `runs/<run_id>/` 目录创建 `.go` 文件触发发布；
   - 或调用时直接带 `--publish` 填完即发（仅限已人工复核的场景）。
6. 成功判定：捕获 `POST /web_api/sns/v2/note` 返回 HTTP 200 且 `success:true`；事后到「笔记管理」核对审核状态。

## 平台机制参考（2026-12 实测，改版时据此更新模板）

- **发布按钮**：`xhs-publish-btn` 自定义组件（closed shadow DOM）。读 `submit-disabled` / `submit-loading`，就绪后在宿主上派发 `new CustomEvent('publish',{bubbles:true,composed:true})`；按普通 `<button>` 选择器找不到。
- **话题**：TipTap 编辑器输入 `#` + 话题名 → 等补全列表 → 回车选中（空格无效）；校验 `a.tiptap-topic[data-topic]`。话题名要精确，避免误选近似话题。
- **封面**：悬停缩略图 →「编辑封面」→ 找图片输入框 `input[accept*=image]` → 上传 → 点「完成」；找不到输入框时用文件选择器兜底。
- **原创声明**：点 `.original-wrapper .d-switch` → 弹窗勾选 `.d-checkbox` → 点「声明原创」→ 校验 `input[type=checkbox].checked === true`。
- **弹窗遮挡**：等 `.d-modal-mask` 消失或按 Escape，再操作下一个控件。

## 关键接口样式（分析/查重可复用）

- 已发布列表：`/api/galaxy/v2/creator/note/user/posted`
- 逐篇分析：`/api/galaxy/creator/datacenter/note/analyze/list`
- 账号 7 日趋势：`/api/galaxy/v2/creator/datacenter/account/base`
- 单篇日曲线：`/api/galaxy/creator/datacenter/note/base?note_id=...`

## 并发与隔离规则

- 每个智能体/每次任务使用独立工作目录；产物只写自己的 `runs/<run_id>/`。
- 临时上下文之间不共享磁盘 profile；不要把多个进程绑到同一个持久目录。
- 确认信号 `.go` 只放本次 run 目录，不放全局共享位置。
- 发布前按标题与已发布列表查重，避免重试/并发导致重复发文。

## 风控与安全

- 低频使用，建议每天 ≤1–2 条；当日触发发布上限（`result: -14000`）不要当日重试。
- 发布前必须人工复核标题、正文、封面；脚本默认停在发布前，不自动提交。
- 不在产物、日志、提交信息里写入凭据、内网地址或个人隐私。

## 故障排查

- **话题没变成标签**：补全等待不足或话题名不精确；检查 `data-topic` 校验结果，必要时延长等待。
- **封面弹窗关不掉**：重试「完成/确定/使用/应用」，再用 Escape 兜底。
- **原创开关置灰**：先关闭遮挡弹窗，再滚动到开关；确认协议复选框已勾选。
- **登录态频繁失效**：检查状态文件是否被多进程覆盖；重新 `--login-only` 生成。

## 组合技能

- 视频/封面由视频制作类技能产出。
- 发布后的表现数据交给 `xiaohongshu-analytics` 抓取复盘。
