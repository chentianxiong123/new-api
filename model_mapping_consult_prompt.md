# 咨询提示词：请第三方独立评估 new-api 模型映射整改方案

> 用法：把下面【提示词】整段复制给第三方（人或 AI），附上两份文档：
> - `/mnt/shared/model_mapping_proposal.md`（第一版方案）
> - `/mnt/shared/model_mapping_revision_v2.md`（整改方案，回应第一审）

---

## 背景

我们在给开源项目 `QuantumNous/new-api`（AI 模型网关，24K stars）提一个功能：**单渠道内，一个统一模型名映射到多个候选上游模型名**（上游 issue #1709 从未实现，PR #2406 被关闭）。

- 当前代码：渠道级 `model_mapping` 是 `map[string]string`（一对一），无法表达"一个名字→多个候选"。
- 我们 fork 了主线（`chentianxiong123/new-api`），改了 `relay/helper/model_mapped.go`。

## 第一审意见（已收到）

方案方向**有条件通过**（数组 value + 确定性 hash、token_id+user_id+group 特征、通配符移出本 PR），但当前实现 `f316372` **不批准**，5 条阻塞项：
1. 仍用随机选择（破坏缓存性）
2. 通配符 + gjson + 532 行，超最小范围
3. JSON 未用项目规范 `common.*` 包装
4. "复用 affinity 机制"的论证与实际代码不符
5. 测试需确定性断言 + 异常边界

## 整改方案（请评估）

**核心**：原函数 string 链式/base-model 逻辑一字不动，只加"解析增强"——value 为数组时确定性选一个候选。

```go
// 解析增强：value 兼容数组，确定性选一个（common.Unmarshal 项目规范）
rawMap := make(map[string]json.RawMessage)
common.Unmarshal([]byte(modelMapping), &rawMap)
modelMap := make(map[string]string, len(rawMap))
for k, v := range rawMap {
    modelMap[k] = resolveModelMappingValue(c, v)
}
// ↓ 原链式 + base-model 逻辑 100% 不变 ↓

// 确定性选候选（保缓存）：同一 token/user/group → 恒等候选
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

**论证修正**（每点可核实，附源码行号）：
- `common.GetContextKeyInt` 是项目填充 RelayInfo 的标准 API（`relay_info.go:650`），内部即 gin 原生 `c.GetInt`（`common/gin.go:256`），与 affinity 的 `c.GetInt(src.Key)`（`channel_affinity.go:298`）**同源等价**。
- `hash/fnv` 是 affinity 已依赖的标准库包（维护者认可）。
- 改动从 +532 行降到约 **+50 行**；删除通配符、gjson、随机；零新增第三方依赖。

## 请第三方评估的问题

1. **确定性 hash 方案**（fnv 绑定 token/user/group → 恒等候选）是否可靠？缓存性是否确实保证？有无遗漏的缓存场景（如同一 user 多 token、并发请求）？
2. **特征源选择**：用 context API（`common.GetContextKeyInt`）还是 `info.TokenId`（RelayInfo 字段）？哪个更稳、更符合项目风格？是否有 context 时序风险？
3. **是否叠加 `common.Sha1`**：我当前用 `fnv(key)` 直接取模（不需要可读指纹）；affinity 的 fingerprint 用 Sha1 是为了 cache key 可读。是否应叠加 Sha1 以求与 affinity 完全同款？
4. **最小范围是否足够**：只做"数组 value + 确定性选择"，通配符移出本 PR（后续单独提），这个边界对吗？有无隐性依赖被忽略？
5. **异常边界**：空数组、单元素、非法 JSON、链式循环、base-model 回退——测试覆盖是否完整？有无其他必须覆盖的配置错误？
6. **总体**：这个整改方案是否**可被上游接受**（侵入性、可维护性、是否符合 new-api 现有风格）？有无你看到的更优方案或隐患？

## 期望输出

- 对每个问题的明确结论（认可 / 需修改 / 更优建议）
- 如有更优方案，给出具体做法
- 最终判断：整改方案是否可提交给上游 PR
