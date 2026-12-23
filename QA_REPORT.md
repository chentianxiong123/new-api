# New API「模型映射候选数组」特性验收报告

- **分支**：`feat/model-mapping-array`
- **提交**：`3348314 feat(web): support candidate arrays in model mapping`
- **验收方式**：自动化回归（Go + Vitest）+ 真实 UI 端到端（Playwright）+ 真实请求后端候选选择
- **仓库**：`/mnt/shared/new-api`（验收期间工作树保持干净，未修改源码、未提交 git）
- **验收日期**：2026-12-18

---

## 一、环境与版本

| 项目 | 值 |
| --- | --- |
| Go | 1.26.12 |
| Bun | 1.3.14 |
| 前端 | React 19 / TypeScript / Rsbuild 2 / TanStack / Zustand / Base UI / Tailwind 4 / i18next |
| 待验收二进制 | `/tmp/new-api-preview`（含 `web/dist`，提交 3348314） |
| 测试实例 | `PORT=18765`，`SQLITE_PATH=/mnt/shared/new-api-qa-run/one-api.db`，独立 QA 目录 |
| 测试用户 | `root / Preview123456!`（管理员），`qa_relay / QaRelay123!`（relay 用户） |
| 测试渠道 | id=1「Array Mapping Demo」，type=1(OpenAI)，key=`sk-demo`，base_url 指向 mock 上游 |
| Mock 上游 | `mock_upstream.py`，`http://127.0.0.1:19876`，返回 OpenAI `/v1/models` 与 `/chat/completions` |
| 日志/截图 | `/mnt/shared/new-api-qa-run/server.log`、`shots/`（6 张） |

验收期间环境自检：`SelfUseModeEnabled=false`、`DemoSiteEnabled=false`，服务正常启动，登录、渠道 CRUD、relay 全链路可用。

## 二、自动化测试结果

### 后端（Go，`relay/helper` 模型映射核心）

```
go test ./relay/helper/ -run TestModelMappedHelper -v   → 全部通过
```

覆盖并验证的核心断言（均通过）：
- 合法值：`string`、`string[]` 均接受；候选数组解析为完整候选列表。
- 空数组 / 全部为空字符串数组 → 无映射（回退 base-model）。
- 非法值拒绝（`unmarshal_model_mapping_failed`）：`null`、`number`、`object`、`bool`，以及数组内非字符串项 `["a",null]`、`{"A":[null]}`、`{"A":[1]}`、`[["b"]]`。
- 候选选择为 **FNV-1a 64 于 `token_id:user_id:using_group` 对候选数取模**（token 级粘性，非随机、非轮询、非恒取第一个）。
- 选中候选继续链式映射、环检测、base-model 回退。

`go test -race ./relay/helper/ -run TestModelMappedHelper` → 通过（无数据竞争）。

### 前端（Vitest）

```
web/src/features/channels/lib/model-mapping-validation.ts 等 6 个相关文件   → 173 / 173 通过
web/src/features/channels（全目录）                                       → 43 文件 489 / 489 通过
```

包含：校验（字符串/数组/空/非法）、可视化只读数组行、无损 round-trip、空数组无副作用、批量合并冲突跳过、字符串回归。

> 注：QA 环境 Bun 1.3.14 无 `bun check` 内建命令；前端类型检查由开发侧用本地缓存 TypeScript 5.8.2 运行 `tsc -p tsconfig.app.json --noEmit` 通过。

## 三、手动测试清单（UI 端到端，Playwright + 真实后端）

全部 10 项通过。截图见 `/mnt/shared/new-api-qa-run/shots/`。

| # | 用例 | 结果 | 关键证据 |
| --- | --- | --- | --- |
| B1 | 数组映射保存 | ✅ | 创建数组映射渠道→UI JSON 模式编辑→保存「渠道更新成功」→重开数组完整，无旧「值必须是字符串」错误 |
| B2 | 可视化数组行只读 | ✅ | 数组行=源+`DeepSeek-R1 +1`+仅删除按钮+hint「候选数组在此处为只读；请在 JSON 模式下编辑」；删除行移除 key，字符串行保留 |
| B3 | 无损 round-trip | ✅ | `["b","a","b",""]`→可视化 `b +2`→回 JSON 仍 `["b","a","b",""]`（顺序/重复/空串保留）；字符串行编辑不影响数组行 |
| B4 | 空/全空数组无副作用 | ✅ | `{"empty":[],"blanks":["","  " ]}` 两行均显示「没有有效候选；此映射不会生效」；tab 无计数；原始 `[]`/空白保留（JS 验证两空格完整）；保存成功 |
| B5 | 非法值校验拒绝 | ✅ | `{"a":null}`、`{"a":["b",null]}`、`{"a":["b",1]}`、`{"a":[1]}`、`{"a":{}}`、`{"a":[["b"]]}` 均显示「值必须是字符串或字符串数组」；`[]`/`"text"` 显示「必须是有效 JSON 对象」；`{` 显示「格式错误」；批量按钮禁用；保存被阻止 |
| B6 | 护栏/模型列表联动 | ✅ | 「已重定向 1 个模型」（按 key）；暴露目标警告列出**两个候选** up-a、up-b；模型选择器 hint「重定向到 up-a +1」，`title="up-a, up-b"`（完整候选可见） |
| B7 | 模型列表同步 | ✅ | 从上游获取→批量重定向（`extra-model`→`req-extra-model`）→同步勾选→保存后 `models="client-alias,req-extra-model"`（数组目标 up-a/up-b 与新目标 extra-model 均被移除，请求别名加入），数组映射 `{"client-alias":["up-a","up-b"]}` 未破坏 |
| B8 | 批量合并冲突 | ✅ | 派生请求名与数组 key 冲突时：显示「跳过了 1 个映射，因为请求名称已使用候选数组。请在 JSON 模式下编辑。」+「已跳过的映射：client-alias」+「添加 0 条映射」禁用；保存后数组映射未被覆盖 |
| B9 | 字符串映射回归 | ✅ | 保存/编辑/删除/重定向计数（1 个模型）/暴露目标/模型同步（B7 中字符串 `req-extra-model` 参与同步）均正常；编辑后 mapping=`{"gpt-4o":"gpt-4o-up-2"}`，删除后为空 |
| B10 | i18n | ✅ | 7 种语言（en/zh/zh-TW/fr/ja/ru/vi）locale 均含全部 7 个新增 key；UI 实测 中文/English/日本語/Français 只读 hint、JSON 说明、校验错误、暴露目标、重定向计数、tab 计数全部正确，无裸露英文 key、无截断 |

**未发现**以下风险项：数组保存被阻止；Visual/JSON 往返丢数组或扁平化为 `"a,b"`；空数组副作用；批量覆盖数组；null/非法项被静默接受；候选只处理第一项。

## 四、缺陷列表

| 编号 | 级别 | 描述 | 处置 |
| --- | --- | --- | --- |
| — | — | **无阻断缺陷** | — |
| O1 | 观察 | 法语模式下首次点击「编辑」会先打开「供应商来源」选择对话框，关闭后再次点击则正常进入编辑表单（连接与模型/路由与映射 tab）。 | 判定为渠道编辑既有前置步骤（供应商选择），非本特性引入；不影响功能，未列入缺陷。 |

> 说明：本特性为纯前端展示 + 后端候选选择逻辑，不涉及数据库 schema/迁移变更，故未对 MySQL/PostgreSQL 做三库矩阵验证；桌面 Electron 未纳入本次范围。

## 五、结论

**可以提交为 PR。**

- 自动化回归（A）：Go 核心测试 + `-race` 全部通过；Vitest 相关 173/173、`src/features/channels` 489/489 全部通过。
- UI 端到端（B）：10 项全部通过，关键路径有 6 张截图，其余由保存结果/测试输出/日志佐证；未观察到功能失败或数据丢失。
- 真实请求（C）：以 `model=client-alias`（候选 `["up-a","up-b"]`）使用同一 token 连续 3 次真实转发，mock 上游均收到 **`up-b`**（非第一个候选 `up-a`），证明候选数组被完整解析、并非只取第一项且同 token 选择稳定；不同 token / user / group 的差异由 Go 单测 `TestModelMappedHelperDifferentIdentity` 等覆盖，本次未做多身份真实采样。
- 验收期间仓库工作树保持干净，未修改源码、未提交 git；测试服务已按精确 PID（68923）与 mock 上游（111052）停止，端口已释放。

### 未覆盖 / 后续建议（不阻塞 PR）

1. MySQL / PostgreSQL 数据库兼容性未实测（本特性无 schema 变更，影响面小）。
2. 桌面 Electron 外壳未纳入验证。
3. 建议在 CI 中补充 `go test ./relay/helper/` 与 Vitest `channels` 目录作为回归门禁。

---

## 附录：代码质量与结构审查（对比基线 `65e80c7`）

### A. 与原版对比：改了什么
- 21 文件，+1276/-270：前端测试 +541/-1、后端测试 +174/0、生产源码 +505/-241、locale +56/-28。
- 核心：`model_mapping` 值从 `string` 扩展为 `string | string[]`；后端 `selectCandidate`（FNV-1a 64 粘性）+ `foldMappingValue`；前端 JSON 编辑数组、可视化只读展示、批量冲突保护、护栏/联动/同步感知全部候选。
- **UI 未新增页面/组件树**，只在既有 `model-mapping-editor` 与 `channel-mutate-drawer` 内扩展数组分支。

### B. 改动合理性
- 前后端契约一致（`string|string[]` 接受，`null/number/object/bool` 及非字符串数组项拒绝）。
- 前端保留 raw 数组（不扁平化），后端运行时折叠、不改变存储值。
- 空数组/全空数组=无映射；单候选快速路径；FNV-1a 粘性（token 级稳定、可复现，注释说明 hash 碰撞与重排影响）。
- 批量重定向绝不被覆盖数组（跳过+提示）。

### C. 整洁度与高效性
- 复用好：`parseModelMapping`/`isModelMappingValue`/`extractModelMappingCandidates`/`summarizeModelMappingCandidates` 被 6 处复用，消除 4+ 处重复 JSON.parse+类型守卫。
- 类型安全（TS 类型守卫 + Go `RawMessage` + `common.Unmarshal`，符合仓库约定）。
- 注释充分（粘性、round-trip 边界、为何检查 JSON token 类型）。
- 兼容包装 `mergeModelMappingPairs` 保留；无性能回归（O(n) 选择、快速路径、useMemo 合理）。

### D. 前端结构完整性
- 文件结构：整体 2 新增（均为测试）+19 修改，0 删除/移动/重命名（其中前端为 1 新增 + 18 修改）。
- 配置与依赖：package.json/tsconfig/rsbuild/vite/bun.lock/main.tsx 零差异，0 新增依赖。
- 构建：`bun run build` 成功（产出完整 dist）。
- Lint：本特性改动的 12 个 JS/TS 文件 oxlint **0 错误**；全仓存量 lint 问题不在本次范围。
- 死代码：新增工具函数均有生产调用；`mergeModelMappingPairs` 保留为兼容包装（仅测试使用）。
- 回归：channels 全目录 Vitest 489/489 全过。
