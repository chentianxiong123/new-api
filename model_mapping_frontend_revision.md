# 前端配套：预设计修订版（按一审 + 二审「条件通过」结论落地）

> 对应后端：`relay/helper/model_mapped.go` / `relay/helper/model_mapped_test.go`（已实现并验证）
> 对应前端分支：`/mnt/shared/new-api`，`feat/model-mapping-array`
> 状态：**已实现并完成前端验收**

---

## 一、二审「条件通过」的四个缺口与最终决定

| # | 二审意见 | 最终决定 |
|---|---|---|
| 1 | `channel-form.ts` 的 `isOptionalModelMapping` 仍只接受 string | 复用共享 `isModelMappingValue`，schema 错误文案改为同时说明 `string or string-array values` |
| 2 | guardrail 改数组后，`modelOptions` 的 `targetBySource` 与 `Redirects to {{model}}` 提示未适配 | `ModelMappingGuardrailEntry = { source, targets: string[] }`；`extractRedirectModels` / `exposedTargetModels` / `upstreamAliases` / 模型同步全部展开全部候选；`targetBySource` 用候选摘要；预览按 key 一行；`mappingCount` 按有效 key 计数；空数组/全空串 = 无映射 |
| 3 | 批量合并会静默覆盖数组 key | 采用 **conflict 方案**：字符串 key 保持覆盖；数组 key 原样保留并把 pair 作为 conflict 返回；批量对话框列出「未覆盖的请求名」并只提交未冲突的 pairs |
| 4 | 编辑器对数组条目的处理 | 数组行在 Visual 模式**只读**（source + 候选摘要，仅允许删除整行），提示去 JSON 模式编辑；`targets?: string[]` 保留原始顺序、重复项、空字符串；Visual ↔ JSON 不丢数据 |

另外：批量对话框的冲突提示在 UI 层直接呈现，因此 drawer 的 `applyMappingPairs` 只消费合并结果，不再保留不可达的 toast 分支。

---

## 二、落地的文件与职责

### 1）共享解析与校验：`web/src/features/channels/lib/model-mapping-validation.ts`
- 新增类型与函数：
  - `ModelMappingValue = string | string[]`
  - `isModelMappingValue(value)`：string 或「所有项均为 string」的数组
  - `parseModelMapping(value)`：解析整个 JSON；非对象或任一值非法返回 `null`；空输入返回 `{}`
  - `extractModelMappingCandidates(value)`：trim、过滤空字符串、保留顺序与重复项（**不用于编辑器序列化往返**）
  - `summarizeModelMappingCandidates(candidates)`：单候选原样；多候选 `首个 +N`
- 改造：
  - `extractMappingSourceModels`：仅统计**至少有一个有效候选**的 key（trim 后去重）
  - `extractRedirectModels`：展开所有数组候选并去重，过滤空候选
  - `findMissingModelsInMapping`：走 `parseModelMapping`，空数组/全空串 key 不计 missing source
  - `validateModelMappingJson`：`isModelMappingValue` 判定；错误文案 `Model mapping values must be strings or arrays of strings`

### 2）表单校验：`web/src/features/channels/lib/channel-form.ts`
- `isOptionalModelMapping`：`Object.values(parsed).every(isModelMappingValue)`
- Zod refine 错误文案：`Model mapping must be a JSON object with string or string-array values`

### 3）批量合并：`web/src/features/channels/lib/model-mapping-rules.ts`
- 新增 `mergeModelMappingPairsDetailed(current, pairs)` → `{ value: string | null, conflicts: ModelMappingPair[] }`
  - 已有字符串 key：原位覆盖为新字符串
  - 已有数组 key（含空数组）：保留原数组，pair 记入 `conflicts`
  - 新 key：追加
  - 当前文档非法（非对象、非法 JSON、非法 value）：`value: null`
- `mergeModelMappingPairs` 保留原签名，委托给 detailed `.value`

### 4）编辑器：`web/src/features/channels/components/model-mapping-editor.tsx`
- `MappingRow` 增加 `targets?: string[]`
- `parseJsonToRows`：接受 string 或 string[]；数组深拷贝进 `targets`；错误文案同上
- `convertRowsToJson`：`targets` 原样输出 `[...row.targets]`（顺序、重复项、空字符串不加工），string 行仍 `row.to.trim()`
- `applyDraftRequest`：命中的行是数组行时，保持配置完整（不重复、不丢数据）并自动切到 JSON 模式
- 行筛选：同时匹配 key 与所有候选
- 数组行 Visual 渲染：只读 source + 候选摘要（空候选显示 `No valid candidates; this mapping has no effect`）+ 删除按钮 + `Candidate arrays are read-only here; edit them in JSON mode.`
- JSON 说明文案更新为「值是上游模型名或候选模型名数组」

### 5）抽屉（消费者与同步）：`web/src/features/channels/components/drawers/channel-mutate-drawer.tsx`
- `ModelMappingGuardrailEntry = { source: string; targets: string[] }`
- `modelMappingGuardrail`：走 `parseModelMapping` + `extractModelMappingCandidates`；跳过无有效候选的 key；`missingSourceModels` / `exposedTargetModels` 语义一致
- `upstreamAliases`：每个候选都绑定到 source（先出现者优先，与旧 `??=` 一致）
- `modelOptions`：`targetBySource` 使用 `summarizeModelMappingCandidates(targets)`；`Redirects to {{model}}` 显示 `首个 +N`
- 预览（Request flow）：按有效 key 一行，右侧显示摘要，`title` 提供完整候选列表
- `getModelMappingSyncBaseline` / `syncModelsWithMapping`：数组所有候选都参与同步（移除暴露的上游模型、回收同步产生的旧目标等）；空数组不产生任何副作用
- 批量对话框传入 `currentMapping={formValues.model_mapping || ''}` 以检测数组冲突

### 6）批量对话框：`web/src/features/channels/components/model-mapping-batch-dialog.tsx`
- 新增可选 prop `currentMapping?: string`
- 用 `mergeModelMappingPairsDetailed(currentMapping ?? '', derivation.pairs).conflicts` 计算冲突
- 冲突 key 从 `applicablePairs` 中剔除；按钮数量与提交的 pairs 均为未冲突部分（全冲突时按钮禁用）
- UI 展示：`{{count}} mapping(s) skipped because the request name already uses a candidate array. Edit them in JSON mode.` + `Skipped mappings` 列表列出请求名

### 7）i18n（7 种语言同步：en / zh / zh-TW / fr / ja / ru / vi）
- 删除旧文案：
  - `Model mapping values must be strings`
  - `Model mapping must be a JSON object with string values`
  - `JSON keys are request model names; values are upstream model names.`
- 新增/替换文案：
  - `Model mapping values must be strings or arrays of strings`
  - `Model mapping must be a JSON object with string or string-array values`
  - `JSON keys are request model names; values are an upstream model name or an array of candidate model names.`
  - `No valid candidates; this mapping has no effect`
  - `Candidate arrays are read-only here; edit them in JSON mode.`
  - `{{count}} mapping(s) skipped because the request name already uses a candidate array. Edit them in JSON mode.`
  - `Skipped mappings`
- 7 个 locale 的 key 集合已通过 `node scripts/sync-i18n.mjs` 统一（各 7838 条）

---

## 三、测试与验收

### 新增/更新测试
- 新文件 `lib/__tests__/model-mapping-validation.test.ts`：类型守卫、解析、候选提取/摘要、source/redirect 提取、missing/exposed、JSON 校验（含 `null` / 嵌套数组 / 非字符串项）
- `lib/__tests__/model-mapping-rules.test.ts`：`mergeModelMappingPairsDetailed` 保留数组并返回 conflicts、空数组也拦截覆盖、字符串文档无 conflict、非法值返回 null
- `lib/__tests__/new-api-channel.test.ts`：`channelFormSchema` 接受 string / string[] / 空数组；拒绝数字、null、对象、`[null]`、混合数组、嵌套数组、`[]`、非 JSON
- `components/__tests__/model-mapping-editor.test.tsx`：数组只读行 + 摘要、JSON 往返不丢数据、编辑其他行保留数组、删除数组行、筛选匹配候选、draft request 命中数组行切 JSON 且不重复、空数组提示与保留、非法数组项报错
- `components/__tests__/model-mapping-batch-dialog.test.tsx`：数组中冲突被跳过并展示列表、仅提交未冲突 pairs、按钮计数正确；未选中数组源时不告警
- `components/__tests__/channel-configuration.test.tsx`（集成）：mapping 计数按 key、exposed targets 展开全部候选、picker hint 摘要 `Redirects to up-1 +1`、批量重定向后模型列表同步移除全部数组目标、数组中冲突在批量对话框被拦截且原配置保留

### 验收结果
| 检查 | 命令 | 结果 |
|---|---|---|
| 相关 6 个测试文件 | `bunx vitest run <6 files>` | 6 files / 173 tests passed |
| 整个 channels 模块 | `bunx vitest run src/features/channels` | 43 files / 489 tests passed |
| 类型检查 | `tsc -p tsconfig.app.json --noEmit --incremental false`（TS 5.8.2；本机 Bun 1.3.14 无 `bun check` 内置命令） | pass |
| 变更文件 lint | `oxlint -c .oxlintrc.json <12 changed files>` | 0 error |
| 变更文件格式 | `oxfmt -c .oxfmtrc.json --check <12 changed files>` | pass |
| 前端构建 | `bun run build` | pass |
| i18n 同步 | `node scripts/sync-i18n.mjs` | 7 locale key 一致 |

> 说明：全仓 `format:check` / `copyright:check` 会报告大量与本次无关的存量文件（未纳入本次改动）；本次仅对 12 个变更的 JS/TS 文件执行了 oxfmt 检查与修复。

---

## 四、范围外（后续可单独提）
- 可视化多候选编辑 UI（增删/排序/多选 combobox）
- 通配符映射与 gjson 相关能力（后端另提）
- 后端选择逻辑、渠道 affinity 机制不变
- 前端不展示运行时实际选中的候选（运行时行为，前端不参与）
