# PR 描述草稿：feat(model-mapping): one-to-many array model mapping with deterministic selection

> 目标：向 `QuantumNous/new-api` 提交。
> 头分支：`chentianxiong123:feat/model-mapping-array`（fork，基于主线 `65e80c7`）
> 参考：issue #1709（需求从未实现）、#2171（closed as duplicate）、PR #2406（未合并，仅通配符且数组方向不符）

---

## Summary

Allow one channel's `model_mapping` value to be an **array of candidate upstream model names**, so callers can use one unified model name while the gateway picks a candidate deterministically.

```json
{
  "DeepSeek-R1": [
    "Pro/deepseek-ai/DeepSeek-R1",
    "deepseek-ai/DeepSeek-R1"
  ]
}
```

Backend implements the runtime selection; frontend adds the minimal validation / editor / guardrail / redirect-sync / batch-mapping support so array mappings can be viewed, edited, saved and kept in sync.

## Motivation

`model_mapping` is currently `map[string]string` (one-to-one). There is no way to express "one request name → multiple candidate upstream models" **inside a single channel** (issue #1709). Cross-channel aggregation already works via channel selection + affinity; this PR covers the single-channel case.

PR #2406 attempted wildcard patterns and array mapping but was not merged: it only implemented wildcards (its array handling was reverse-direction and explicitly did not match arrays), dropped the existing base-model fallback, and targeted an older code base.

## What changes

### Backend

- `relay/helper/model_mapped.go` (+92 / -3)
- `relay/helper/model_mapped_test.go` (+174)

1. Decode `model_mapping` with `common.Unmarshal` into `map[string]rootcommon.RawMessage`.
2. Fold each value into one upstream model name:
   - `string`: kept as-is (an empty string keeps the legacy "no mapping" behavior).
   - `string[]`: candidate list; one candidate is chosen deterministically; empty array / all-empty-string array means "no mapping".
   - Anything else (non-string array items, nested arrays, numbers, objects, booleans, `null`) → `unmarshal_model_mapping_failed`.
3. Run the **existing** chain resolution, cycle detection and base-model fallback logic unchanged.
   - Array-selected candidates participate in chaining (e.g. `A -> ["B"]`, `B -> "C"` resolves to `C`).

### Frontend (channels module only, no new dependencies)

- `web/src/features/channels/lib/model-mapping-validation.ts`
  - Shared `ModelMappingValue`, `isModelMappingValue`, `parseModelMapping`, `extractModelMappingCandidates` (trim + drop empty items, keep order), `summarizeModelMappingCandidates` (`first +N`).
  - `extractMappingSourceModels` / `extractRedirectModels` / `findMissingModelsInMapping` expand candidates; empty arrays or all-empty arrays mean "no mapping".
  - `validateModelMappingJson` accepts string / string arrays; message updated.
- `web/src/features/channels/lib/channel-form.ts`
  - `isOptionalModelMapping` reuses `isModelMappingValue`; Zod message updated.
- `web/src/features/channels/components/model-mapping-editor.tsx`
  - Array rows are read-only in Visual mode (source + candidate summary, delete-only) with a hint to edit in JSON mode; raw arrays (`order`, duplicates, empty strings) round-trip unchanged through `targets?: string[]`.
  - Editing other rows does not lose arrays; draft requests hitting an array row switch to JSON mode without duplicating rows; filtering searches every candidate.
  - Empty candidate arrays show `No valid candidates; this mapping has no effect` (non-blocking).
- `web/src/features/channels/components/drawers/channel-mutate-drawer.tsx`
  - Guardrail entries become `{ source, targets: string[] }`; exposed targets, upstream aliases, model options hint (`Redirects to <first +N>`), mapping count (per effective key), request-flow preview and model-list sync all handle every candidate; empty arrays produce no side effects.
- `web/src/features/channels/components/model-mapping-batch-dialog.tsx` & `web/src/features/channels/lib/model-mapping-rules.ts`
  - `mergeModelMappingPairsDetailed` overwrites string keys as before but preserves existing candidate arrays and returns colliding pairs as `conflicts`. The batch dialog receives `currentMapping`, excludes conflicts from the apply set, and lists the skipped request names with a hint to edit them in JSON mode.
- `web/src/i18n/locales/*.json` (7 locales synced): new/updated validation, editor hint and batch-conflict strings.

### Out of scope

- Wildcard patterns (not needed for #1709; separate follow-up).
- New dependencies (no gjson; no randomness).
- Changes to channel selection or affinity.
- Visual multi-candidate editing UI (chips/multi-select/reorder) — arrays remain editable in JSON mode.

## Deterministic selection

- Key: `info.TokenId:info.UserId:info.UsingGroup` (the `RelayInfo` request snapshot, already filled from Gin context — no extra context reads).
- Hash: standard library **FNV-1a 64** (`hash/fnv`), modulo candidate count.
- **Token-level stickiness**: same token / user / using-group with the same candidate list and order selects the same candidate across concurrent requests and process restarts. It does not guarantee upstream cache hits in every case: adding/removing/reordering candidates or using a different token may select a different candidate; a hash collision makes different identities select the same candidate.
- No `common.Sha1`; no claim of reusing the channel-affinity selection mechanism (affinity's `Sha1` and `fnv.New32a` are used for log fingerprints and stats lock sharding, not candidate selection).

## Behavior notes (intentional strictification)

- **`null` is now rejected as an invalid mapping value** (both top-level `{"A": null}` and inside arrays such as `{"A": ["a", null]}`). In the old `map[string]string` path, top-level `null` decoded silently to `""` (treated as no mapping). This PR treats `null` as unsupported per the strict value contract. String empty value `""` still means no mapping as before.
- Array items are type-checked from their raw JSON token before decoding, so `encoding/json`'s null-to-empty-string behavior cannot silently swallow invalid items.
- Frontend mirrors the same strictness: non-string array items / number / boolean / object / null are rejected by form validation and the editor.

## Verification

| Check | Result |
|---|---|
| `gofmt -l relay/helper/model_mapped.go relay/helper/model_mapped_test.go` | clean |
| `go vet ./relay/helper/` | pass |
| `go test ./relay/helper/` | pass |
| `go test -race ./relay/helper/ -run TestModelMappedHelper` | pass |
| `go build ./relay/... ./service/... ./model/...` | pass |
| Frontend affected tests (6 files) | 173 passed |
| Frontend channels module (`vitest run src/features/channels`) | 43 files / 489 tests passed |
| Frontend typecheck (`tsc -p tsconfig.app.json --noEmit`) | pass |
| Frontend lint & format on changed files (`oxlint` / `oxfmt --check`) | pass |
| Frontend build (`bun run build`) | pass |

## Related

- Fixes #1709 (feature request: map multiple models to one unified name)
- Supersedes/extends the array-mapping intent of PR #2406
