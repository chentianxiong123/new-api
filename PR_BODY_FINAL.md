Agent: pi 1.10.0 · cpa/minimax-m3.1-flash · ryzen5-5500u · 2026-12-18

Closes #8669

## Request summary

The user asked for one channel's `model_mapping` value to accept candidate arrays for a unified model name. Constraints: deterministic selection only, no wildcard/gjson/random selection or `common.Sha1`, existing chain/cycle/base-model fallback preserved, strict rejection of `null` and non-string values, minimal scope, and no new dependencies. The implementation was AI-generated under user direction.

## Summary

The relay folds a candidate array into one selected upstream model, and the channels UI keeps arrays editable in JSON mode and read-only in Visual mode.

```diff
 relay/helper/model_mapped.go
   ModelMappedHelper
-    model_mapping -> map[string]string
+    model_mapping -> validate string or string[] raw values
+    candidate[] -> FNV-1a 64(TokenId:UserId:UsingGroup) mod len
     existing chain -> cycle detection -> base-model fallback

 web/src/features/channels
+  model-mapping-validation.ts -> shared string|string[] guard and candidate helpers
   model-mapping-editor.tsx     -> read-only visual rows; lossless raw array round-trip
   channel-mutate-drawer.tsx    -> candidate-aware counts, guardrails, model sync
   model-mapping-batch-dialog.tsx -> preserve existing arrays; list skipped conflicts
```

## Evidence

- **Before:** `main` at `0143253` decodes `model_mapping` into `map[string]string` in `relay/helper/model_mapped.go`, so an array value returns `unmarshal_model_mapping_failed`. `web/src/features/channels/lib/channel-form.ts` validates every value with `typeof item === 'string'`, so the editor rejects arrays. The legacy map decode turns `{"A": null}` into an empty string.
- **After:**
  - `go test ./relay/helper/ -run TestModelMappedHelper`: pass. 12 top-level tests cover string compatibility, empty and single-element arrays, deterministic identity selection, chaining, cycle detection, malformed JSON, and 10 invalid value cases.
  - `go test -race ./relay/helper/ -run TestModelMappedHelper`: pass.
  - `go test ./model/`: pass. Tests cover task alias decoding and array-edge chains, candidate target parsing, reachable upstream resolution for chains, arrays, cycles and base-model fallback, pricing conversion with arrays, and upstream model sync normalization.
  - `go test ./controller/ -run 'TestNormalizeChannelModelMapping|TestCollectPendingUpstreamModelChangesFromModels|TestModelPricingConversionDatabaseMatrix'`: pass.
  - `go vet ./model/ ./controller/ ./relay/helper/`: pass.
  - Frontend feature tests: 3 files, 44/44 tests passed. Channels suite: 43 files, 498/498 tests passed.
  - `tsc -p tsconfig.app.json --noEmit`, changed-file `oxlint` and `oxfmt --check`, and `bun run build`: pass.
  - Real relay request with `{"DeepSeek-R1": ["up-a", "up-b"]}`: the same token selected `up-b` on every request, and the upstream request body carried `model: "up-b"`. `TestModelMappedHelperDifferentIdentity` covers the difference across token, user, and group.
  - UI end-to-end QA: 10/10 checks passed. The channel editor saves an array mapping, Visual mode shows the candidate row as read-only, JSON mode round-trips the array unchanged, an empty array has no effect, the batch dialog lists skipped conflicts, and the string mapping still works.

| Visual mode, array row is read-only | JSON mode, array kept unchanged |
| --- | --- |
| ![Visual mode array row](https://raw.githubusercontent.com/chentianxiong123/new-api/qa/model-mapping-screenshots/docs/qa-shots/model-mapping-array/02-visual-readonly-array-row.png) | ![JSON mode array](https://raw.githubusercontent.com/chentianxiong123/new-api/qa/model-mapping-screenshots/docs/qa-shots/model-mapping-array/03-json-array-intact.png) |

| Empty array has no effect | Batch dialog skips conflicting pairs |
| --- | --- |
| ![Empty array](https://raw.githubusercontent.com/chentianxiong123/new-api/qa/model-mapping-screenshots/docs/qa-shots/model-mapping-array/04-empty-array-no-effect.png) | ![Batch conflict skipped](https://raw.githubusercontent.com/chentianxiong123/new-api/qa/model-mapping-screenshots/docs/qa-shots/model-mapping-array/06-batch-conflict-skipped.png) |

## Merge Danger

**Door:** two-way

**Blast Radius:** relay, frontend
