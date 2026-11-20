# Benchmark Reference

What each benchmark measures, expected metrics, and citation BibTeX for papers.

## Code Benchmarks

### HumanEval

**Measures**: Functional code generation from docstrings (164 Python problems).
**Metric**: `pass@1` (% of problems solved on first attempt).
**Few-shot**: 0-shot.

```bibtex
@article{chen2021evaluating,
  title={Evaluating Large Language Models Trained on Code},
  author={Chen, Mark and Tworek, Jerry and Jun, Heewoo and Yuan, Qiming and
          Pinto, Henrique Pond{\'e} de Oliveira and Kaplan, Jared and Edwards,
          Harri and Burda, Yuri and Joseph, Nicholas and Brockman, Greg and others},
  journal={arXiv preprint arXiv:2107.03374},
  year={2021}
}
```

### MBPP

**Measures**: Mostly Basic Python Programming — 974 crowd-sourced Python tasks.
**Metric**: `pass@1`.
**Few-shot**: 3-shot (standard) or 0-shot.

```bibtex
@article{austin2021program,
  title={Program Synthesis with Large Language Models},
  author={Austin, Jacob and Odena, Augustus and Nye, Maxwell and Bosma, Maarten
          and Michalewski, Henryk and Dohan, David and Jiang, Ellen and Cai,
          Carrie and Terry, Michael and Le, Quoc and Sutton, Charles},
  journal={arXiv preprint arXiv:2108.07732},
  year={2021}
}
```

### BigCodeBench

**Measures**: Complex, multi-function coding tasks with library usage.
**Metric**: `pass@1`.
**Few-shot**: 0-shot.

```bibtex
@article{zhuo2024bigcodebench,
  title={BigCodeBench: Benchmarking Code Generation with Diverse Function Calls
         and Complex Instructions},
  author={Zhuo, Terry Yue and Vu, Minh Chien and Chim, Jenny and Hu, Han and
          Yu, Wenhao and Widyasari, Ratnadira and Yusuf, Imam Nur Bani and
          Zhan, Haolan and He, Junda and Paul, Indraneil and others},
  journal={arXiv preprint arXiv:2406.15877},
  year={2024}
}
```

## Instruction Following

### IFEval

**Measures**: Instruction-following fidelity — whether the model obeys verifiable constraints (word count, format, inclusion/exclusion).
**Metrics**: `prompt_level_strict_acc`, `inst_level_strict_acc`.
**Few-shot**: 0-shot.

```bibtex
@article{zhou2023instruction,
  title={Instruction-Following Evaluation for Large Language Models},
  author={Zhou, Jeffrey and Lu, Tianjian and Mishra, Swaroop and Brahma, Siddhartha
          and Basu, Sujoy and Luan, Yi and Zhou, Denny and Hou, Le},
  journal={arXiv preprint arXiv:2311.07911},
  year={2023}
}
```

### MT-Bench

**Measures**: Multi-turn conversation quality, judged by a strong LLM (GPT-4).
**Metric**: Average score (1–10) across categories.
**Few-shot**: 0-shot, multi-turn.
**Note**: Requires a judge model API key; may not be available in all lm-eval versions.

```bibtex
@article{zheng2023judging,
  title={Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena},
  author={Zheng, Lianmin and Chiang, Wei-Lin and Sheng, Ying and Zhuang, Siyuan
          and Wu, Zhanghao and Zhuang, Yonghao and Lin, Zi and Li, Zhuohan and
          Li, Dacheng and Xing, Eric P and others},
  journal={Advances in Neural Information Processing Systems},
  volume={36},
  year={2023}
}
```

## Reasoning Benchmarks

### GSM8K

**Measures**: Grade-school math word problems (8.5K test).
**Metric**: `exact_match` (accuracy after extracting the numeric answer).
**Few-shot**: 5-shot chain-of-thought (standard) or 8-shot.

```bibtex
@article{cobbe2021training,
  title={Training Verifiers to Solve Math Word Problems},
  author={Cobbe, Karl and Kosaraju, Vineet and Bavarian, Mohammad and Chen, Mark
          and Jun, Heewoo and Kaiser, Lukasz and Plappert, Matthias and Tworek,
          Jerry and Hilton, Jacob and Nakano, Reiichiro and others},
  journal={arXiv preprint arXiv:2110.14168},
  year={2021}
}
```

### ARC-Challenge

**Measures**: Science exam questions (grade 3–9), challenge set of harder questions.
**Metric**: `acc_norm` (accuracy with normalized log-likelihood).
**Few-shot**: 25-shot (standard) or 0-shot.

```bibtex
@article{clark2018think,
  title={Think you have Solved Question Answering? Try ARC, the AI2 Reasoning Challenge},
  author={Clark, Peter and Cowhey, Isaac and Etzioni, Oren and Khot, Tushar and
          Sabharwal, Ashish and Schoenick, Carissa and Tafjord, Oyvind},
  journal={arXiv preprint arXiv:1803.05457},
  year={2018}
}
```

### HellaSwag

**Measures**: Commonsense natural language inference — sentence completion.
**Metric**: `acc_norm`.
**Few-shot**: 10-shot (standard) or 0-shot.

```bibtex
@article{zellers2019hellaswag,
  title={HellaSwag: Can a Machine Really Finish Your Sentence?},
  author={Zellers, Rowan and Holtzman, Ari and Bisk, Yonatan and Farhadi, Ali
          and Choi, Yejin},
  journal={arXiv preprint arXiv:1905.07830},
  year={2019}
}
```

### MMLU

**Measures**: Massive Multitask Language Understanding — 57 subjects from STEM, humanities, social sciences, and more.
**Metric**: `acc` (accuracy).
**Few-shot**: 5-shot (standard).

```bibtex
@article{hendrycks2021measuring,
  title={Measuring Massive Multitask Language Understanding},
  author={Hendrycks, Dan and Burns, Collin and Basart, Steven and Zou, Andy and
          Mazeika, Mantas and Song, Dawn and Steinhardt, Jacob},
  journal={arXiv preprint arXiv:2009.03300},
  year={2021}
}
```

## Agentic Benchmarks

### BFCL (Berkeley Function Calling Leaderboard)

**Measures**: Function/tool calling accuracy — whether the model produces correct function calls with proper arguments.
**Metric**: Overall accuracy.
**Few-shot**: 0-shot.
**Note**: May require a separate installation or custom task definition.

```bibtex
@article{yan2024berkeley,
  title={Berkeley Function Calling Leaderboard},
  author={Yan, Fanjia and Mao, Huanzhi and Ji, Charlie and Wang, Tianjun and
          Kanber, Shishir G and Gonzalez, Joseph E and Stoica, Ion and others},
  journal={arXiv preprint arXiv:2402.15671},
  year={2024}
}
```

## Quick Reference Table

| Benchmark | Domain | Primary Metric | Standard Few-shot | lm-eval Task Name |
|-----------|--------|---------------|-------------------|-------------------|
| HumanEval | Code | pass@1 | 0 | `humaneval` |
| MBPP | Code | pass@1 | 3 | `mbpp` |
| BigCodeBench | Code | pass@1 | 0 | `bigcodebench` |
| IFEval | Instruction | strict_acc | 0 | `ifeval` |
| MT-Bench | Instruction | avg_score | 0 | `mt_bench` |
| GSM8K | Math | exact_match | 5 | `gsm8k` |
| ARC-Challenge | Reasoning | acc_norm | 25 | `arc_challenge` |
| HellaSwag | Reasoning | acc_norm | 10 | `hellaswag` |
| MMLU | Knowledge | acc | 5 | `mmlu` |
| BFCL | Agentic | accuracy | 0 | `bfcl` |
