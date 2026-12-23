# new-api 模型映射增强：单渠道内多候选模型聚合方案（审批稿）

> 状态：方案方向有条件通过；当前 `f316372` 实现不批准 | 提交人：chentianxiong123 | 日期：2026-12-17
> 审批人：Kimi（AI 辅助审查） | 审批日期：2026-12-17
> 目标仓库：`QuantumNous/new-api`（上游） → `chentianxiong123/new-api`（fork）

---

## 1. 背景

### 1.1 项目概况

**new-api**（`github.com/QuantumNous/new-api`）是一个统一的 AI 模型网关（约 24K stars），核心职责是把多种上游 LLM（OpenAI / Claude / Gemini / 各家私有协议）聚合、分发给下游调用方，支持渠道管理、模型重定向、计费、鉴权等。后端 Go + 前端 React。

### 1.2 问题现状

new-api 的**渠道级** `model_mapping` 配置当前是**严格一对一**：

```go
// relay/helper/model_mapped.go（主线 69 行原版）
modelMap := make(map[string]string)   // 一个模型名 → 一个上游模型名
```

**限制**：一个统一名（如 `DeepSeek-R1`）只能映射到**一个**上游模型名，无法表达"一个名字对应多个候选上游模型"。

### 1.3 相关上游记录

| 条目 | 内容 | 状态 |
|---|---|---|
| Issue #1709 | 「模型管理支持将多个模型统一映射为一个名称」，示例 `{"DeepSeek-R1": ["a","b"]}` | open → 被 stale 自动关闭（需求从未实现） |
| Issue #2171 | 「一个 key 映射到多个 value」 | 被标记 duplicate → 关闭 |
| PR #2406 | `feat(model-mapping): support wildcard pattern and array mapping`（longkeyy） | **未合并**，2026-03 被维护者 Calcium-Ion 关闭 |

**PR #2406 的教训**（对本方案的关键参照）：
- 只实现了**通配符**部分；**数组映射方向做反了**——它的 `tryArrayMapping` 是"数组项匹配→key"（反向归一），测试明确写着 `"array value should not be matched"`，即**核心的"一个名字→多个候选"根本没实现**。
- 丢失了当前主线已有的 **base-model 匹配**（`BaseModelName`）。
- 基于老版本代码（`dto` 包路径已迁移为 `relaykit/dto`），直接移植会编译失败。
- 通配符引入"多模式同时匹配结果不确定"的问题，被 coderabbit 点名（评审风险点）。
- 分支长期不更新（4850 commits 污染）、force-push 混乱，最终被关闭。

**结论**：#1709 的核心需求（数组映射）**至今无人实现**；2406 只做了它的一部分且方向有误。

### 1.4 需求场景：跨渠道 vs 单渠道

| 场景 | 描述 | new-api 现状 |
|---|---|---|
| **A. 跨渠道聚合** | 多个渠道各自把统一名映射到自己的上游名 | ✅ **已支持**（channel select + affinity，纯配置即可） |
| **B. 单渠道内聚合（本次目标）** | **一个渠道**的 `model_mapping` 里 `{"DeepSeek-R1": ["a","b"]}`，请求统一名时在该渠道内选一个候选 | ❌ **不支持**（`map[string]string` 限制） |

本方案只解决 **场景 B**。

---

## 2. 需求（用户要求）

1. **单渠道内**：一个统一模型名对应多个候选上游模型名，调用时统一使用一个名字。
2. **侵入性最低**：不改动渠道选择、计费、鉴权等核心链路。
3. **完全接上现有代码**：不引入新机制、新依赖、新概念；复用 new-api 已被维护者认可的既有模式。
4. **改动量最小**：只在模型映射解析处做最小扩展。
5. **保证缓存性**：候选选择必须**确定性**（同一请求特征稳定选同一候选），**不能用随机**——否则上游 prompt cache / KV cache 命中率崩塌。
6. **不为上游添负担**：PR 要容易 review、容易接受，不做过度设计。

---

## 3. 方案设计

### 3.1 问题本质

- **数据结构限制**：`map[string]string` 无法表达"一个名字→多个候选"。必须允许 value 为数组：`map[string][]string`。
- **选择必须确定性**：随机/轮询都会破坏缓存性（每次请求映射到不同上游模型名，上游缓存按模型名分桶，全部失效）。必须用**请求稳定特征**做确定性绑定。

### 3.2 接上现有代码（关键）

new-api 已有完整的**确定性选择 + 缓存**机制 —— **channel affinity**（`service/channel_affinity.go`），其哲学是：

```
请求稳定特征（token_id / user_id / group 等）
   → 指纹（common.Sha1，affinityFingerprint）
   → 确定性绑定 + TTL 缓存（cachex.HybridCache）
```

本方案完全复用这套**已认可的**特征提取与指纹配方，不新造：

| 复用点 | 现有代码 | 本方案 |
|---|---|---|
| 特征提取 | `common.GetContextKeyInt/GetContextKeyString`（affinity 同款 API） | 取 `token_id + user_id + group` |
| 指纹 | `common.Sha1`（affinityFingerprint 就是它） | 同款指纹 |
| hash | 标准库 `hash/fnv`（affinity 已 import） | 同款 |
| 缓存哲学 | 确定性绑定，非随机 | 同款 |

### 3.3 方案：数组 value + 确定性 hash 选候选

配置格式（与 #1709 期望一致）：

```json
{
  "DeepSeek-R1": [
    "Pro/deepseek-ai/DeepSeek-R1",
    "deepseek-ai/DeepSeek-R1"
  ]
}
```

处理逻辑：

```
请求 DeepSeek-R1（统一名）
  → 解析 model_mapping：value 是数组 → 收集候选 [a, b]
  → 稳定特征 key = token_id:user_id:group
  → 指纹 fp = Sha1(key)
  → 索引 = fnv(fp) % len(candidates)   ← 确定性
  → 选 candidates[索引] 作为上游模型名
```

**缓存性保证**：同一 `token_id + user_id + group` 请求同一统一名 → 永远选同一候选 → 上游看到的模型名恒定 → 缓存稳定命中。

### 3.4 改动清单（预估）

| 文件 | 改动 | 说明 |
|---|---|---|
| `relay/helper/model_mapped.go` | **约 +60 行** | 支持数组 value + 确定性选候选；string 链式/base-model 逻辑**一字不动** |
| `relay/helper/model_mapped_test.go` | 新增 | 数组匹配、确定性（同 key 同候选）、string 兼容、链式、循环检测 |

**明确不做**（避免过度设计 / 规避 2406 风险）：
- ❌ 通配符（`matchWildcard`/`applyWildcardReplacement`/保序匹配）：非 #1709 核心，-200+ 行，且是 2406 的评审风险点 → **移出本 PR**（如需要可后续单独提交）。
- ❌ 随机/轮询：破坏缓存性。
- ❌ 改渠道选择器 / affinity 参数化：侵入大。
- ❌ 引入 gjson：改用标准库 `json`（原代码用现有 `Unmarshal`）。

**向后兼容**：string 值的映射行为**完全不变**（现有用户无感），仅新增"value 为数组"这一种写法。

### 3.5 验证

- 单元测试：数组匹配、确定性选择（同一 key 恒等）、string 兼容、链式 A→B→C、循环检测、base-model 回退。
- `go vet ./relay/helper/` 通过。
- `go build ./...` 通过。

### 3.6 风险与取舍

| 取舍 | 决定 | 理由 |
|---|---|---|
| 缓存性 vs 负载分散 | **确定性粘性**（同 token 固定候选） | 用户明确要缓存性；同一 token 负载集中是缓存性的必然代价 |
| 单渠道内聚合 | 数组 + 确定性 hash | 数据结构必须扩展，选择必须确定 |
| 通配符 | 移出本 PR | 非核心，减少改动与评审风险 |

---

## 4. 审批决策

**结论：方案方向有条件通过；当前 `f316372` 实现不批准，完成以下整改后复审。**

- [x] 方案（数组 value + 确定性 hash 选候选）认可
- [x] 稳定特征维度 `token_id + user_id + group` 认可
- [x] 通配符移出本 PR（后续单独提）认可
- [x] 其他意见：以下整改全部完成后，方可作为本方案的合格实现进入合并审批

### 必须整改

1. **当前补丁与审批范围不符，不能沿用为最终实现。** `f316372` 在 `relay/helper/model_mapped.go` 中仍用 `rand.IntN` 随机选候选，并加入通配符、`gjson` 和保序匹配；提交共新增 532 行、删除 36 行，直接违反确定性选择、通配符移出和最小改动三项要求。必须移除随机选择及本 PR 范围外功能，并保留主线原有 string 链式映射、循环检测和 base-model 回退行为。
2. **修正 JSON 实现要求。** 第 3.4 节不能改为直接调用标准库 `encoding/json`。根模块必须按 `AGENTS.md` 使用 `common.Unmarshal` / `common.UnmarshalJsonStr` 等包装；可使用 `common.RawMessage` 类型区分数组和字符串，不能引入 `gjson`。
3. **修正“复用 affinity”的论证及缓存承诺。** 当前 `channel_affinity.go` 的 FNV 只用于统计锁分片，`affinityFingerprint` 的 SHA1 只用于日志指纹，均不是渠道选择算法。本方案应如实描述为“参考现有上下文读取和哈希工具，新增无状态确定性候选选择”，不得宣称直接复用 affinity 的选择或缓存机制。“永远选同一候选”仅在同 `token_id + user_id + group` 且候选数量、内容和顺序不变时成立，不能简化成所有情况下的“同 token 永远固定”。
4. **补齐行为契约和有效测试。** 明确数组映射是否为链式映射终点，以及混合 string/array、空数组、空候选、非字符串候选的处理方式；补充这些边界及确定性、string 兼容、链式、循环和 base-model 测试。测试按项目规范使用 `testify`，删除当前 100 次随机选择的测试方式，不能用随机样本代替确定性断言。
5. **整改后重新验证。** 至少执行并通过 `go test ./relay/helper`、`go vet ./relay/helper/` 和 `go build ./...`，同时核对最终 diff 只包含本方案需要的改动。

### 本次审查验证

- 已执行 `go test ./relay/helper`：通过。
- 已执行 `go vet ./relay/helper/`：通过。
- 上述结果只说明当前代码可编译且现有测试通过，不覆盖本次审批发现的设计偏差；本次未以当前实现为对象执行完整 `go build ./...` 验收。

---

## 附录：为什么不做其他方案

| 候选方案 | 否决原因 |
|---|---|
| 随机选候选 | 破坏缓存性（用户明确否决） |
| 轮询选候选 | 同上 |
| 自建 FNV 机制 + 新缓存 | 违背"接上现有代码"、新增概念 |
| 改渠道选择器/affinity 参数化 | 侵入核心链路，改动大 |
| 仅用通配符（复刻 2406） | 2406 已证明方向不全，且是评审风险点 |
