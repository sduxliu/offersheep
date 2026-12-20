# 工作区整改验证 · 2026-12-20

基线 `fabc6eb`。本次范围见[归档变更](../../../openspec/changes/archive/2026-12-20-streamline-command-palette/)和[术语](ontology.md)。最终 Web 构建主文件为 `App-2RjCh-Jv.js`。

| 场景 | 修复前 | 修复后证据 |
| --- | --- | --- |
| 快速打开 | 四个页签搜索词无结果，组字回车误执行，重开焦点丢失，共六项失败 | 键盘回归通过，tab-search 逐一跳转，commands-and-history 直接键入、去重和前进后退通过 |
| 伙伴名称 | 快捷命令和设置显示旧名，仍提示 Live2D | 两项失败测试转绿，验证自定义昵称与过期提示移除 |
| 配置表单 | 两个 model ID 导致三个场景定位失败 | ai-provider-drafts 点击转写标签，编辑后进入 AI 设置，供应商值未变 |
| 窄屏 | 430 × 932 截图只有导航，旧溢出检查通过，新增按钮命中检查失败 | practice-sources-and-return 的快速模拟完整可见，中心点命中按钮 |
| 验收脚本 | 缺失旧 Live2D 文件导致零用例启动 | 构建与源图哈希相符，九个场景均收到相同的小羊图片 |

## 复验记录

以下命令在仓库根执行。浏览器用本机隔离的无头 Edge 129，通过 `CHROMIUM_PATH` 选择。浏览器报告和截图留在本机 `artifacts/ux-20261220-verified/`，不将跟踪包纳入 Git。

- `npm --prefix web test -- CommandPalette Sidebar.workspace navigation controlPolish AISettingsDrawer SettingsView` 通过 11 文件、62 项。jsdom 输出 Canvas 未实现和 XHR AggregateError，未触发断言失败，浏览器另验实际渲染。
- `node --test desktop/installed-ui/test/live2d-assets.test.mjs` 通过 53 项。旧模型解析使用隔离夹具，Web 走当前图片。未运行桌面安装验收。
- `npm --prefix web run build` 通过，主包超过 1500 kB 警告仍在。
- `npm --prefix web run test:simplification` 通过 9 场景、104 项检查，覆盖首次投递、设置、快速打开、待办和邮件审阅、练习、知识、经历及诊断。无漏模拟接口、外部请求或页面异常。合成接口包含 404 与 503 失败分支。
- `.venv/Scripts/python.exe -m pytest -q tests/test_job_mail_sync.py tests/test_job_mail_review.py` 通过 76 项，另跑 `tests/test_job_mail_diagnostics.py` 通过 20 项。

未连接真实邮箱、调用付费模型或运行完整发布门禁。输入法使用合成键盘事件，未接管用户桌面。现行规格只覆盖本次变更。
