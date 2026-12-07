# Cost model

```
GPU-hours        = GPU count × allocated hours (vm_allocated → vm_released)
GPU charge       = GPU-hours × hourly rate          (replaced by the billed amount when --billing is given)
Storage          = GiB × $/GiB-month ÷ 730 × disk lifetime hours (disk_created → disk_deleted; bills while stopped)
Total (gross)    = GPU + storage + separate test host + billed transfer + paid API/judge (none planned)
Net              = gross − promotional credits applied
Cost per success = assigned cost ÷ passes on the first valid attempt; undefined when there are 0 passes
```

- Self-hosted endpoint calls and KV cache use GPU time that is already billed, so they cost nothing extra. Weights only add disk.
- **Two models in one session:** model-specific hours (model_launch → model_stopped) go to that model. Shared hours (boot, data, grader verification, idle, export) and storage are split by model-hour share.
- **Within a model:** direct cost per case = case wall time (including failed and infra attempts) × rate. The remainder (startup, smoke, idle, storage) is spread over categories by their share of wall time.
- `configs/pricing.nebius.yaml` rates are **placeholders** until you enter the live quote. Reports say so.

## Forecast

Per-case seconds by category are taken from the measured pilot and split into model time and other time. Other models: model time × speed multiplier × output-length multiplier, plus the same other time. Then × main-benchmark case counts (150/154/98/30), × (1 + idle fraction), + startup, × GPU count. Low/base/high come from the per-category spread and the multiplier ranges in `configs/forecast/plan10.yaml` (10 models of the final plan; `models10.yaml` is the pre-pilot record), which also records the evidence level of each multiplier. (The pre-pilot forecast in `reports/forecast10/` is kept as a record; the current forecast is `reports/forecast_plan/`, Nebius cash only.)

## Measured rows and the final plan (9 models x 434 cases)

`cbench forecast10` builds `reports/forecast_plan/forecast_plan.md` for the 10 models. Hardware is NVIDIA H100 80 GB (1 GPU: Granite, Qwen3.5-9B, Mellum, Devstral, Qwen3-Coder, GPT-OSS-120B) and B300 288 GB (GLM-5.3 and Ergo on 4, Mistral Large 4 and Kimi K3.1 Pro on 8); GPU counts are preliminary until validated. Per model: 366 public cases plus the 2 Klavis chains (368 public attempts) and, separately, 66 fresh cases (434). Per-case time comes from the measured Qwen3.5-9B pilot by sub-task (dataset); FreshStack and the fresh cases use the category mean; single Klavis steps use Granite's measured chain step time. Other models: model time x speed x output length, with speed from a decode model (seconds per token = GB read per token / effective bandwidth + overhead) fitted on the measured Qwen3.5-9B and Devstral runs and checked on Granite, and output length from measured (Devstral 0.25x Qwen) or analogy values. One VM session per model adds a size-based setup (weights download and cold load at the measured 195 MB/s, engine start, grader images). The 2 chains use Granite's measured 3.85 h as the low end; base 8 h and high 16 h at the Qwen pace are assumptions (the task caps sum to about 61 h). Prices per GPU-hour: H100 spot $0.79, H100 on-demand $4.50, B300 on-demand $9.50; the console's B300 spot "from $0.99" is a floor shown only as a sensitivity. Day-1 bill check: 2.60 GPU-hours billed against 2.35 in the timeline, so timeline estimates run about 0.25 h low per fresh session until the real bill is imported.
