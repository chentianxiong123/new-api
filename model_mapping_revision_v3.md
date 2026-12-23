# new-api 模型映射增强：二审契约落实稿（v3）

> 状态：按二审实现契约修正，已完成三审整改 | 提交人：chentianxiong123 | 日期：2026-12-17
> 取代：`model_mapping_revision_v2.md`（v2 未原样通过）
> 源码：`/mnt/shared/new-api`（分支 `feat/model-mapping-array`）

---

## 0. 二审结论与本文档定位

二审结论：**"数组值 + 确定性选择"方向通过；整改稿 v2 不能原样通过；`f316372` 当前实现仍不批准。**

二审给出了**实现契约**（可施工的硬性规定），并明确：**按契约修正文档并实现后，可作为一个范围清楚的 PR 提交**。

本文档 = 按契约修正后的文档 + 已落地的实现与验证。**本次已完成实现与测试**（不同于二审的"仅文档/源码审查"）。

---

## 1. 契约逐条落实

### 1.1 确定性选择：只承诺"有条件稳定"

**契约**：用 **FNV-1a 64** 对 `token_id:user_id:using_group` 取模；同身份、同候选列表及顺序、同配置下，并发请求与进程重启都选同一候选。候选增删/排序变化会改变结果；不同 token 可能选到不同候选。只能保证同一 token 的上游模型名稳定，**不能保证所有情况下命中上游缓存**。明确为 **token 级粘性**（同一用户换 token 允许映射不同候选）。

**落实**（`relay/helper/model_mapped.go` `selectCandidate`）：

```go
func selectCandidate(info *relaycommon.RelayInfo, candidates []string) string {
	if len(candidates) == 1 {
		return candidates[0]
	}
	h := fnv.New64a() // FNV-1a 64
	_, _ = h.Write([]byte(strconv.Itoa(info.TokenId) + ":" + strconv.Itoa(info.UserId) + ":" + info.UsingGroup))
	return candidates[h.Sum64()%uint64(len(candidates))]
}
```

**稳定性边界（如实声明）**：

| 情形 | 结果是否稳定 |
|---|---|
| 同 token + 同 user + 同 group + 同候选列表及顺序 + 同配置，并发/重启 | ✅ 恒等 |
| 候选列表增删、排序变化 | ❌ 结果可能变 |
| 不同 token | ❌ 可能不同（也可能碰撞相同） |
| 哈希碰撞 | ❌ 两个不同身份可能选到同一候选 |

**结论**：这是 **token 级粘性**——保同一 token 的上游模型名稳定；不宣称所有场景命中上游缓存。

### 1.2 特征来源：用 `info.TokenId` / `info.UserId` / `info.UsingGroup`

**契约**：`genBaseRelayInfo` 已从 Gin context 填入这些字段（`relay_info.go`）；映射 helper 收到的就是这份请求快照。**再读 context 无收益，反而多一份数据来源**。

**落实**：`selectCandidate` 直接读 `info.TokenId` / `info.UserId` / `info.UsingGroup`，不再调用任何 `common.GetContextKey*` 或 `c.Get*`。

**核实**（`relay/common/relay_info.go` 约 630-652 行）：`GenRelayInfo` 构建时以 `common.GetContextKeyInt(c, constant.ContextKeyTokenId)` 等填入 `TokenId`；`UserId`、`UsingGroup` 同理。helper 拿到的 `info` 即该快照。故直接读 `info` 字段，单一数据源。

### 1.3 不叠加 `common.Sha1`，不宣称复用 affinity 选择机制

**契约**：直接对稳定身份字符串做 FNV；表述改为"**参考项目已有 API 和标准库哈希，实现新的无状态确定性候选选择**"。

**核实 affinity 的真实用途**（支撑上述表述）：

| 代码 | 用途 | 位置 |
|---|---|---|
| `channelAffinityUsageCacheStatsLock` 中 `fnv.New32a()` | **统计锁分片**（不是渠道选择） | `service/channel_affinity.go:1019` |
| `affinityFingerprint` 中 `common.Sha1` | **日志指纹**（不是渠道选择） | `service/channel_affinity.go:416-420` |

两者都**不是渠道选择算法**。因此本方案**不叠加 Sha1**，也**不宣称复用 affinity 的选择机制**。

**修正后的表述**：参考项目已有 API（`common.Unmarshal`、`common.RawMessage`、`RelayInfo` 字段）和标准库哈希（`hash/fnv`），**实现一个新的无状态确定性候选选择**。

### 1.4 PR 范围与实现方式（最小范围）

**契约**：只做数组值和确定性选择，通配符移出；用 `common.Unmarshal` 解到 `map[string]common.RawMessage`，构建 `map[string]string`：字符串值原样；数组解成字符串候选并选出一个；然后交给主线原有链式、循环检测、base-model 回退逻辑。数组选出的候选继续参与原链式（A→["B"], B→"C" 得 C）。禁用裸 `json.Unmarshal`、gjson、随机、通配符。

**落实**（`ModelMappedHelper` 解码折叠段）：

```go
rawMap := make(map[string]rootcommon.RawMessage)
if err := rootcommon.Unmarshal([]byte(modelMapping), &rawMap); err != nil {
	return fmt.Errorf("unmarshal_model_mapping_failed")
}
modelMap := make(map[string]string, len(rawMap))
for key, raw := range rawMap {
	folded, ok := foldMappingValue(info, raw)
	if !ok {
		return fmt.Errorf("unmarshal_model_mapping_failed")
	}
	if folded == "" {
		continue // 无映射，保留 base-model 回退
	}
	modelMap[key] = folded
}
// ↓ 以下为主线原有链式/循环/base-model 逻辑，逐字保留 ↓
```

`foldMappingValue` 语义：

| 配置值 | 行为 |
|---|---|
| 字符串 `"X"` | 原样保留为 `X` |
| 字符串空值 `""` | 无映射（保留主线原有行为） |
| 数组 `["a","b"]` | 去空串后按确定性选择取一个 |
| 单元素数组 `["a"]` | 恒选 `a` |
| 空数组 `[]` / 全空串 `["",""]` | 无映射（base-model 回退仍生效） |
| 非字符串数组项 / 数字 / 对象 / 布尔 / null | `unmarshal_model_mapping_failed` |

**数组项严格类型校验（三审 P2 修复）**：数组先解码为 `[]rootcommon.RawMessage`，逐项确认 JSON 类型是字符串（首字节 `"`）后再解码。原因是 `encoding/json` 把 `null` 解码到 Go `string` 不报错、而是变成 `""`，若直接解成 `[]string` 会静默吞掉 `null`。修复后 `[null]`、`["a",null]`、`["a",1]`、`[["a"]]` 全部返回 `unmarshal_model_mapping_failed`。

**null 严格化（有意的行为变化，三审要求明确）**：旧版 `map[string]string` 解码时，顶层 `{"A": null}` 会被 `encoding/json` 接受为 `""`（即无映射）；本实现将顶层 `null` 与数组项 `null` 一律按“不支持的映射值”报错。这是按二审契约“不支持的映射值返回 `unmarshal_model_mapping_failed`”执行的**有意严格化**，不是兼容旧空值行为。

**链式一致**：`A -> ["B"]`、`B -> "C"` 最终得 `C`；数组候选进入原链式，无需另造终止规则。

**合规检查**：`model_mapped.go` 中 **无** `gjson`、`math/rand`、裸 `json.Unmarshal`、通配符。

### 1.5 测试按行为契约

**契约**：保留 testify；固定输入断言预期候选并重复调用验稳定；不断言不同 token 必不同（允许碰撞）；覆盖字符串兼容、单元素数组、空数组 + base fallback、数组参与链式、循环、base-model 匹配、非法 JSON、非法候选类型；仅断言"结果属于候选集"不足以防随机回归。

**落实**（`relay/helper/model_mapped_test.go`，基于 testify `assert`/`require`）：

| 测试 | 覆盖点 |
|---|---|
| `TestModelMappedHelperStringCompatibility` | 字符串兼容 |
| `TestModelMappedHelperSelfMappingIsNoMapping` | 自映射=无映射 |
| `TestModelMappedHelperEmptyStringValueIsNoMapping` | 字符串空值=无映射 |
| `TestModelMappedHelperSingleElementArray` | 单元素恒选 |
| `TestModelMappedHelperDeterministicCandidate` | 固定身份恒选固定候选（`7:11:default` → `a`），重复 50 次 |
| `TestModelMappedHelperDifferentIdentity` | 另一固定身份固定候选（`42:100:vip` → 第 2 个），**不断言必然不同** |
| `TestModelMappedHelperEmptyArrayFallsBackToBaseModel` | 空数组 + base-model 回退 |
| `TestModelMappedHelperAllEmptyArrayIsNoMapping` | 全空串数组=无映射 |
| `TestModelMappedHelperArrayParticipatesInChain` | 数组候选参与链式（A→X→Y） |
| `TestModelMappedHelperCycleDetection` | 循环检测 |
| `TestModelMappedHelperInvalidJSON` | 非法 JSON |
| `TestModelMappedHelperInvalidMappingValues` | 非法候选类型（数字/布尔/null/对象/非字符串数组项/嵌套数组；含 `[null]`、`["a",null]`、`["a",1]`、`[["a"]]`） |

---

## 2. 验证结果（本次已执行）

| 命令 | 结果 |
|---|---|
| `go vet ./relay/helper/` | ✅ 通过（无输出） |
| `go test ./relay/helper/`（整包） | ✅ `ok ... 2.730s` |
| `go test ./relay/helper/ -run TestModelMappedHelper -v` | ✅ 12 个测试 + 10 个非法值子用例全 PASS |
| `go test -race ./relay/helper/ -run TestModelMappedHelper` | ✅ `ok ... 1.070s` |
| `go build ./relay/... ./service/... ./model/...` | ✅ CORE BUILD OK |
| `go build ./...` | 仅 `web/dist: no matching files`（前端构建产物缺失，与本次 Go 改动无关） |

---

## 3. 改动规模（相对主线 65e80c7，三审整改后）

| 文件 | 改动 |
|---|---|
| `relay/helper/model_mapped.go` | **+92 / -3** |
| `relay/helper/model_mapped_test.go` | **+174**（新增） |
| 合计 | **+266 / -3** |

> 统计更正：三审前的 `79774f3` 实际为 `model_mapped.go` **+80 / -3**、测试 **+167**、合计 **+247 / -3**（v3 初稿误写为 +81/-4，是把 diff 头部 `+++`/`---` 行计入了，已更正）。上述数字为加入 null 严格校验与回归测试后的当前值。

- 零新增第三方依赖（`common` / `hash/fnv` / `strconv` / `bytes` 均为现有或标准库）。
- 主线原有链式、循环检测、base-model 回退逻辑**逐字保留**。

---

## 4. 与 v2 的差异（修正摘要）

| 项 | v2 | **v3（本次）** |
|---|---|---|
| 选择算法 | 随机 `rand.IntN` | **FNV-1a 64 确定性** |
| 稳定性承诺 | 未界定 | **只承诺有条件稳定 + token 级粘性** |
| 特征来源 | context API | **`info.TokenId/UserId/UsingGroup`** |
| Sha1 | 曾讨论叠加 | **不叠加** |
| affinity 表述 | "复用 affinity 机制" | **"参考已有 API + 标准库哈希，实现新的无状态确定性选择"** |
| 通配符/gjson | 有 | **删除** |
| JSON 解析 | 标准 `json` / gjson | **`common.Unmarshal` + `common.RawMessage`** |
| 测试 | 模糊断言 | **固定候选 + 稳定性 + 碰撞容忍 + 8 类边界** |

---

## 5. 三审整改记录

三审反馈两项（均已处理）：

| 级别 | 问题 | 处理 |
|---|---|---|
| P2 | 数组内 `null` 未被拒绝（`["a",null]` 被静默吞掉） | 数组改为解到 `[]rootcommon.RawMessage`，逐项校验 JSON 字符串类型；新增 `[null]`、`["a",null]`、`["a",1]`、`[["a"]]` 回归用例 |
| P3 | 哈希碰撞注释表述写反（说成“选到不同候选”） | 修正为“碰撞使不同身份选到同一候选；候选增删/排序变化或不同 token 才可能选到不同候选”；与本文档表格一致 |

另：三审复核确认 `79774f3` 主体符合二审契约、可提交 PR；另一份复核要求说明两点（diff 统计口径、null 严格化），已在本文档更正/写明。

## 6. 结论

按二审契约完成文档修正与源码实现，并完成三审整改，验证通过。改动范围清楚（数组值 + 确定性选择），无通配符、无额外依赖、不触碰主线链式逻辑，可作为 **范围清楚的 PR 提交**。
