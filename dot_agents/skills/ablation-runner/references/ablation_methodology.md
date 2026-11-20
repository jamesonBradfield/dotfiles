# Ablation Study Methodology for Reward Signal Decomposition

## Purpose

An ablation study systematically removes or isolates components of a system to measure their individual contribution. In GRPO training with composed reward signals, this answers:

1. **Which reward signals actually matter?** — Solo runs reveal standalone value.
2. **Are there synergies or interference?** — Pairwise runs reveal interaction effects.
3. **Is the full composition justified?** — Comparing full vs. subsets quantifies the marginal gain.

## Study Design

### The Ablation Matrix

For N reward signals {R₁, R₂, …, Rₙ}:

| Level | Configurations | Count |
|-------|---------------|-------|
| Solo (order 1) | {R₁}, {R₂}, …, {Rₙ} | N |
| Pairwise (order 2) | {R₁,R₂}, {R₁,R₃}, … | C(N,2) |
| … | … | … |
| Full (order N) | {R₁,R₂,…,Rₙ} | 1 |
| **Total configs** | | **2ᴺ − 1** |

For practical studies (N ≥ 4), restrict to orders 1, 2, and N. This captures solo contributions, pairwise interactions, and the full baseline.

### Multi-Seed Replication

Each configuration runs K times with different random seeds (default K=3). This provides:

- **Mean performance** — the expected behavior of the configuration.
- **Standard deviation** — the stability of the configuration.
- **Statistical power** — K≥3 is the minimum for meaningful variance estimates.

Recommended seeds: Use fixed, well-separated values (e.g., 42, 123, 7) for reproducibility.

## Statistical Analysis

### Cohen's d Effect Size

Cohen's d measures the standardized difference between two groups:

```
d = (M₁ − M₂) / S_pooled

S_pooled = √[((n₁−1)s₁² + (n₂−1)s₂²) / (n₁ + n₂ − 2)]
```

**Interpretation (Cohen, 1988):**

| |d| | Interpretation |
|-----|----------------|
| < 0.2 | Negligible |
| 0.2 – 0.5 | Small |
| 0.5 – 0.8 | Medium |
| ≥ 0.8 | Large |

In ablation analysis, we compute d between the **full model** and each **ablated variant**. A positive d means the full model outperforms.

### Delta Analysis (Leave-One-Out)

For each signal Rᵢ:

```
Δᵢ = mean(full) − mean(full \ {Rᵢ})
```

A large positive Δᵢ means removing Rᵢ hurts performance — the signal is essential. A small or negative Δᵢ suggests the signal is redundant or harmful.

### Interaction Effects

Two signals R_a and R_b have a **synergistic interaction** when:

```
mean({R_a, R_b}) > mean({R_a}) + mean({R_b}) − mean(∅)
```

And an **antagonistic interaction** when the inequality is reversed.

Since we don't run an empty baseline (no rewards), interaction is approximated by comparing the pairwise run against the sum of solo improvements.

## Practical Considerations

### GPU Memory on AMD Hardware

- **V320 (16 GB HBM2, gfx900):** Suitable for models up to ~7B at FP16, or ~13B at INT4.
- **RX 7700 XT (12 GB GDDR6, gfx1102):** Suitable for models up to ~3-4B at FP16.

Ablation runs should use the same GPU and precision across all cells. Never mix hardware within a study.

### Training Duration

Ablation runs do **not** need full training duration. A common practice:

- Use **10-20% of full training steps** for initial screening.
- Run only the top candidates for the full duration.
- The metric should be evaluated on the same held-out dataset across all runs.

### Metrics to Track

At minimum, log per step:

```jsonl
{"step": 100, "reward": 0.45, "loss": 2.31, "lr": 1e-5, "grad_norm": 0.82}
```

The analysis script averages the **final N steps** (default 50) to compute the terminal metric value, smoothing over step-to-step noise.

### Reproducibility Checklist

- [ ] Same model checkpoint for all runs
- [ ] Same dataset / data ordering (seeded data loader)
- [ ] Same GPU hardware and driver version
- [ ] Same PyTorch / TRL / ROCm versions
- [ ] Fixed random seeds (Python, NumPy, PyTorch, CUDA/HIP)
- [ ] Deterministic mode enabled (`torch.use_deterministic_algorithms(True)`)
- [ ] Results logged to JSONL with step numbers

## References

- Cohen, J. (1988). *Statistical Power Analysis for the Behavioral Sciences* (2nd ed.).
- Melis, G., Dyer, C., & Blunsom, P. (2018). On the State of the Art of Evaluation in Neural Language Models. *ICLR*.
- Bouthillier, X., et al. (2021). Accounting for Variance in Machine Learning Benchmarks. *MLSys*.
