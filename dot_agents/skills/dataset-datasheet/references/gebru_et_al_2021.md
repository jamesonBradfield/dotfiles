# Gebru et al. 2021 — Datasheets for Datasets

## Citation

Timnit Gebru, Jamie Morgenstern, Brenda Vecchione, Jennifer Wortman Vaughan, Hanna Wallach, Hal Daumé III, and Kate Crawford. 2021. **Datasheets for Datasets**. *Communications of the ACM*, 64(12):86–92. doi:10.1145/3458723.

Originally presented as a position paper at the *Fifth Workshop on Fairness, Accountability, and Transparency in Machine Learning* (FAT/ML 2018) and later published as a NeurIPS invited contribution.

## BibTeX

```bibtex
@article{gebru2021datasheets,
  title     = {Datasheets for Datasets},
  author    = {Gebru, Timnit and Morgenstern, Jamie and Vecchione, Brenda
               and Vaughan, Jennifer Wortman and Wallach, Hanna
               and Daum{\'e} III, Hal and Crawford, Kate},
  journal   = {Communications of the ACM},
  volume    = {64},
  number    = {12},
  pages     = {86--92},
  year      = {2021},
  publisher = {ACM},
  doi       = {10.1145/3458723}
}
```

## Framework overview

The datasheet framework prescribes seven question categories that every dataset should document:

1. **Motivation** — Why the dataset exists, who created it, and who funded the work.
2. **Composition** — What the instances are, how many there are, what data types are present, what is missing or excluded, and whether the data is confidential.
3. **Collection Process** — How data was acquired, who collected it, over what timeframe, and whether consent / ethics review was obtained.
4. **Preprocessing / Cleaning / Labeling** — What transformations were applied, whether raw data was retained, and how labels were assigned.
5. **Uses** — What tasks the dataset is intended for, what it should *not* be used for, and what biases or unfairness risks exist.
6. **Distribution** — How the dataset will be shared, under what license, and whether there are access controls or export restrictions.
7. **Maintenance** — Who maintains the dataset, how updates are handled, how errors are reported, and whether it will eventually be deprecated.

The framework is designed to be filled out by dataset creators *at the time of creation* and updated with each significant release or change.
