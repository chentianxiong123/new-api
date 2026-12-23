Agent: pi 1.10.0 · cpa/minimax-m3.1-flash · ryzen5-5500u · 2026-12-18

## Request summary

Allow a channel's `model_mapping` value to be `string | string[]`, so one unified requested model name can map to multiple candidate upstream model names within the same channel.

Use case: one channel exposes the same model under several upstream IDs (for example `Pro/deepseek-ai/DeepSeek-R1` and `deepseek-ai/DeepSeek-R1`); clients call one unified name.

Constraints discussed in the feature context: deterministic selection only (FNV-1a 64 over `token_id:user_id:using_group`), no random or round-robin selection, no wildcard/gjson, no `common.Sha1`, preserve existing chaining/cycle detection/base-model fallback, and reject `null` and non-string array values strictly. Related: #1709, #2171, and closed #2406.

## Summary

Feature request: extend `model_mapping` values from `string` to `string | string[]`.

Current upstream `main` cannot express this: `relay/helper/model_mapped.go` decodes `model_mapping` into `map[string]string` (line 22), so an array value fails with `unmarshal_model_mapping_failed`. The frontend validation also expects string values only.

Proposed semantics:

- `string`: unchanged.
- `string[]`: validate every item as a string, choose one candidate deterministically, and let the chosen candidate continue through existing chaining, cycle detection, and base-model fallback.
- `[]` and all-empty-string arrays mean no mapping, matching the existing empty-string behavior.
- `null`, numbers, booleans, objects, nested arrays, and arrays with non-string items return `unmarshal_model_mapping_failed`.

## Evidence

- Version / deploy / database: upstream `main` at `0143253` (2026-12-17), source checkout; feature confirmation does not depend on deployment or database.
- Actual: `relay/helper/model_mapped.go` uses `map[string]string`; `model_mapping: {"DeepSeek-R1":["Pro/deepseek-ai/DeepSeek-R1","deepseek-ai/DeepSeek-R1"]}` is rejected. The channel editor only validates string values.
- Expected: the same mapping is accepted and the relay chooses a candidate deterministically while preserving the current mapping chain and fallback behavior.
- Reproduce: save the array mapping above on a channel and send a request using `DeepSeek-R1`; current `main` rejects the mapping at decode time.

## Blast Radius

- Impact: relay model mapping and channel editor UI
- Frequency: requested feature; no effect on existing mappings unless a user configures an array value
