# 签到修复验证

## 故障依据

- 2026-10-05：[Actions 37261390652](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/37261390652)。
- 2026-10-06：[Actions 37415170629](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/37415170629)。
- 两次运行均安装 ddddocr 1.5.6，检测到 3～5 个候选框；SIFT 最低匹配率为 0.0000 或 0.0400，五次重试后签到失败，最终统计均为 `签到 0/1`。
- 策略选择原来只判断结果对象是否存在，导致低分 SIFT 结果阻断模板策略。调度入口在业务失败后仍返回 0，因此 Actions 显示成功。

## 改动与兼容性

- 根据 [PyPI 官方发布页](https://pypi.org/project/ddddocr/)，固定使用 ddddocr 1.6.1，保持 Python 3.11 和 CPU 推理。
- OCR 与检测实例按新版 API 明确区分，移除旧版本初始化回退及 Pillow 全局兼容补丁。
- 每个匹配策略先校验三个唯一坐标和有限、达标的匹配率，再决定是否命中；不合格结果继续尝试下一策略。
- 常量图返回零模板匹配率，避免 OpenCV 将无有效特征的图片视为完美匹配。
- Linux 使用 headless OpenCV，Windows/macOS 使用标准 OpenCV，避免两个包覆盖同一 `cv2` 模块。
- 签到失败或续费检查结果标记失败时，完成通知后返回 1；已经签到和未配置 API Key 的续费跳过不算失败。
- Actions 的失败日志步骤读取宿主机挂载路径，避免误读只存在于容器内的 `/logs`。

## 验证结果

- Python 源码编译：通过。
- Workflow YAML、四段 shell、内嵌配置生成 Python 和入口 shell 语法：通过。
- `python -m unittest discover -s tests -v`：19 项测试全部通过，包含实际 OCR/检测模型推理、合成小图匹配、无效策略切换和调度通知/退出码验证。
- `uv pip check --python .venv/Scripts/python.exe`：27 个已安装依赖兼容。
- Linux Python 3.11 依赖解析：通过；ddddocr 1.6.1、OpenCV headless 4.12.0.88、NumPy 2.2.6 和 ONNX Runtime 1.30.0 可共同解析。

## 发布与验证边界

本地 Docker 引擎不可用；容器构建已在下述 GitHub Actions 运行中通过。本地测试没有登录真实账号、执行续费或发送通知；经用户批准后的线上验证使用现有账号和配置。合成图片只能验证策略切换和模型 API，无法证明当前线上验证码必然识别成功。

2026-10-06 已将修复提交 `a5776e417b21f0dd0f7121dffddbe52330556df9` 推送到 main，并手动触发 [Actions 37486870893](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/37486870893)。本次容器确认安装 ddddocr 1.6.1，任务与 workflow 均成功。北京时间 23:23 的业务日志确认：

- 今日已签到（每日签到模块显示“已完成”），跳过签到流程。
- 签到 `1/1`，续费检查 `1/1`。
- Telegram 推送成功。

10 月 6 日这次属于“已签到”路径，未执行线上验证码识别。

2026-10-07 在未签到状态下手动触发 [Actions 37550622765](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/37550622765)，运行版本为 `002fd5e650e085dda7577c092bed3de070bd8d26`。容器安装 ddddocr 1.6.1，workflow 成功；北京时间 08:13 的业务日志确认：

- 第 1、4 次尝试的低分 SIFT 结果被拒绝后，继续执行模板策略；模板结果也未达阈值，刷新重试。
- 第 2、3 次因低置信度小图过多而刷新，未提交无效结果。
- 第 5 次 SIFT 匹配率为 `1.0000 / 0.5333 / 0.6500`，提交后明确记录“验证码通过”。
- 页面每日签到模块显示“已完成”，记录“签到成功”，本次获得 500 积分，余额 72024。
- 最终签到 `1/1`，续费检查 `1/1`，Telegram 推送成功。

此次完成真实验证码识别、提交和奖励到账验证，但消耗了五次尝试，不能据此推断后续验证码每次均可成功。验收时需同时查看 Actions 状态和业务日志，最终统计应为 `签到 1/1`；仅构建成功不能视作签到成功。无需变更 Secrets 或迁移数据，workflow 会重新构建镜像。

如需回滚，撤销本次修复提交并重新构建镜像。恢复旧调度入口会再次出现业务失败但 Actions 显示成功的行为。

## Actions 历史清理（2026-10-07）

按用户选定范围删除 7 天前的已完成运行，共删除 146 条，无失败；保留最近 4 条运行，无正在执行的任务。旧运行的日志和产物一并删除，本记录中指向已清理历史运行的链接将无法再访问。

`.github/workflows/rainyun.yml` 新增独立 cleanup job，在签到任务结束（包括失败）后执行，默认保留 7 天。分页获取当前 workflow 的运行，只删除已完成且创建时间早于截止时间的记录，跳过当前运行及进行中的任务。删除权限仅授予 cleanup job，签到 job 仅授予源码读取权限；cleanup 失败不会影响签到结果。手动输入 `cleanup_only=true` 可跳过签到、续费和通知，仅执行清理。

- 新增 8 项清理逻辑测试，覆盖截止时间边界、运行中/当前任务保护、分页调用、无效配置、重复删除和权限错误；总计 27 项测试通过。
- workflow YAML、权限及 cleanup-only 配置检查通过。
- [线上 cleanup-only 运行 37552013243](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/37552013243)：清理 job 及步骤均成功，签到 job 已跳过；日志显示保留最近 7 天、删除 0 条（旧记录已在此前清理）。线上剩余 5 条记录，其中 1 条为本次清理验证，七天前的已完成记录为 0。实际自动 DELETE 分支由模拟测试覆盖，此次线上没有可删除目标。

清理保留天数可在 workflow 的 `ACTIONS_RETENTION_DAYS` 中修改。撤销本次 workflow 改动可停止自动清理，已经删除的记录不能恢复。

## 新版每日签到弹窗（2026-11-29）

旧实现已保存到远程分支 `legacy/checkin-before-2026-11-29`，提交 `3ebcf9e`，同时保留工作区原有的两个 Chromium 窗口参数。该分支用于回退参考，旧页面定位已无法适配当前站点。

故障依据：[Actions 46229382934](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46229382934) 登录成功，但奖励页无法找到旧的每日签到模块，最终签到 `0/1`。在用户已登录的 Chrome 中实际探查确认：

- 每日签到入口已改为 `button.daily-check-in-task`，不再是包含领取链接的 div 卡片头部。
- 点击入口后显示每日签到弹窗，必须选择“500 积分”或“抽奖券 × 1”。脚本保持积分奖励用途，明确按积分文案选择，不依赖按钮顺序。
- 实际点击积分选项后直接成功，未出现验证码；弹窗显示“今日已签到 / 已领取 500 积分，明天再来”，入口显示“已完成”，余额从 91586 增至 92086。

新版脚本先读取签到入口状态，未完成时打开弹窗并选择积分，然后等待完成状态或验证码。只有检测到验证码时才切换 iframe 并调用既有处理器；无论验证码是否出现，都需确认签到完成。其他积分任务中的“已完成”、隐藏弹窗或仅点击成功不会被当成签到成功。

验证：设置 `RAINYUN_BROWSER_TESTS=1` 后执行全部测试，42 项通过，包括 11 项新增页面逻辑测试和 4 项真实 Chrome 静态页面交互测试。覆盖积分/抽奖券顺序变化、无验证码完成、已签到、验证码完成及恢复主文档、领取未完成和失败路径。`git diff --check` 通过。

新版提交 `d41cd6f892dbc9871da7d6cef4b14ce449b81811` 已推送至 main，并手动触发 [Actions 46240574380](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46240574380)。容器构建、签到任务与清理任务均成功。北京时间 16:02 的业务日志确认登录成功，识别每日签到入口“已完成”，签到 `1/1`、续费检查 `1/1`，余额为 92086、本次增量 0，Telegram 推送成功。

浏览器探查已经完成今天签到，因此此次 Actions 验证了已签到分支；修改后的脚本领取分支由真实 Chrome 本地页面回归覆盖，尚不能据此声称在下一次线上未签到状态也已验证。

无需调整 Secrets、依赖或数据库；推送 main 后镜像重新构建即可生效。

## 指定游戏云 7 天续期（2026-11-29）

用户确认目标为游戏云 `28815`，使用“免费续期 → 续期7天”。从已登录页面读取 Vue 组件的续期方法，确认请求参数仍为 `duration_day=7`、`product_id=28815`、`product_type=rgs`，可以复用现有 `/product/point_renew` 接口。当前页面的 7 天报价为 2438 积分，到期时间为北京时间 2026-12-12 20:55:40，尚未达到 7 天续期阈值。

修复续期链路中的失败状态丢失：服务器查询、积分、价格、目标缺失或续期错误会传递到调度结果并返回非零退出码。删除无效报价使用历史默认值的行为；续期后回读到期时间确认延长至少 7 天。GET 保留网络重试，续期 POST 网络异常不重发，避免响应丢失后重复扣费。阈值按实际剩余时间比较，避免将 7 天多的时间取整后提前续费。workflow 对白名单格式进行严格校验，并将各次运行串行化。

新增 25 项续期测试通过，覆盖指定目标、7 天请求参数、动态价格、阈值边界、积分不足、无效白名单/报价/到期时间、查询和续期失败、回读确认、重复运行及 POST 不重试。

线上验证 [Actions 46258185897](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46258185897) 成功：配置生成、Docker 构建、签到/续费检查和 cleanup job 均成功。业务日志确认检查到 1 台服务器，续费白名单为 `28815`，服务器剩余 13 天，超过 7 天阈值而跳过续期；没有执行扣费 POST。本次真实扣费续期尚未发生。

部署需将 `RENEW_PRODUCT_IDS` 设为 `28815`，`AUTO_RENEW` 设为 `true`，`RENEW_THRESHOLD_DAYS` 设为 `7`；继续使用现有 API Key。回滚可撤销本次续期代码提交；如需先停用扣费，将 `AUTO_RENEW` 设为 `false`。回滚不会恢复已经扣除的积分。

## Cap 人机验证（2026-11-30）

[定时运行 46363485196](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46363485196) 登录成功，选择 500 积分后 15 秒内没有检测到旧腾讯 iframe 或完成状态，签到 0/1。服务器 28815 续费检查正常，剩余 12 天而跳过，Telegram 推送和清理旧记录均成功。

实际页面确认选择积分后新增“人机验证”弹窗 `.cap-captcha-dialog`，内部异步挂载 `<cap-widget>`；组件按钮是 open Shadow DOM 内的 `.captcha-trigger[role=button]`。脚本此前只识别 `tcaptcha_iframe_dy`，漏掉了新组件。浏览器网络记录显示 Cap `/challenge`、`/redeem`，随后 `/user/reward/tasks` 请求均返回 200；页面显示“今日已签到 / 已领取 500 积分”，积分从 92086 增为 92586。观察到此结果时已完成签到，不能将后续已签到运行视作新脚本领取成功的证明。

新增 Cap 弹窗识别与 Shadow DOM 标准按钮操作，最多等待 120 秒，以签到完成状态确认结果。组件延迟挂载时继续等待，禁用按钮和已在验证的组件不重复点击；验证失败、拒绝或超时均返回失败，不重复领取。保留腾讯验证码分支。

新增 8 项真实 Chrome 静态页面测试，覆盖正常验证、延迟挂载、禁用按钮、验证中不重入、组件错误、网站拒绝、验证通过但签到未完成、组件不加载。完整 75 项测试通过。独立本地无头 Chrome 的官方组件测试收到 Cap `/challenge` HTTP 403（`Blocked`），未进行后续计算；这是隔离环境的真实访问拒绝，不能声称新代码已经完成线上自动领取。

在临时分支 `test/cap-widget-2026-11-30` 用同一生产 Docker 进行不登录、不签到、不续期的官方组件对照：

- [无头 Chrome + 旧注入 46371013140](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46371013140)：`/challenge` 返回 403 Blocked。
- [Xvfb + 旧注入 46371617171](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46371617171)：`/challenge` 返回 200，但随后环境检测 `instr_timeout`。
- [Xvfb + 原生浏览器 46372368082](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46372368082)：约 3.07 秒完成验证，`/challenge`、`/redeem` 返回 200。没有登录、提交签到请求、使用返回 token 或扣费。

因此 Actions 改为 Xvfb 中的原生 Chromium，Docker 安装 xvfb/xauth，workflow 使用 `xvfb-run` 启动正式入口；移除旧脚本注入与镜像内的脚本文件。其他部署方式保留既有 headless 选项；使用新 Cap 时应提供显示器并设置 `CHROME_HEADLESS_MODE=false`。

完整回归增加浏览器模式测试后为 76 项，全部通过。首次正式启动测试 [46374696975](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46374696975) 卡在直接作为容器主进程的 Xvfb 启动阶段，尚未进入程序或登录，已主动取消取日志。加入 Docker `--init` 处理进程信号，并将 Xvfb 错误输出到 stderr、业务步骤限定 10 分钟后，[完全相同启动命令的探针 46377251667](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46377251667) 成功，约 3.65 秒完成 Cap 验证并正常退出。

最终正式运行 [46377676351](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/46377676351) 使用提交 `1b3d9c9`，构建、账号任务和清理均成功。北京时间 15:59 的日志确认登录成功，今日已签到，积分 92586，本次增加 0；签到 1/1、续费检查 1/1，服务器剩余 12 天而跳过续期，Telegram 推送成功，保留 7 天、删除 0 条历史记录。

发布已完成，真实 Cap 组件在 Actions 的验证已通过；由于当天奖励已在浏览器检查中领取，最新正式任务验证的是已签到分支，完整未签到领取仍须下一次每日任务确认。旧实现保留在既有 legacy 分支，回滚环境变更会恢复此前不能适配 Cap 的无头/注入组合；临时探针分支没有合入 main。

## Cap 自动化浏览器拒绝排查（2026-12-11）

[正式运行 48700858803](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/48700858803) 登录成功并选择 500 积分，随后 Cap 保持“正在验证”至 120 秒超时，签到 `0/1`。续费检查成功；目标服务器剩余 8 天，超过 7 天阈值，因此跳过续费、没有扣除续期积分。Telegram 通知成功。

[官方组件探针 48705192717](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/48705192717) 使用生产 Docker 和原生 Chromium，不登录、不签到、不续费。Cap `/challenge` 返回 200、`/redeem` 返回 204，组件在约 5.77 秒后明确返回 `instr_blocked` / `Instrumentation blocked (automated_browser)`。探针中的未登录用户接口 403 没有证据表明它导致此 Cap 拒绝。

Selenium 启用 Chrome 浏览器控制台日志；Cap 组件明确报告 `automated_browser` 时立即失败并说明平台拒绝自动化浏览器，避免继续等待 120 秒。新增单元测试模拟该组件错误。完整本地测试 77 项通过，12 项真实 Chrome 用例因未设置 `RAINYUN_BROWSER_TESTS=1` 而跳过；源码编译和 `git diff --check` 通过。该改动能准确报告故障，不能让当前被平台拒绝的自动化签到成功，也没有尝试规避平台检测。

正式验证运行 [48707910319](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/48707910319) 确认改动已部署：Docker 构建和 cleanup job 成功；账号任务按预期以退出码 1 结束。日志确认登录成功并选择 500 积分后，Cap 在约 3 秒内报出 `instr_blocked: automated_browser`，签到结果为 `0/1`，没有继续等待 120 秒。续费检查正常，目标服务器剩余 8 天、超过 7 天阈值，因此跳过且未扣积分；Telegram 通知成功。线上结果确认故障原因与诊断日志，签到仍受平台拒绝自动化限制。

## Cap 浏览器兼容配置修复（2026-12-12）

### 当前结论

此前 `automated_browser` 只证明当时的浏览器配置被拒绝，不能据此断定其他 Selenium 配置均不可用。参考 [Rainyun-QingLong 提交 754eb8a](https://github.com/LMTXQ/Rainyun-QingLong/blob/754eb8a59bf008629439c2a70e4d84340ae96f94/RainYun/RainYun.py#L1122-L1254)，其“干净模式”包含自动化开关排除及 ChromeDriver 标记清理，和此前项目仅使用 Xvfb 的配置有实质区别。

- [对照运行 48919332836](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/48919332836)：当前配置约 3.11 秒、调整窗口/节流/worker 后约 2.06 秒，均返回 `instr_blocked: automated_browser`。两组均为 Chromium 156、4 核、1920×1080 虚拟屏幕，且 `navigator.webdriver=true`。因此窗口和调度调整本身没有解决拒绝。
- [上游配置运行 48919945169](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/48919945169)：相同生产 Docker，采用上游配置后官方 Cap 组件约 4.65 秒完成，`error=null`。探针没有登录、请求签到奖励或使用返回 token；它证明此配置能通过组件验证，尚不能代替正式签到验收。

Linux 有头模式现采用该组 ChromeDriver 设置、1280×900 窗口、后台节流禁用及新文档标记清理；不替换原生 API 或 UA，也不加载完整 stealth 脚本。Cap 按钮仍由 Selenium 标准点击，启动前设置 2 个 worker；仍需看到每日签到完成，拒绝或失败不重试领取。配置脚本失败会关闭浏览器并报告启动失败。其他浏览器模式维持既有行为。

设置 `RAINYUN_BROWSER_TESTS=1` 后完整 unittest 79 项全部通过，包含真实 Chrome 的标记清理及原生函数保留验证、Cap 页面回归、续费和 Actions 清理测试。源码编译和 `git diff --check` 通过。无需新增 Secrets、依赖或迁移，现有 workflow 会重新构建镜像；撤销本次代码提交可回滚浏览器设置。

修复提交 `47c8a52` 已推送到 main，正式运行 [48920678088](https://github.com/zzdccww/Rainyun-Qiandao/actions/runs/48920678088) 构建、账号任务和 cleanup job 全部成功。北京时间 10:43 的业务日志确认：登录成功，打开每日签到并选择 500 积分，点击 Cap 后页面显示“今日已签到”；本次获得 500 积分，余额从 96648 增至 97148。最终签到 `1/1`、续费检查 `1/1`，Telegram 推送成功。这次验证了完整未签到领取链路。

目标服务器 `28815` 的到期时间为北京时间 2026-12-19 20:55:40；验证时实际剩余约 7 天 10 小时，仍超过 7 天阈值，按规则跳过续费，没有扣除续期积分。业务日志中“剩余 7 天”是显示取整，不代表已经进入阈值。清理 job 删除 2 条超过 7 天的已完成运行。
