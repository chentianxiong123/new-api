# new-api 模型映射增强：整改方案（第二审稿，回应第一审意见）

> 状态：待第二审 | 提交人：chentianxiong123 | 日期：2026-12-17
> 配套文件：`model_mapping_proposal.md`（第一版方案，第一审已意见反馈）
> 源码：`/mnt/shared/new-api`（分支 `feat/model-mapping-array`）

---

## 0. 第一审结论回顾

第一审**有条件通过**，认可三点：
1. 数组 value + 确定性 hash（方向正确）
2. `token_id + user_id + group` 稳定特征（方向正确）
3. 通配符移出本 PR（正确）

**不批准**当前实现 `f316372`，列出 5 条阻塞项。本稿逐条回应整改。

---

## 1. 五条阻塞项的整改

### ① 仍在使用随机选择 → 改为确定性 hash

**第一审意见**：`tryArrayMapping` 用 `rand.IntN`，随机破坏缓存性。

**整改**：改用标准库 `hash/fnv` 确定性选择（同 token/user/group → 恒等候选）。

```go
import "hash/fnv"

// pickCandidate 确定性选候选：同一稳定特征 → 永远同一候选
func pickCandidate(c *gin.Context, candidates []string) string {
	key := fmt.Sprintf("%d:%d:%s",
		common.GetContextKeyInt(c, constant.ContextKeyTokenId),
		common.GetContextKeyInt(c, constant.ContextKeyUserId),
		common.GetContextKeyString(c, constant.ContextKeyUsingGroup))
	h := fnv.New64a()
	h.Write([]byte(key))
	return candidates[h.Sum64()%uint64(len(candidates))]
}
```

### ② 通配符 + gjson + 532 行超范围 → 砍到最小

**第一审意见**：改动达 532 行，不符合最小范围；通配符、gjson 均为非核心引入。

**整改**：
- **删除** `matchWildcard` / `applyWildcardReplacement` / `findMappedModel`（通配符）——非 #1709 核心，约 -200 行。
- **删除** `gjson` 依赖，改用项目规范 `common.Unmarshal`。
- 目标改动 **约 +50 行**（仅"value 兼容数组"的解析增强 + pickCandidate）。
- 原函数 string 链式 / base-model 逻辑**一字不动**。

### ③ JSON 未用 common.* 包装 → 改用 common.Unmarshal

**第一审意见**：JSON 必须按项目规范使用 `common.*` 包装。

**整改**：解析一律走 `common.Unmarshal`（`common/json.go:47`，原代码 `rootcommon.Unmarshal` 即此函数）。不出现裸 `json.Unmarshal`。

```go
rawMap := make(map[string]json.RawMessage)
if err := common.Unmarshal([]byte(modelMapping), &rawMap); err != nil {
	return fmt.Errorf("unmarshal_model_mapping_failed")
}
```

### ④ "复用 affinity 论证"与实际不符 → 修正论证，实现用项目标准 API

**第一审意见**：报告 3.2 声称复用 `common.GetContextKeyInt/String`，但 affinity 实际用 gin 原生 `c.GetInt/c.GetString`，论证与代码不符。

**整改（已核实源码，论证修正为真实）**：

| 声明 | 核实证据 |
|---|---|
| 项目填充 RelayInfo 稳定特征的标准 API 是 `common.GetContextKeyInt/GetContextKeyString` | `relay/common/relay_info.go:650`（GenRelayInfo：`TokenId: common.GetContextKeyInt(c, constant.ContextKeyTokenId)`，同函数用同 API 填 `UserId`/`UsingGroup`） |
| `common.GetContextKeyInt` 内部即 gin 原生 `c.GetInt`，与 affinity 的 `c.GetInt(src.Key)` **同源等价** | `common/gin.go:256`：`func GetContextKeyInt(c, key) int { return c.GetInt(string(key)) }`；affinity 用 `c.GetInt(src.Key)`（`service/channel_affinity.go:298`） |
| 确定性 hash 用标准库 `hash/fnv` | `service/channel_affinity.go` 已 import `hash/fnv`（同款包，维护者认可） |

**修正后的论证**：实现用 `common.GetContextKeyInt/GetContextKeyString`（项目标准 API，`relay_info.go:650` 同款），其内部即 gin 原生 `c.GetInt/c.GetString`，与 affinity 的提取**同源等价**；确定性 hash 用标准库 `hash/fnv`（affinity 已依赖）。**声明与实际代码一一对应，无夸大。**

### ⑤ 随机测试改确定性断言 + 异常边界 → 重写测试

**第一审意见**：测试"结果在候选集内"是模糊断言；需确定性断言 + 异常配置边界。

**整改测试用例**：

| 用例 | 断言 |
|---|---|
| 同 key 恒等候选 | 同一 `token_id+user_id+group` 连续调用 N 次，**结果恒等**（非"在集内"） |
| 不同 key 可不同候选 | 不同 token_id → 允许不同候选（但确定性） |
| string 兼容 | `{"a":"b"}` → 行为与原版完全一致 |
| 空数组 | `{"DeepSeek-R1":[]}` → 不匹配，不映射，无 panic |
| 单元素数组 | `{"DeepSeek-R1":["a"]}` → 恒选 a |
| 非法 JSON | 不合法字符串 → 返回 `unmarshal_model_mapping_failed` |
| 链式循环 | `{"A":"B","B":"A"}` → `model_mapping_contains_cycle` |
| base-model 回退 | 无精确匹配时回退 `BaseModelName` |

---

## 2. 整改后代码形态（改动面）

```
relay/helper/model_mapped.go
  ├─ 保留：ModelMappedHelper 原逻辑（string 链式 + base-model + 循环检测） 一字不动
  ├─ 新增：解析增强（value 兼容数组 → resolveModelMappingValue）
  └─ 新增：pickCandidate（确定性 hash，约 10 行）

relay/helper/model_mapped_test.go（新增/重写）
```

**改动量**：约 **+50 行**（对比第一版 +532 行，减少约 90%）。

**依赖**：无新增第三方依赖（`common`/`constant`/`hash/fnv` 全部是项目现有）。

---

## 3. 验证

- `go test ./relay/helper/`（确定性断言 + 异常边界全覆盖）
- `go vet ./relay/helper/`
- `go build ./...`（整改后完整构建验收）

---

## 4. 待第二审确认点

- [ ] 确定性 hash 用 `fnv(Sha1?)`——**直接 `fnv(token:user:group)`**（未叠加 Sha1，因不需要可读指纹，论证已注明；如需与 affinity 完全同款可叠加 `common.Sha1`，代价是多一次哈希）
- [ ] 特征源用 **context API**（`common.GetContextKeyInt`）而非 `info.TokenId`——两者同源，context 是项目标准（`relay_info.go:650` 同款），故选 context；若担心时序，可切 `info.TokenId`
- [ ] 其他意见：__________

---

## 附录 A：第一版 vs 整改版

| 维度 | 第一版 `f316372` | **整改版** |
|---|---|---|
| 随机选择 | ❌ `rand.IntN` | ✅ `hash/fnv` 确定性 |
| 通配符 | ❌ 引入（+200 行） | ✅ 删除 |
| gjson | ❌ 新依赖 | ✅ 删除（用 `common.Unmarshal`） |
| 改动量 | +532 行 | **约 +50 行** |
| 原逻辑 | 重写整个函数 | **一字不动**（仅加解析增强） |
| 测试 | 模糊断言 | 确定性断言 + 异常边界 |
| 论证 | 与实际不符 | 每点可核实（附源码行号） |

## 附录 B：为什么不叠加 `common.Sha1`

affinity 的 `affinityFingerprint` 用 `Sha1` 是为了生成**可读的 cache key 字符串**。本方案选候选只需一个确定性 uint64 索引，`fnv(key)` 直接可得，无需 Sha1 中转。若第二审坚持与 affinity 完全同款（Sha1→fnv），改动仅一行（`fp := common.Sha1(...)` 后再 fnv），可接受。
