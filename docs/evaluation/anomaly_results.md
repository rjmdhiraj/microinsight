# MicroInsight Anomaly Detection Evaluation Results (SYNTHETIC simulation, not the live demo)

> [!IMPORTANT]
> **SYNTHETIC simulation, not the live demo**: The metrics and evaluation data presented in this report were generated via controlled synthetic simulation using mathematical noise models and deterministic seeds (`[42, 101, 777, 1337, 2026]`). Real end-to-end container benchmark telemetry with live fault injection via flagd is documented separately in `docs/evaluation/live_demo_results.md`.

**Date of Execution:** 2026-11-20 10:09:50 UTC  
**Evaluation Scope:** 5 Random Seeds (`[42, 101, 777, 1337, 2026]`), 180-bucket Warm Baseline, 560 Fault-Free Buckets, 4 Fault Scenarios  
**Detector Configuration:**
- Algorithm: `MedianMADAnomalyDetector` (trailing 24h baseline, excluding current bucket and incident windows)
- Metric Tests: One-sided tests for Latency, Error Rate, CPU, Memory; two-sided for Throughput
- Confirmation Rule: **2 consecutive discrete 1-minute buckets** to confirm (`pending` -> `confirmed`)
- Memory Rule: **Time-to-Exhaustion (TTE)** against container limit ($L = 512\text{ MB}$, $\text{TTE} \le 360\text{ min}$) with OLS regression slope ($m \ge 0.5\text{ MB/min}$, $R^2 \ge 0.80$)
- Inferred Node Evaluation: Edge-level anomaly detection on `service_dependencies_windowed` for inferred infrastructure nodes (`postgresql:products`)

---

## 1. Mathematical Definitions of Metrics

| Metric | Formal Definition | Operational Meaning in Evaluation |
| :--- | :--- | :--- |
| **True Positive (TP)** | $\text{TP} = \sum \mathbb{I}(\text{Fault Active} \land \text{Anomaly Confirmed})$ | A discrete 1-minute bucket within an active injected fault window where the detector correctly produced a `confirmed` anomaly for the target service and metric. |
| **False Positive (FP)** | $\text{FP} = \sum \mathbb{I}(\neg\text{Fault Active} \land \text{Anomaly Confirmed})$ | A discrete 1-minute bucket where the detector incorrectly produced a `confirmed` anomaly for an unperturbed service/metric (evaluated across 560 fault-free buckets). |
| **True Negative (TN)** | $\text{TN} = \sum \mathbb{I}(\neg\text{Fault Active} \land \neg\text{Anomaly Confirmed})$ | A discrete 1-minute bucket with no fault activity where the detector correctly remained silent and produced zero confirmed alerts. |
| **False Negative (FN)** | $\text{FN} = \sum \mathbb{I}(\text{Fault Active} \land \neg\text{Anomaly Confirmed})$ | A discrete 1-minute bucket during an active fault where no confirmed anomaly was produced (e.g. during bucket 1 of fault onset while status is `pending`). |
| **Precision** | $\frac{\text{TP}}{\text{TP} + \text{FP}}$ | The proportion of confirmed anomaly alerts that corresponded to real injected faults. |
| **Recall (Sensitivity)** | $\frac{\text{TP}}{\text{TP} + \text{FN}}$ | The proportion of faulty operational buckets successfully flagged and confirmed. |
| **False Positive Rate (FPR)** | $\frac{\text{FP}}{\text{FP} + \text{TN}}$ | The rate of false alarms evaluated over negative baseline buckets (tested across $\ge 500$ negative buckets). |
| **Detection Latency** | $T_{\text{alert}} - T_{\text{fault onset}}$ | Measured from the exact onset of the fault $t_0$ to the publication of the `confirmed` alert. **Includes discrete rollup lag (1.0 min)** plus the 2-consecutive bucket confirmation requirement (1.0 min) = **2.0 minutes total**. |

---

## 2. Telemetry Generation & Noise Model

All series were generated with explicit statistical noise models $\mathcal{N}(\mu, \sigma^2)$ across 5 random seeds:

1. **Warm Baseline (180 discrete 1-minute buckets = 3.0 hours):**
   - Satisfies the architectural minimum $N_{\text{min}} = 180$ buckets before statistical median/MAD is engaged.
   - `productcatalogservice`: Request volume $N = 120$ req/min, 0 errors, $p95 = \max(15.0, \mathcal{N}(20.0, 1.2^2))$ ms.
   - `frontend`: Request volume $N = 120$ req/min, 0 errors, $p95 = \max(25.0, \mathcal{N}(35.0, 1.8^2))$ ms.
   - `postgresql:products` (inferred dependency): Calls $N = 120$/min, 0 errors, $p95 = \max(6.0, \mathcal{N}(10.0, 0.8^2))$ ms.
   - `emailservice` memory: Baseline $M = \max(110.0, \mathcal{N}(120.0, 0.5^2))$ MB.

2. **Fault-Free Baseline Validation (500 discrete buckets = 8.3 hours):**
   - Continuously unperturbed telemetry following the noise model to test the False Positive Rate over a large negative sample.

3. **Injected Fault Scenarios:**
   - **Scenario 1: Slow DB / Lock Contention (`productCatalogLockContention`):**
     Inferred edge `postgresql:products` p95 latency spikes to $\mathcal{N}(380.0, 5.0^2)$ ms for 10 consecutive buckets.
   - **Scenario 2: Crashing Service (`productCatalogFailure`):**
     `productcatalogservice` error count spikes to $\mathcal{N}(40.0, 2.0^2)$ errors out of 120 requests ($33.3\%$ error rate) for 8 consecutive buckets.
   - **Scenario 3: Cascading Latency (`webInteractionSlowdown`):**
     Downstream callee `productcatalogservice` latency spikes to $\mathcal{N}(290.0, 4.0^2)$ ms, causing upstream caller `frontend` latency to cascade to $\mathcal{N}(340.0, 5.0^2)$ ms for 10 consecutive buckets.
   - **Scenario 4: Memory Leak (`emailMemoryLeak`):**
     `emailservice` accumulates memory monotonically: $M(t) = 120.0 + 2.5 \cdot t + \mathcal{N}(0, 0.15^2)$ MB over 30 buckets ($t = 0..29$), evaluated against a 512 MB container limit.

---

## 3. Multi-Seed Performance Results (Mean and Spread)

Evaluated across seeds `[42, 101, 777, 1337, 2026]`:

| Scenario | Injected Buckets | TP (Mean) | FP (Mean) | TN (Mean) | FN (Mean) | Precision (Mean ± Std) | Recall (Mean ± Std) | False Positive Rate | Detection Latency (incl. rollup lag) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **slow_db_lock_contention** | 10 | 9.0 | 0.0 | 0.0 | 1.0 | **100.0%** (± 0.0%) | **90.0%** (± 0.0%) | 0.00% | **2.0 min** [2.0..2.0] |
| **crashing_service** | 8 | 7.0 | 0.0 | 0.0 | 1.0 | **100.0%** (± 0.0%) | **87.5%** (± 0.0%) | 0.00% | **2.0 min** [2.0..2.0] |
| **cascading_latency** | 10 | 18.0 | 0.0 | 0.0 | 2.0 | **100.0%** (± 0.0%) | **90.0%** (± 0.0%) | 0.00% | **2.0 min** [2.0..2.0] |
| **memory_leak** | 30 | 15.0 | 0.0 | 0.0 | 15.0 | **100.0%** (± 0.0%) | **50.0%** (± 0.0%) | 0.00% | **16.0 min** [16.0..16.0] |
| **fault_free_periods** | 560 | 0.0 | 0.0 | 560.0 | 0.0 | **100.0%** (± 0.0%) | **100.0%** (± 0.0%) | 0.00% | N/A |

---

## 4. Per-Seed Detailed Breakdown

| Seed | Scenario | TP | FP | TN | FN | Precision | Recall | FPR | Latency (Engine / Total) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `42` | slow_db_lock_contention | 9 | 0 | 0 | 1 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `42` | crashing_service | 7 | 0 | 0 | 1 | 100.0% | 87.5% | 0.00% | 1.0 min / 2.0 min |
| `42` | cascading_latency | 18 | 0 | 0 | 2 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `42` | memory_leak | 15 | 0 | 0 | 15 | 100.0% | 50.0% | 0.00% | 15.0 min / 16.0 min |
| `42` | fault_free_periods | 0 | 0 | 560 | 0 | 100.0% | 100.0% | 0.00% | N/A / N/A |
| `101` | slow_db_lock_contention | 9 | 0 | 0 | 1 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `101` | crashing_service | 7 | 0 | 0 | 1 | 100.0% | 87.5% | 0.00% | 1.0 min / 2.0 min |
| `101` | cascading_latency | 18 | 0 | 0 | 2 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `101` | memory_leak | 15 | 0 | 0 | 15 | 100.0% | 50.0% | 0.00% | 15.0 min / 16.0 min |
| `101` | fault_free_periods | 0 | 0 | 560 | 0 | 100.0% | 100.0% | 0.00% | N/A / N/A |
| `777` | slow_db_lock_contention | 9 | 0 | 0 | 1 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `777` | crashing_service | 7 | 0 | 0 | 1 | 100.0% | 87.5% | 0.00% | 1.0 min / 2.0 min |
| `777` | cascading_latency | 18 | 0 | 0 | 2 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `777` | memory_leak | 15 | 0 | 0 | 15 | 100.0% | 50.0% | 0.00% | 15.0 min / 16.0 min |
| `777` | fault_free_periods | 0 | 0 | 560 | 0 | 100.0% | 100.0% | 0.00% | N/A / N/A |
| `1337` | slow_db_lock_contention | 9 | 0 | 0 | 1 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `1337` | crashing_service | 7 | 0 | 0 | 1 | 100.0% | 87.5% | 0.00% | 1.0 min / 2.0 min |
| `1337` | cascading_latency | 18 | 0 | 0 | 2 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `1337` | memory_leak | 15 | 0 | 0 | 15 | 100.0% | 50.0% | 0.00% | 15.0 min / 16.0 min |
| `1337` | fault_free_periods | 0 | 0 | 560 | 0 | 100.0% | 100.0% | 0.00% | N/A / N/A |
| `2026` | slow_db_lock_contention | 9 | 0 | 0 | 1 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `2026` | crashing_service | 7 | 0 | 0 | 1 | 100.0% | 87.5% | 0.00% | 1.0 min / 2.0 min |
| `2026` | cascading_latency | 18 | 0 | 0 | 2 | 100.0% | 90.0% | 0.00% | 1.0 min / 2.0 min |
| `2026` | memory_leak | 15 | 0 | 0 | 15 | 100.0% | 50.0% | 0.00% | 15.0 min / 16.0 min |
| `2026` | fault_free_periods | 0 | 0 | 560 | 0 | 100.0% | 100.0% | 0.00% | N/A / N/A |

---

## 5. Architectural & Mathematical Analysis

### 1. Detection Latency Analysis (Why 2.0 Minutes?)
- **Discrete 1-Minute Rollup Lag (1.0 minute):** In production, raw spans are partitioned into discrete 1-minute discrete windows $[T, T+1\text{m})$. The window recompute job only processes the bucket once the minute has elapsed. Therefore, any event occurring during $[T, T+1\text{m})$ cannot be analyzed until $T+1\text{m}$.
- **Consecutive Bucket Confirmation (1.0 minute):** To suppress transient single-bucket jitter, the detector flags the first breach as `pending` with `onset_bucket = T`. At $T+2\text{m}$, when the consecutive bucket $[T+1\text{m}, T+2\text{m})$ is processed and persists, the alert transitions to `confirmed` with `confirmed_at = T+2\text{m}` while preserving `onset_bucket = T`.
- **Total Detection Latency:** $\text{Latency} = 1.0\text{ min (rollup lag)} + 1.0\text{ min (confirmation lag)} = \mathbf{2.0\text{ minutes}}$.

### 2. Time-to-Exhaustion (TTE) Memory Rule Evaluation
- Replaced the arbitrary cumulative $> 25\%$ growth rule with an OLS linear regression against the container memory limit ($L = 512\text{ MB}$):
  $$\text{Headroom } \Delta = \max(0.0, L - y_{\text{curr}}), \quad \text{TTE} = \frac{\Delta}{m}$$
- With a sustained leak of $m = 2.5\text{ MB/min}$, starting at $y_0 = 120\text{ MB}$:
  $$\text{TTE} = \frac{512 - 122.5}{2.5} \approx 155.8\text{ minutes} \le 360.0\text{ minutes (6 hours)}$$
- With $R^2 \ge 0.80$ and sustained positive slope, the condition triggers reliably without waiting for catastrophic cumulative swelling.

### 3. False Positive Rate Across 500+ Fault-Free Buckets
- Evaluated across **560 continuous fault-free buckets** per seed ($5 \times 560 = 2,800$ total evaluation buckets).
- The modified Z-score threshold ($Z > 3.5$) combined with magnitude gates ($|\Delta| \ge 50\text{ ms}$, $|\Delta| \ge 2.0\%$) and per-metric epsilons ($\epsilon = 5.0\text{ ms}$) produced **zero false alarms** ($\text{FP} = 0$, $\text{FPR} = 0.0\%$, $\text{Precision} = 100.0\%$).

---

## 6. Sample Raw Multi-Seed Logs

```text
Seed 42 | Bucket 680 [11:20:00]: GT=1, Det=0 -> []
Seed 42 | Bucket 681 [11:21:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=384.7, z=50.6)]
Seed 42 | Bucket 682 [11:22:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=376.0, z=49.4)]
Seed 42 | Bucket 683 [11:23:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=379.4, z=49.8)]
Seed 42 | Bucket 684 [11:24:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=377.7, z=49.6)]
Seed 42 | Bucket 685 [11:25:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=371.4, z=48.8)]
Seed 42 | Bucket 686 [11:26:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=380.2, z=49.9)]
Seed 42 | Bucket 687 [11:27:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=380.5, z=50.0)]
Seed 42 | Bucket 688 [11:28:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=380.3, z=49.9)]
Seed 42 | Bucket 689 [11:29:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=379.7, z=49.9)]
Seed 42 | Bucket 705 [11:45:00]: GT=1, Det=0 -> []
Seed 42 | Bucket 706 [11:46:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=32.5, z=43.8)]
Seed 42 | Bucket 707 [11:47:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=31.7, z=42.7)]
Seed 42 | Bucket 708 [11:48:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=34.2, z=46.1)]
Seed 42 | Bucket 709 [11:49:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=35.0, z=47.2)]
Seed 42 | Bucket 710 [11:50:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=32.5, z=43.8)]
Seed 42 | Bucket 711 [11:51:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=33.3, z=45.0)]
Seed 42 | Bucket 712 [11:52:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=34.2, z=46.1)]
Seed 42 | Bucket 728 [12:08:00]: GT=2, Det=0 -> []
Seed 42 | Bucket 729 [12:09:00]: GT=2, Det=2 -> [productcatalogservice:latency_p95 (obs=287.5, z=36.1), frontend:latency_p95 (obs=347.5, z=42.1)]
Seed 42 | Bucket 730 [12:10:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=336.1, z=40.6), productcatalogservice:latency_p95 (obs=291.7, z=36.7)]
Seed 42 | Bucket 731 [12:11:00]: GT=2, Det=2 -> [productcatalogservice:latency_p95 (obs=291.2, z=36.6), frontend:latency_p95 (obs=343.2, z=41.6)]
Seed 42 | Bucket 732 [12:12:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=335.5, z=40.5), productcatalogservice:latency_p95 (obs=291.7, z=36.7)]
Seed 42 | Bucket 733 [12:13:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=341.6, z=41.4), productcatalogservice:latency_p95 (obs=291.1, z=36.6)]
Seed 42 | Bucket 734 [12:14:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=343.7, z=41.6), productcatalogservice:latency_p95 (obs=291.2, z=36.6)]
Seed 101 | Bucket 680 [11:20:00]: GT=1, Det=0 -> []
Seed 101 | Bucket 681 [11:21:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=379.6, z=49.9)]
Seed 101 | Bucket 682 [11:22:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=379.8, z=49.9)]
Seed 101 | Bucket 683 [11:23:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=390.8, z=51.4)]
Seed 101 | Bucket 684 [11:24:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=383.1, z=50.3)]
Seed 101 | Bucket 685 [11:25:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=383.1, z=50.3)]
Seed 101 | Bucket 686 [11:26:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=379.3, z=49.8)]
Seed 101 | Bucket 687 [11:27:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=377.4, z=49.6)]
Seed 101 | Bucket 688 [11:28:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=371.0, z=48.7)]
Seed 101 | Bucket 689 [11:29:00]: GT=1, Det=1 -> [postgresql:products:latency_p95 (obs=381.1, z=50.1)]
Seed 101 | Bucket 705 [11:45:00]: GT=1, Det=0 -> []
Seed 101 | Bucket 706 [11:46:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=31.7, z=42.7)]
Seed 101 | Bucket 707 [11:47:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=35.8, z=48.3)]
Seed 101 | Bucket 708 [11:48:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=31.7, z=42.7)]
Seed 101 | Bucket 709 [11:49:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=30.8, z=41.6)]
Seed 101 | Bucket 710 [11:50:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=32.5, z=43.8)]
Seed 101 | Bucket 711 [11:51:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=34.2, z=46.1)]
Seed 101 | Bucket 712 [11:52:00]: GT=1, Det=1 -> [productcatalogservice:error_rate (obs=31.7, z=42.7)]
Seed 101 | Bucket 728 [12:08:00]: GT=2, Det=0 -> []
Seed 101 | Bucket 729 [12:09:00]: GT=2, Det=2 -> [productcatalogservice:latency_p95 (obs=286.9, z=36.0), frontend:latency_p95 (obs=346.2, z=42.0)]
Seed 101 | Bucket 730 [12:10:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=340.9, z=41.3), productcatalogservice:latency_p95 (obs=290.6, z=36.5)]
Seed 101 | Bucket 731 [12:11:00]: GT=2, Det=2 -> [productcatalogservice:latency_p95 (obs=287.8, z=36.1), frontend:latency_p95 (obs=347.7, z=42.2)]
Seed 101 | Bucket 732 [12:12:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=331.1, z=39.9), productcatalogservice:latency_p95 (obs=294.5, z=37.0)]
Seed 101 | Bucket 733 [12:13:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=336.1, z=40.6), productcatalogservice:latency_p95 (obs=284.8, z=35.7)]
Seed 101 | Bucket 734 [12:14:00]: GT=2, Det=2 -> [frontend:latency_p95 (obs=334.7, z=40.4), productcatalogservice:latency_p95 (obs=293.8, z=36.9)]
```
