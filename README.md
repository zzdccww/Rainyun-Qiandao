# 雨云自动签到（GHA 版）

雨云每日自动签到工具，使用 GitHub Actions 定时运行，支持单账号签到、服务器到期检测与自动续费，并通过 Telegram 通知结果。

> WebUI 已移除，配置统一通过 GitHub Secrets 传入。

## 功能特性

- 单账号签到（用户名/密码）
- 适配新版每日签到弹窗，自动选择积分奖励；支持 Cap 人机验证按钮和腾讯验证码，以“已完成”或“今日已签到”确认结果。
- 服务器到期检查与自动续费（API Key 可选）
- Telegram 通知
- GitHub Actions 定时运行

## 快速开始（GitHub Actions）

1. Fork 本仓库。
2. 进入仓库 Settings → Secrets and variables → Actions，添加下方 secrets。
3. 进入 Actions，手动触发 `Rainyun Checkin` workflow（workflow_dispatch）。
4. 定时触发：默认 UTC 01:00（北京时间 09:00）。

## Secrets 列表

### 必填

- `RAINYUN_USER`：雨云账号用户名
- `RAINYUN_PWD`：雨云账号密码
- `TG_BOT_TOKEN`：Telegram Bot Token
- `TG_USER_ID`：Telegram Chat ID

### 可选

- `RAINYUN_API_KEY`：用于服务器到期检测与自动续费
- `RAINYUN_ACCOUNT_ID`：账号 ID（用于区分与 cookie 文件名）
- `RAINYUN_ACCOUNT_NAME`：账号备注名
- `AUTO_RENEW`：是否自动续费（true/false，默认 true）
- `RENEW_THRESHOLD_DAYS`：续费阈值天数（默认 7）
- `RENEW_PRODUCT_IDS`：续费白名单（逗号分隔的产品 ID）
- `TG_API_HOST`：Telegram API 代理
- `TG_PROXY_HOST` / `TG_PROXY_PORT` / `TG_PROXY_AUTH`：Telegram 代理设置

## 游戏云积分续期

使用游戏云管理页“免费续期 → 续期7天”对应的积分接口，每次续期 7 天。程序按服务器详情中的实时积分报价检查余额，不使用固定价格；例如服务器 `28815` 当前报价为 2438 积分/7 天，之后可能变化。

只续期指定服务器时，设置 `RENEW_PRODUCT_IDS=28815`、`AUTO_RENEW=true`、`RENEW_THRESHOLD_DAYS=7`。每天签到后检查一次，仅在剩余时间不超过 7 天且积分足够时续期。白名单留空沿用全部游戏云均可续期的行为；填写后只续期白名单内的产品，错误的 ID 格式会中止任务。

续期后回查到期时间，确认至少延长 7 天才报告成功。积分不足、查不到目标服务器、报价异常、API 失败或到期时间未确认延长都会在通知中列出，并使 Actions 显示失败。续期 POST 超时后不自动重发，需要先核对到期时间和积分，避免重复扣费。

## 运行说明

- 定时触发使用 UTC 时间：`0 1 * * *` 即北京时间每天 09:00。
- 也可在 Actions 页面手动触发 workflow_dispatch。
- 当前 workflow 采用 **Docker 方式运行**：镜像由仓库内 Dockerfile 构建，单次运行后退出。
- 同一仓库的本 workflow 串行运行，手动测试与定时任务重叠时排队等待，不中断正在执行的任务。
- Actions 中的 Chromium 在 Xvfb 虚拟显示器内运行（`CHROME_HEADLESS_MODE=false`），采用 Rainyun-QingLong 的 ChromeDriver 兼容设置：排除默认自动化开关，清理新页面中的 `cdc_` / `$cdc_` 标记，窗口为 1280×900，并禁用后台节流。保留浏览器自身的 User-Agent 和原生 API，不加载完整 `stealth.min.js`。这些设置只应用于 Linux 有头模式；Docker 镜像包含 `xvfb` 和 `xauth`，workflow 使用 `xvfb-run` 启动入口脚本。
- 签到或配置了 API Key 的续费检查失败时，任务返回非零退出码，Actions 会显示失败；未配置 API Key 的续费跳过不算失败。
- 每次运行结束后自动删除本 workflow 中超过 7 天的已完成 Actions 记录（包括其日志和产物），保留当前任务和正在运行的任务。保留天数可通过 `.github/workflows/rainyun.yml` 中的 `ACTIONS_RETENTION_DAYS` 修改；清理失败不会影响签到结果。
- 手动触发时可勾选 `cleanup_only`，仅清理旧记录，跳过签到、续费和通知。

## 本地验证

使用 Python 3.11 安装 `requirements.txt` 后，运行 `python -m unittest discover -s tests -v`。workflow 清理逻辑测试还需要 Node.js，未安装时会跳过。测试不登录真实账号、不执行续费、不发送通知，也不删除真实 Actions 记录。

本机安装 Chrome 后，设置 `RAINYUN_BROWSER_TESTS=1` 再运行上述命令，可额外验证本地页面的奖励选择、已签到和验证码交互。此测试使用静态页面，不访问真实账号。

Cap 组件通过 Shadow DOM 内的“点击验证”按钮启动，使用 2 个 worker 为验证 iframe 留出 CPU，最多等待 120 秒供组件加载、验证计算及领取回调完成。组件验证通过仍须等到签到页显示完成；网站拒绝验证或组件加载超时会报错，不重复点击领取。平台可能拒绝特定浏览器或网络环境，此时页面交互测试通过不能代替真实签到验证。线上验证记录见 [verification.md](verification.md)。

## 项目结构（简化）

```
rainyun/
├── scheduler/        # 定时任务（cron 执行/多账户运行器）
├── browser/          # Selenium 浏览器（登录/签到/验证码）
├── notify/           # Telegram 通知
├── server/           # 服务器管理与自动续费
├── data/             # 数据模型与存储（Account/Settings）
└── api/              # 雨云 API 客户端封装
```

## 常见问题

### 一键签到报 “Unable to obtain driver for chrome”
容器内已预装 chromium 与 chromium-driver。若仍报错，可检查 `CHROMEDRIVER_LOG_PATH` 日志输出。

### cookies 在哪里
每个账号独立保存：`data/cookies/cookies_<account_id>.json`

## 致谢

本项目基于以下仓库二次开发：

| 版本 | 作者 | 仓库 | 说明 |
|------|------|------|------|
| 原版 | SerendipityR | https://github.com/SerendipityR-2022/Rainyun-Qiandao | 初始 Python 版本 |
| 二改 | fatekey | https://github.com/fatekey/Rainyun-Qiandao | Docker 化改造 |
| 三改 | Jielumoon | 本仓库 | Web面板+多通知渠道+稳定性优化+自动续费 |
| Cap 参考 | LMTXQ | https://github.com/LMTXQ/Rainyun-QingLong | Linux 有头浏览器与 ChromeDriver 兼容设置（参考提交 `754eb8a`） |
