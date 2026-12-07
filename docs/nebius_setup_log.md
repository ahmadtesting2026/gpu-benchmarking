# Nebius console setup log (source material for the setup guide)

Recorded from the user's screenshots on 2026-12-06. Screenshots are in `docs/nebius_console_screens/` (gitignored: they show tenant/project names). Console wording and layout are exactly as seen; nothing here is from Nebius documentation.

**Status: VM not yet created. Nothing is billing.** Last step reached: Review page, which showed *Public IP address: None* (to be fixed before Create).

## Account and console layout

- Console: the Nebius web console. Tenant and project shown in the top bar; project `default-project-eu-north1` (region **eu-north1**, Finland).
- Left sidebar: Home, Compute (Virtual machines, Kubernetes, GPU clusters), Storage, Networking, Serverless AI, AI orchestration, PostgreSQL, MLflow, Applications, Cryptography, Observability; under *Manage*: **Billing**, **Administration**.
- Before billing was set up, a purple banner read "Set up billing to start creating resources. Explore available grants and credits." After the user applied credits and finished billing, the banner was gone. (screens 01, 03)
- Home page, "Preemptible VM spot prices" cards: B200 $2.00 (us-central1), B300 $1.00 (uk-south1), **H100 $0.79 (eu-north1)**, per GPU hour; other GPU platforms were listed and are out of scope. (01)

## Prices (screens 02, 05, 10)

Price list (search "h100"), all eu-north1, per GPU hour, valid from the dates shown, **excluding discounts, taxes and VAT**:

| Product | Price |
|---|---|
| Compute, NVIDIA H100 NVLink (on-demand) | $4.50 (valid from 01 Oct 2026) |
| Compute, **Preemptible** NVIDIA H100 NVLink | **From $0.79** (valid from 02 Nov 2026) |
| Applications, standalone app on H100 NVLink | $4.50 |

Create-VM cost estimate (per-second billing; month = 730 h; "actual costs may vary"):

| Configuration | Compute | Storage | Total |
|---|---|---|---|
| Another GPU platform, Regular (form default), 1280 GiB disk | $5.40 | $0.13 | $5.53/h |
| **H100, Preemptible**, 1280 GiB disk | $0.79 | $0.13 | $0.92/h |
| H100, Preemptible, 200 GiB disk | $0.79 | $0.02 | $0.81/h |
| **H100, Preemptible, 400 GiB disk (chosen)** | $0.79 | $0.04 | **$0.83/h** ($605.9/month) |

Derived disk rate: about $0.074 per GiB-month (1280 GiB = $0.13/h). Recorded in `configs/pricing.nebius.yaml`.

## Create virtual machine: what the form offered and what we chose

Wizard steps (left list): Compute, Storage, Network, Configuration, Review. Bottom buttons: *View code* (shows equivalent CLI/Terraform; not needed), *Next*, *Review and create* (skips remaining steps; use Next instead).

### Compute (screens 04, 05, 06)
- Defaults pitfalls: the form opened on a different GPU platform and the **Regular** (on-demand) tab, costing $5.53/h. Must switch.
- Tabs: *With GPUs / Without GPUs*; *Regular / Preemptible*. Chosen: **With GPUs + Preemptible**.
- Platform chosen: **NVIDIA H100 NVLink**, platform ID `gpu-h100-sxm`, GPU memory 80 GB. Other preemptible platforms were listed (out of scope: the project uses only H100 80 GB and B300 288 GB); B300 showed "Different region". One platform was listed as unavailable.
- Preset: **1 GPU - 16 CPUs - 200 GiB RAM**. VM name: default (`<vm-name>`). Labels: optional, left empty.
- **Max price is a required field** for preemptible, but its dropdown offers only **"Follows spot price"**; no custom cap was available. "Add billing details" sits next to it (not used). Note under the estimate: spot pricing "can change within an hour".

### Storage (screens 07, 08, 09, 10)
- Boot disk default: **Ubuntu 24.04 LTS for NVIDIA GPUs (Kernel 7.0, NVIDIA 580 LTS) x86_64**, image id `ubuntu24.04-kernel-7.0-nvidia580-x86_64`, **1280 GiB SSD** by default (expensive: $0.13/h).
- Boot disk dialog: tabs *New VM-managed disk / Existing disk*; source type *Public image*; type **SSD** (others: SSD NRD, SSD IO); encryption on by default; size range 40 to 8192 GiB, **can only be increased after creation**; block size 4 KiB; SSD performance 450 MiB/s and 20000 IOPS at this size.
- Chosen size: **400 GiB** (reasoning: our disk estimate is about 155 GB used, see `reports/READINESS.md`; 200 GiB would be about 80% full).
- Additional disks and shared filesystems: none.

### Network (screen 12)
- Network: *Create default network*. Public addressing: Hostname *Same as VM ID*. No public IP toggle was visible on this page.

### Configuration (screen 13)
- Fields: *Username and SSH key* (+ Create), *Service account* (select or create), *Custom cloud-init config* toggle (off).
- Chosen: username **ubuntu**; SSH key from a new local key pair `~/.ssh/nebius_bench` (public half pasted into the form); service account none; cloud-init off.

### Review (screen 14)
- Showed: Type Preemptible; H100 NVLink `gpu-h100-sxm`; 80 GB; preset 1 GPU - 16 CPUs - 200 GiB RAM; Max price *Follows spot price*; boot disk 400 GiB SSD, encryption enabled; network *Create default network*, primary private IP Auto, **Public IP address: None**; user ubuntu.
- **Problem found: Public IP None means no SSH from outside.** Fix: Network step, set a public IP (dynamic is enough), then re-check the Review page.

## Decisions and why

| Decision | Reason |
|---|---|
| Preemptible H100, not on-demand | $0.79 vs $4.50 per GPU-hour; on-demand could consume most of the $25 credits |
| 400 GiB disk (not 200, not 1280) | 200 too tight against the corrected 155 GB estimate; 1280 wasteful; disks cannot shrink |
| "Follows spot price" | the only option offered; mitigate by checking cost hourly and stopping the VM when idle |
| Dedicated SSH key `nebius_bench`, no passphrase | none existed on the Mac; scoped to this VM |

## Open items for the guide

- Where the public IP setting actually lives (to be recorded once found).
- Quota check: not yet seen (search "quotas" in the console); VM creation will show any error.
- After creation: record the VM's IP, creation time, and mark `vm_allocated` / `disk_created` with `cbench hosting mark`.
- SSH command: `ssh -i ~/.ssh/nebius_bench ubuntu@<VM_IP>`.
- After the run: stop the VM, confirm status *Stopped*, delete the disk, export the bill.

## "View code" output (Terraform, pasted by the user, 2026-12-06)

The console's equivalent Terraform for the form as configured. Facts it confirms:

- `resources`: platform `gpu-h100-sxm`, preset `1gpu-16vcpu-200gb`.
- `boot_disk.managed_disk.spec`: type `NETWORK_SSD`, block size 4096, `size_bytes = 429496729600` (= 400 GiB), image family `ubuntu24.04-kernel-7.0-nvidia580-x86_64`.
- `preemptible = { on_preemption = "1" }`, `follows_spot_price = {}`, **`recovery_policy = "FAIL"`**: after a spot preemption the VM is **not** restarted automatically; start it manually from the console and resume the run.
- `reservation_policy = { policy = "FORBID" }`.
- SSH access is set through `cloud_init_user_data` (user `ubuntu`, passwordless sudo, the public key we generated).
- **`network_interfaces = [{ name = "eth0", ip_address = {} }]` has no `public_ip_address` block**, which matches the Review page ("Public IP address: None"). The VM would be unreachable from the Mac. A public IP must be added (form option not found on the Network step; see below).
- No `subnet_id` is given: the form creates a default network.

## Networking menu and the permission error (screens 15-18)

- **Networking** sidebar entries: *Virtual Networks* and *Tunnels* only (no separate public-IP page).
- **Virtual Networks** has tabs Networks / Subnets / DNS, all at 0, with a "Create default network" button. The VM form's Network step (screen 15) offered only "Create default network" and the hostname radio (Same as VM ID / Custom), with no public IP option.
- **Clicking "Create default network" failed:** `[permission_denied] Permission denied to <project-id>`. Request ID `<request-id>`, Trace ID `f856432e4218b045bf052c0a8bcedced`.
- Possible causes (unconfirmed): billing profile/payment method not fully set up (the VM form showed an "Add billing details" button), the user not being in the project's admins group, or permissions still propagating after billing setup. Next checks: Billing page, Administration/IAM, retry after a few minutes, then Nebius support with the Request ID.

## Billing details form (screen 19): probable cause of the permission error

- The "Add billing details" page (reached from the VM form button or Billing) has tabs *Individual / Company*, then first/last name, country of residence, street, city, postal code (all required), then **Payment** with two alternatives: **Add card** ("We'll charge you $5 to top up your balance") or **Add promo code** ("Activate using a promo code").
- The earlier "Error creating network: permission_denied" appears consistent with this profile being incomplete, even after credits were applied. (Not confirmed until the profile is saved and the network creation is retried.)
- Guide note: a new account needs the billing profile finished (details + card or promo code) before any resource can be created. Prefer the promo code when credits came as a code (no card, no charge). With a card on file, usage beyond credits can be charged.
- Personal details entered on this form are the user's own and are intentionally not recorded here.

## Network created after finishing billing (screen 20)

- After the billing profile was completed and the balance showed as updated, **Create default network succeeded** (confirms the permission error was caused by the incomplete billing profile).
- Result: network `default-network`, status Ready, CIDR 10.0.0.0/13, 1 subnet, 0 allocations ("Allocations" = IP allocations on the network). Subnets tab: 1.
- Next: recreate the VM form and select this network; look for the public IP option.

## Network step after the default network exists (screen 21)

- Fields now shown: **Network** `default-network`; **Subnet** `default-subnet-...`; **Security groups** `default-security-group-...`; **Private addressing** (primary: Auto / Select from already allocated; secondary: Add IP address); **Public addressing**: *Public IP address* with options **None / Auto (dynamic) / Auto (static) / Select from already allocated**, and a badge "3 of 3 remaining" (public IP quota in this project). **Auto (dynamic)** was preselected: this is what we need. Hostname: Same as VM ID.
- Console warning shown: exposing the VM to the internet increases security risk; it suggests a WireGuard jump server. Decision for the pilot: key-only SSH on a dynamic public IP; vLLM bound to 127.0.0.1 only; no other port opened.
- Before this the form had no public-IP option because no network existed (and creating one needed the billing profile).
- To check after creation: the default security group's inbound rules. If SSH to port 22 times out, open only 22.

## Final review before creation (screen 22)

- Compute: Preemptible, NVIDIA H100 NVLink (`gpu-h100-sxm`), 80 GB, preset 1 GPU - 16 CPUs - 200 GiB RAM, max price follows spot price, VM name `<vm-name>`.
- Storage: Ubuntu 24.04 LTS for NVIDIA GPUs (Kernel 7.0, NVIDIA 580 LTS) x86_64, 400 GiB, SSD, 4 KiB blocks, encryption enabled.
- Network: `default-network`, `default-subnet-fp3gyvhd`, a default security group, primary private IP Auto, **public IP Auto (dynamic)**.
- Access: user `ubuntu` (the SSH key line itself is not shown on the Review page; confirm it in "View code" under `ssh_authorized_keys`).
- Cost estimate: $0.79 compute + $0.04 storage = **$0.83/hour** ($605.9/month).
- After clicking Create: note the creation time, wait for Running, copy the public IP, then `cbench hosting mark vm_allocated` and `disk_created` with the console's creation time.

## VM created (screen 23), 2026-12-06T05:11:38+00:00 (UTC, approx.)

- Clicked Create. Virtual machines list shows **1 standalone VM**: `<vm-name>`, ID `<instance-id>`, NVIDIA H100 NVLink, 1 GPU, 16 vCPUs, 200 GiB, created "8 sec. ago".
- **Status was "Stopped" 8 seconds after creation** (not "Starting"). Possibly a transient initial state, or it did not start (no spot capacity / immediate preemption; the VM has `recovery_policy = FAIL`, so it does not retry on its own). If it stays Stopped: row ⋮ menu, then Start.
- Billing note: a stopped VM does not bill the GPU, but the 400 GiB disk bills (about $0.04/h) until deleted. `disk_created` marked in the hosting timeline at the time above. `vm_allocated` is NOT marked yet: mark it when the status first reads Running.

## VM Running (screen 24)

- About 41 seconds after creation the status read **Running** (the initial "Stopped" was a transient state). So a first-seen "Stopped" right after Create does not mean failure: refresh after ~30 s.
- `vm_allocated` marked at 2026-12-06T05:11:30Z (creation time derived from "8 sec ago" at 05:11:38Z). GPU billing is live from here (about $0.83/h incl. disk).
- Next: open the VM row for its public IP, then `ssh -i ~/.ssh/nebius_bench ubuntu@<IP>`.

## VM setup findings (2026-12-06)

- **SSH:** public IP shown on the VM detail page, Network card ("Public IPv4"). `ssh -i ~/.ssh/nebius_bench ubuntu@<IP>` worked first time; host reports H100 80GB HBM3, driver 580.196.07, Docker 29.10, Python 3.12.3, 387 GB root disk.
- **Bootstrap:** `gpg --dearmor` failed over non-interactive SSH ("cannot open /dev/tty"); fixed with `gpg --batch --yes --dearmor`. Python env (incl. torch + CUDA libs) = 6.4 GB.
- **Datasets:** `cbench resolve` on the VM reproduced all 40 inputs; `verify-manifest` OK (final, no hash mismatch).
- **SWT-bench verification bug (mine):** harness "gold" mode submits the *code fix*, not a test, so it can never resolve. Correct reference = `gold_test_patch`, submitted as unified diff with `--patch_types vanilla`. Cost: ~40 billed minutes before it was caught. Lesson: check what "gold" means in each harness before relying on it.
- **SWE-PolyBench harness crash:** `ImportError: pyarrow requires NumPy 2.0 or newer, found 1.26.4` in the harness venv; fixed with `uv pip install "numpy>=2.0"` (now in `prepare_harnesses.sh`).
- **Process hygiene:** `pkill -f` patterns can match your own SSH shell; kill by PID.
- SWT-bench builds base/env/eval images (about 1.4 + 2.9 + 3.2 GB per repo version) and each gold run takes tens of minutes; budget accordingly.

- **Chain reaction in the PolyBench env:** after upgrading numpy to 2.x, `sklearn` failed (`ValueError: numpy.dtype size changed`); fixed by `uv pip install -U scikit-learn scipy pandas` (numpy 2.5.5, sklearn 1.9.1, scipy 1.18.1, pandas 3.1.2). Both are now in `prepare_harnesses.sh`.
- **SWT-bench caches results by run_id:** re-running with the same `--run_id` returns the old result in ~3 s. Always use a unique run_id when re-verifying.
- **SWT-bench gold test patch from the dataset has literal `<patch>`/`</patch>` lines** around the diff; they are stripped before submitting with `--patch_types vanilla`.

## vLLM bring-up findings (2026-12-06)

- **`vllm serve --help` needs the GPU:** run the check container with `--gpus all`; without it vLLM cannot import its compiled extension (`No module named 'vllm._C'`) and even `--help` crashes. Image `vllm/vllm-openai:v0.34.0` has entrypoint `vllm serve` (use `--entrypoint vllm` to override). Check passes: vLLM 0.34.0, mistral_common 1.13.1, all Qwen serve flags accepted.
- **`hf download --include` takes ONE pattern per flag.** Passing several patterns after a single `--include` makes the CLI treat them as literal filenames ("Ignoring `--include` since filenames have been explicitly set"): only 4 safetensors shards and a few text files downloaded, no `config.json`/tokenizer files, and vLLM then failed with "Invalid repository ID or local directory specified: '/model'". Fixed: one `--include` per pattern, and the script now verifies `config.json` + `*.safetensors` before marking the download complete.
- **Qwen3.5-9B weights:** 18 GB on disk, downloaded in about 1.5 minutes from the VM (about 200 MB/s).
- **SWT-bench:** evaluate against `princeton-nlp/SWE-bench_Verified` with `--filter_swt` (not the `eth-sri/..._zsp` prompt dataset); `--predictions_path gold` is the official validation and resolves M09. Result parsing must read only the current run's file (`<model>.<run_id>.json`), otherwise stale results from earlier runs get picked up.
- **SWE-PolyBench Java:** the harness's Dockerfile downloads Maven 3.9.11 from `dlcdn.apache.org`, which no longer hosts it; building the same image from `archive.apache.org` and tagging it `polybench_java_base` fixes it (M07 then verifies).

## End of day 1 (2026-12-06): state

- **Qwen3.5-9B scored run complete:** 40/40 recorded in 17.5 minutes (07:00:31 to 07:18:07 UTC): 8 pass, 20 model failure, 3 context-limit, 9 pending human grading. Results copied to the Mac at `results/vm_export/`; report at `reports/pilot-qwen3.5-9b/report.md`.
- 7 cases were cut at the 8,192-token output cap (G04-G07, G10, M01, M06) and several agent cases hit the 16,384 context (M07, M08, U02-U04, U08-U10, A09): the headline understates the model. A relaxed-limits sensitivity run is an open option.
- Grader fixes found during the run: SWT/PolyBench graders must pass absolute paths (the harness runs from its own directory); SWT result parsing reads only the current run's file. M09/M10 were re-graded from saved answers (no GPU).
- Warm restart 81 s; cold start 76 s (weights already downloaded; initial download about 1.6 min for 18 GB).
- Not measured: host CPU/RAM utilisation; full vLLM server logs were lost when the container was removed (the /metrics CSV and load-log excerpt were kept).
- **Billing ledger:** now sums each vm_allocated -> vm_released interval, so stop tonight / start tomorrow is not billed for the stopped hours. Mark `vm_released` when the console shows Stopped and `vm_allocated` when it shows Running again.
- **Tomorrow's decisions:** (1) relaxed-limits Qwen run, (2) Devstral comparison, (3) human grading of the 9 pending cases, (4) delete the disk after the last run, (5) import the real bill.

## Billing > Usage page (screen 27), read 2026-12-06 after the first session

Where: left sidebar, Billing > **Usage** (also Payments, Budgets, Export, Pricing). Shows a balance card (top right), a date range, a Table/Chart switch, and per-product lines. "Last updated 17:52 UTC": the page lags real time by a few minutes to about an hour.

| Line | Usage | Cost |
|---|---|---|
| Compute: Preemptible NVIDIA H100 NVLink, eu-north1 | 2.33 GPU hours | $1.84 ($0.79/h, matches the price list) |
| Compute: Disk (Network SSD), eu-north1 | 5,207.56 GiB hours (400 GiB x 13.0 h) | $0.51 (about $0.0715 per GiB-month) |
| Virtual Networks: Public IP address | 2.35 IP hours | $0.00 (public IPs are free here) |
| **Total** | | **$2.35**; balance **$22.63** (credits covered all of it) |

- Our timeline-based estimate matched the bill closely: GPU hours 2.354 vs 2.33, GPU cost $1.86 vs $1.84, disk $0.54 vs $0.51.
- No data-transfer line appeared after about 60 GB of downloads (weights, images, datasets) and copying results back.
- The disk keeps accruing (about $0.04/h) after the VM is stopped; stopping the VM stops only the GPU line.
- The bill is imported at `billing/latest.yaml` (`cbench report --billing`, and the dashboard picks it up automatically). Update it from this page after each session.
- Other pages worth knowing for the guide: **Budgets** (set an alert), **Export** (CSV of charges), **Pricing**.

## Session A findings (2026-12-06, afternoon)

- Restart from Stopped: console Start -> Running about 1-2 min; **the public IP changed** (<public-ip-1> -> <public-ip-2>): always read the new one from the VM page (Network card, Public IPv4). The private IP (<private-ip>) does not work from the Mac.
- After a VM restart the GPU is empty (0 MiB) and vLLM is stopped: launch-to-ready took **3.0 minutes** (19:05:51 -> 19:08:53) vs 76 s on day 1, because the page cache was cold after the reboot.
- **Pipeline bug (mine):** after the deliberate kill, a bare `wait` also waited for the 4-hour watchdog, so scoring stalled 11 minutes (19:10-19:21) until I killed the watchdog. Fixed with `wait "$FIRST_PID"`. The gap is recorded as idle time in the hosting timeline.
- **Resume test passed:** the runner was killed with `kill -9` mid-case (U04, after U01-U03 completed); on resume the log shows `run_resumed`, `resume_skip_completed` (count 3) and `interrupted_attempt_detected` (U04 redone as an infrastructure retry, cost kept).

## Session A result (2026-12-06, 19:04-19:49 UTC): relaxed-limits Qwen run

- Run `pilot-qwen3.5-9b-relaxed`: same 40 cases, prompts and graders; context floor 32,768 and output floor 16,384. Complete, 40/40. After grading all 10 written-answer cases: **18/40 passed** (run 1: 14/40).
- Only 4 cases changed from fail to pass (A03, A08, M01, U03) and none from pass to fail; but **the extra tokens did not rescue the cut-off answers**: G04-G07 and M06 used all 16,384 tokens and were cut off again (112 s each, twice as long as before). Those need more than 16k tokens, or loop. A03/A08/M01 flipped with *shorter* answers, so run-to-run sampling noise (temperature 0.6, one attempt) explains much of the movement.
- Relaxed limits cost more time: total case wall time 1,055 s -> 1,736 s (+65%), output tokens 147k -> 203k (+37%).
- Interrupt-and-resume test passed (see the session A findings above). Resume success is now measured.
- Startup after a VM reboot took 3.0 min (cold page cache) vs 76 s on day 1; stage breakdown is in the report.
- Time lost to my own faults is recorded as `excluded_*` events and subtracted from run metrics (still billed): pipeline `wait` bug 0.18 h; day-1 serve-check/download bugs 0.11 h; grader-verification mistakes 0.77 h (estimate).
- The day-1 bill snapshot is kept in `billing/2026-12-06_1752utc.yaml` but is NOT applied to reports any more (it covers day 1 only); import a new snapshot after the VM is stopped.

## Session A close-out (2026-12-06)
- VM stopped 19:55:47 UTC. Excluded from run metrics but billed: 19:10:20-19:21:25 stall (11.1 min) and 19:52:00-19:55:47 post-run wait (3.8 min).
- New files: reports/QUESTIONS.md, reports/pilot-qwen3.5-9b-relaxed/WHAT_HAPPENED.md.

## Screen 29: Billing > Usage after session A (2026-12-06)
- "Last updated 19:03 UTC", so the table covers day 1 only and does not include session A (the VM started 19:04). Total $2.63: preemptible H100 2.60 GPU-h = $2.08; disk 5,658.44 GiB-h = $0.55; virtual networks $0.00.
- Balance card: $21.83, i.e. $3.17 consumed of the $25. My timeline estimate for both days was about $3.12 (within $0.05).
- Usage table lags the clock; re-read it later for the day-2 lines before importing a bill snapshot.

## Session B (Devstral) record (2026-12-06)
- VM started 20:08 UTC (3:08 pm EST; screen 30 shows IP <public-ip-2>, private <private-ip>). Stopped 20:30 UTC (3:30 pm). Run finished 20:28:12; 20:28:12-20:30:00 excluded as post-run wait.
- Devstral weights were NOT on the disk: first-time download 25.8 GB in 132 s (about 195 MB/s). Launch to ready 96 s (weight load 7.5 s from page cache).
- Gotchas found: `cbench report` defaults to the run's sibling session dir (results/vm_export/session), not results/session; keep both in sync (fixed by copying). `hosting mark --phase` rejects post_run; added the excluded interval directly in the timeline file. Report logic fixed: scoring windows are now model-independent, so a different model's earlier run is recognised as the previous run in the ledger.
- Bill: Usage page (screen 29) was last updated 19:03 UTC, before sessions A and B; import after it refreshes.

## Screen 32: Billing > Usage, second look (2026-12-06)
- "Last updated 19:35 UTC": still covers only part of session A (it started 19:04); sessions A's remainder and B (to 20:30) are not in it yet. Total $3.14: preemptible H100 3.14 GPU-h = $2.57; disk 5,875 GiB-h = $0.57; networks $0.00. Balance card $21.49 (so $3.51 consumed, which includes usage newer than the table).
- Check against my timeline: day 1 billed 2.60 GPU-h (my timeline 2.35 h, so the bill is 0.25 h / about $0.20 higher: billing probably began before my vm_allocated mark or ended after my vm_released mark). 19:04 to 19:35 on day 2 is 0.52 h; 2.60 + 0.52 = 3.12 vs 3.14 billed, so the rate and my day-2 marks agree.
- Not imported as a bill snapshot (incomplete). Re-read after the table passes 20:30 UTC.

## Screen 31: Nebius price list for B300 (2026-12-06)
- NVIDIA B300 NVLink, on-demand: $9.50 per GPU-hour (uk-south1, eu-west2, us-north1; valid from 01 Oct 2026). Standalone application on B300: $9.50.
- Preemptible B300 NVLink: "From $0.99" per GPU-hour (valid from 02 Nov 2026), so $0.99 is a floor; the live price can be higher.
- B300 is not listed for eu-north1 (where our H100 VM, disk and weights are): a B300 run needs another region, a new disk and a fresh weights download. Check live price and 8-GPU availability on the VM creation page (the review step shows the price) before launching.
- Used in `configs/forecast/plan10.yaml` and `reports/forecast_plan/`. B300 disk and setup are not costed.

## Docs/housekeeping (2026-12-06, after session B)
- Added the model forecast (now `cbench forecast10`), dashboard tab "10-model forecast".
- The one-page summary is `reports/summary.md` (no longer called a manager summary).

## Screen 33: Billing > Usage, third look (2026-12-06)
- "Last updated 20:08 UTC": covers day 1 and all of session A (ended 19:55); session B (started 20:08) is not in it. Total $3.41: preemptible H100 3.45 GPU-h = $2.82; disk 6,086.89 GiB-h = $0.59; networks $0.00. Balance card $21.48.
- Check: day 1 billed 2.60 GPU-h; session A billed 3.45 - 2.60 = 0.85 h vs my timeline 0.86 h (agrees within 0.01 h). The only gap is day 1: billed 2.60 vs timeline 2.35.
- Expected after session B is added (0.37 h at $0.79 plus disk): about 3.82 GPU-h, about $3.7 all-in to 20:30 UTC (disk keeps adding about $0.04/h).
- Not imported yet: the bill snapshot must cover all three sessions. Re-read once the table passes 20:30 UTC.

## Session C: Granite 4.2 8B, chain AG-31 (2026-12-06)
- VM started by the user (exact click time not given; marked 22:26:40 UTC when first seen Running, screen 34); new public IP <public-ip-3>, same instance and disk (16 vCPUs, 200 GiB RAM, 1x H100, boot disk 400 GiB, preemptible, "Follows spot price"). Stopped at 6:36 pm EST = 23:36 UTC. Run finished 23:24:58; 11 min idle excluded.
- Order used: flag check (`serve_model.sh --check`, OK on vLLM 0.34.0) -> reference-solution check on steps 1, 4, 8 (20 min, CPU only; verifier 5 to 7 min per step) -> Granite download 90 s, launch to ready 66 s -> chain 33.6 min.
- Gotchas: `ssh host 'cmd &'` kept the SSH session open (use `ssh -n -f ... setsid nohup ... < /dev/null &`); the watcher script file must exist before it is started; `hosting mark` has no `post_run` phase (written into the timeline directly).
- Billing page checked 3 times during the day (screens 29, 32, 33); the bill for sessions B and C is not imported yet.

## Screen 35: Billing > Usage, fourth look (2026-12-06, after session C)
- "Last updated 22:37 UTC": day 1, sessions A and B in full, and the first 11 minutes of session C. Total $3.99: preemptible H100 4.00 GPU-h = $3.30; disk 7,084.67 GiB-h = $0.69; networks $0.00. Balance $20.52 (so $4.48 consumed, including usage newer than the table).
- Check: 2.60 (day 1) + 0.86 (A) + 0.37 (B) + 0.18 (C to 22:37) = 4.01 h expected, 4.00 billed. Sessions A, B and C agree with my timeline within 0.01 h; the only gap is day 1 (+0.25 h billed).
- Still not imported as a bill: the page does not yet cover the rest of session C (22:37 to 23:36 UTC). Re-read after about 24 hours, then import.

## Session D: Granite 4.2 8B, chain AG-32 (2026-12-06 23:46 to 2026-12-07 03:22 UTC)
- VM started by the user; marked running 23:45:55 UTC (when first seen Running; same public IP <public-ip-3> as session C). Stopped by the user at about 03:22 UTC; the console time was not given, so the stop is approximate (recorded as 03:22:30).
- Setup on the VM, all excluded from run metrics but billed: chain image build 23:46:32 to 23:52:31; reference-solution check, first attempt failed at steps 8 and 15 because my check assumed whole-tree solutions (my mistake; AG-32's solutions are incremental), then the corrected cumulative check passed on steps 1 to 3 (23:56 to 23:59).
- Run 00:03:47 to 03:21:15 UTC, 3 h 17 min: 0 of 15 steps passed; every verifier gate vetoed on a missing or non-running engine binary. Step 15 took 42 min (91 turns, ended by context wrap-up); step 9 ended by loop detection.
- VM left running 03:21:17 to about 03:22:30 after the copy. Excluded.
- Session cost about $2.85 estimated (3.61 GPU-h); benchmark cost $3.05 in the run report (includes shared overhead). Bill reading not imported yet.
- Pitfall: I guessed at 03:11 that step 15 was a single stuck generation; the data showed it was a normal 91-turn step. Check the step record before guessing.


## Screen 36: Billing > Pricing > List prices, B300 (2026-12-07)
- Same as screen 31: B300 NVLink on-demand $9.5 per GPU hour and Preemptible B300 "From $0.99" in uk-south1, eu-west2 and us-north1 (valid from 01 Oct and 02 Nov 2026); a Standalone application on B300 is also $9.5. Prices exclude taxes and discounts. The forecast uses $9.50 on-demand as the headline and $0.99 only as a floor sensitivity.
