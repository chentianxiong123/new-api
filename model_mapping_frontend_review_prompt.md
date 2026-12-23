# 咨询提示词：请第三方评估 new-api 模型映射「前端配套」预设计

> 用途：把本文件整段发给第三方（人或 AI），评估前端配套方案的预设计是否符合"最小侵入、可被上游接受"。
> 当前阶段：**仅预设计审批，未写前端代码**。

---

## 一、背景（后端已完成并审批中）

项目 `QuantumNous/new-api`（Go + React 的 AI 模型网关），我们给**渠道级模型映射**新增了「数组值」能力：

```json
{
  "DeepSeek-R1": [
    "Pro/deepseek-ai/DeepSeek-R1",
    "deepseek-ai/DeepSeek-R1"
  ]
}
```

后端契约（已按二审实现契约落地）：

- `model_mapping` 的 value 可以是 **string** 或 **string[]**（数组项必须是字符串）。
- 请求统一名时，后端按 `info.TokenId:info.UserId:info.UsingGroup` 做 **FNV-1a 64 确定性选择**（token 级粘性），选出一个候选作为上游模型名。
- 空数组 / 全空字符串数组 = 无映射（仍走原 base-model 回退）。
- 非字符串数组项 / 其它 JSON 类型（数字、对象、布尔、null）→ 返回 `unmarshal_model_mapping_failed`。
- 前端**不参与选择**，也不展示"本次选了哪个候选"（那是运行时按请求身份决定的）。

后端改动文件：`relay/helper/model_mapped.go`（+81/-4）+ 测试。前端尚未改动。

---

## 二、前端现状（已核实的阻塞点）

当前前端**只支持 string 值**，后端支持数组后，UI 会直接卡住：

| # | 位置（源码行号） | 现状 | 数组场景的问题 |
|---|---|---|---|
| B1 | `web/src/features/channels/lib/model-mapping-validation.ts:182` `validateModelMappingJson` | `Object.values(parsed).some(v => typeof v !== 'string')` → 报错 "Model mapping values must be strings" | **无法保存**带数组的渠道 |
| B2 | `web/src/features/channels/components/model-mapping-editor.tsx:154` `parseJsonToRows` | 同样拒绝非 string，显示错误 | **无法在编辑器查看/编辑**；JSON→Visual 切换失败 |
| B3 | `model-mapping-validation.ts:90` `extractRedirectModels` | 只收 string 值 | 数组候选不会被识别为重定向目标模型 |
| B4 | `model-mapping-rules.ts:129` `mergeModelMappingPairs` | 发现非 string 直接 `return null` | 批量命名规则对话框在有数组的渠道上失效 |
| B5 | `channel-mutate-drawer.tsx:1017` guardrail | `const target = String(rawTarget ?? '').trim()` | 数组被 `String()` 拼成 `"a,b"`，预览/别名/目标模型判断错误 |
| B6 | `channel-mutate-drawer.tsx:1537` `syncModelsWithMapping`、约 297 行 `getModelMappingSyncBaseline` | `typeof to !== 'string'` → `continue` | 模型列表同步忽略数组条目 |

（前端测试：`vitest run`；相关测试文件：`model-mapping-editor.test.tsx`、`model-mapping-batch-dialog.test.tsx`、`model-mapping-rules.test.ts`。）

---

## 三、预设计（待审批）

### 目标

让渠道配置界面能**正确查看 / 校验 / 保存 / 同步**带数组值的 `model_mapping`，改动尽量小，**不顺带设计新的可视化编辑交互**。

### 方案

**S1. 一个共享类型 + 判定函数**（放在 `model-mapping-validation.ts`）
```ts
export type ModelMappingValue = string | string[]
export function isModelMappingValue(v: unknown): v is ModelMappingValue {
  return typeof v === 'string' ||
    (Array.isArray(v) && v.every((item) => typeof item === 'string'))
}
```
所有阻塞点都改用这个判定，保证前后端契约一致（string 或 string[]；数组项非 string 拒绝）。

**S2. 校验（B1）**：`validateModelMappingJson` 接受 `isModelMappingValue` 的值；错误提示改为 "Model mapping values must be strings or arrays of strings"。

**S3. 提取/守卫/同步（B3/B5/B6）**：数组按"候选列表"展开——
- `extractRedirectModels`：数组展开为多个上游目标。
- guardrail：每个 key 一条记录，内部改为 `{ source, targets: string[] }`；预览显示 `source → a, b`；`exposedTargetModels` 展开；`upstreamAliases` 把每个候选都映射到 source；`mappingCount` 仍按 key 数（映射条数）。
- `syncModelsWithMapping` / `getModelMappingSyncBaseline`：数组的所有候选都加入 `targetSet`。

**S4. 编辑器（B2）——推荐"只读数组行 + JSON 编辑"**：
- 现有单值行（`MappingRow.to: string`）行为完全不变。
- 数组条目在可视化模式下显示为**只读行**：source 名称 + 候选数量/合并预览徽标 + "请在 JSON 模式编辑"提示；允许删除整行；不允许在可视化里改单个候选。
- 数据往返：`MappingRow` 增加可选 `targets?: string[]`；`convertRowsToJson` 遇到 `targets` 输出数组，否则输出字符串；`parseJsonToRows` 接受 string 或 string[]，数组不报错。
- JSON ↔ Visual 切换不丢数组。

**S5. 批量命名规则（B4）**：`mergeModelMappingPairs` 保留已存在的数组条目；当某个 pair 命中已有 key 时按现有语义用新字符串覆盖该 key；非法值仍返回 `null`。

**S6. 测试（vitest）**：
- 校验：string ok、string[] ok、非 string 数组项/数字/对象/null 不 ok、空数组 ok。
- `extractRedirectModels` / guardrail / sync：数组展开正确。
- 编辑器：数组 JSON → Visual 只读行；往返保留数组；编辑其他行不丢数组；JSON 页可正常改数组。
- `mergeModelMappingPairs`：保留数组、pair 覆盖为 string。
- 既有测试保持绿色。

### 明确不做（本 PR 范围外）
- ❌ 可视化多候选编辑 UI（chips、多选 combobox、增删候选、排序）——留给后续 PR。
- ❌ 前端展示"实际选中了哪个候选"（运行时行为，前端不参与）。
- ❌ 新增依赖 / 重写编辑器。
- ❌ 改动后端选择逻辑。

---

## 四、请第三方评估的问题

1. **可视化模式对数组条目的处理**：推荐 (a) 只读数组行 + 编辑提示；(b) 有数组时禁止切到 Visual 并提示去 JSON 编辑；(c) 直接做完整多候选可视化编辑。你选哪个？为什么？
2. **guardrail / 预览显示**：数组候选用什么展示更清晰（`a, b` 合并 vs 首项 + “+N”）？对 `mappingCount` 按 key 计数是否合理？
3. **批量命名规则**：pair 命中已有数组 key 时，直接用单字符串覆盖是否可接受？还是应跳过/告警？
4. **空数组 / 全空串数组**：前端按后端契约接受（= 无映射），还是额外给 UI 警告？
5. **是否遗漏**：还有哪些地方会读取/假设 `model_mapping` 值是字符串（如批量对话框、模型列表同步、模型发现、Redirect 面板、上游模型选择等），预设计没覆盖到？
6. **总体**：该前端预设计是否满足“最小侵入、不添负担、易被上游接受”？是否有更优的最小方案或明显隐患？

## 五、期望输出

- 对每个问题给出明确结论（认可 / 需修改 / 更优建议）。
- 如有更优方案，给出具体做法（落到文件/函数级别）。
- 最终判断：是否可据此开始实现前端配套。
