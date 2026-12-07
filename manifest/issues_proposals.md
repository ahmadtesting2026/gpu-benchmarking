## Proposed replacements (not applied)

| Pilot ID | Problem | Proposal | Status |
|---|---|---|---|
| U07 | `default/test` position 203 does not exist (163 rows). The `labels` config has 858 rows, but it holds message-quality labels, not generation inputs. | default/test row 40 (`apache/libcloud` `b9747bc0…`), chosen by the deterministic rule 203 mod 163. Any unused row 0–162 except 5 and 71 works. | awaiting decision |
| M01–M04 | All four rows are `none`. A constant "no smell" answer scores 4/4, so the category result would not measure smell detection. | Keep M01 and M03 (`none`). Replace M02 with row 375 (data class, labels `minor, minor`) and M04 with row 4878 (feature envy, labels `minor, none, minor` → median `minor`). | awaiting decision |
| A10 | "Alphabetical" order is ambiguous. Codepoint order gives `AndrewRPorter_yahoo-historical`; case-insensitive order gives `aadhithya_rajiniPP`. A09 = `7ossam81_EvoloPy` under both. | Keep codepoint order (Python `sorted`, `LC_ALL=C ls`). | awaiting decision |
| M08 | No prebuilt GHCR image `swe-polybench.eval.x86_64.sveltejs__svelte-467:v1.1`. | Build from the dataset Dockerfile on the VM during the weights download. If that fails, propose the next JavaScript instance after row 193 that has a prebuilt image. | verify on VM |

## Proposed adaptations (not applied)

| Pilot IDs | Adaptation | Why |
|---|---|---|
| U08–U10 | Read-only tool exploration of the module instead of the dataset's inline `relevant_code_context` (70K–243K characters). | Inline context cannot fit in 16,384 tokens; truncating it would silently drop code. |
| M05–M06 | Location pre-match plus blinded human confirmation instead of the GPT-5.2 judge. | No paid judge in the pilot. |
| M09–M10 | `context_tokens: 40960` (server `max_model_len` 40960). | The prompt alone is ~28.6K (M09) and ~35.2K (M10) tokens, which is more than 32K plus output. |
| A09–A10 | `context_tokens: 32768`. | Whole-repo translation history exceeds 16K. |
| All agent cases | Wrap-up call: when the remaining window or turns run low, one final call without tools asks for the answer. | Uniform for all models and logged as `wrap_up`, so a long investigation still ends in a gradable answer. No context is removed. |
