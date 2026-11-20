---
dataset_name: "{{DATASET_NAME}}"
version: "{{VERSION}}"
date: "{{DATE}}"
creators: "{{CREATORS}}"
license: "{{LICENSE}}"
---

# Datasheet: {{DATASET_NAME}}

> Following the framework of [Gebru et al. (2021)](https://doi.org/10.1145/3458723), *Datasheets for Datasets*, Communications of the ACM 64(12):86–92.

## Motivation

**For what purpose was the dataset created?**
{{MOTIVATION_PURPOSE}}

**Who created the dataset and on behalf of which entity?**
{{MOTIVATION_CREATORS}}

**Who funded the creation of the dataset?**
{{MOTIVATION_FUNDING}}

**Any other comments?**
{{MOTIVATION_OTHER}}

## Composition

**What do the instances that comprise the dataset represent?**
{{COMPOSITION_INSTANCES}}

**How many instances are there in total?**
{{COMPOSITION_COUNT}}

**Does the dataset contain all possible instances or is it a sample?**
{{COMPOSITION_SAMPLING}}

**What data does each instance consist of?**
{{COMPOSITION_FIELDS}}

**Is there a label or target associated with each instance?**
{{COMPOSITION_LABELS}}

**Is any information missing from individual instances?**
{{COMPOSITION_MISSING}}

**Are relationships between individual instances made explicit?**
{{COMPOSITION_RELATIONSHIPS}}

**Are there recommended data splits?**
{{COMPOSITION_SPLITS}}

**Are there any errors, sources of noise, or redundancies in the dataset?**
{{COMPOSITION_ERRORS}}

**Is the dataset self-contained, or does it link to or otherwise rely on external resources?**
{{COMPOSITION_EXTERNAL}}

**Does the dataset contain data that might be considered confidential?**
{{COMPOSITION_CONFIDENTIAL}}

**Does the dataset contain data that, if viewed directly, might be offensive, insulting, threatening, or might otherwise cause anxiety?**
{{COMPOSITION_OFFENSIVE}}

**Does the dataset identify any subpopulations (e.g., by age, gender)?**
{{COMPOSITION_SUBPOPULATIONS}}

**Is it possible to identify individuals, either directly or indirectly, from the dataset?**
{{COMPOSITION_PII}}

**Any other comments?**
{{COMPOSITION_OTHER}}

## Collection Process

**How was the data associated with each instance acquired?**
{{COLLECTION_ACQUISITION}}

**What mechanisms or procedures were used to collect the data?**
{{COLLECTION_MECHANISMS}}

**If the dataset is a sample from a larger set, what was the sampling strategy?**
{{COLLECTION_SAMPLING_STRATEGY}}

**Who was involved in the data collection process and how were they compensated?**
{{COLLECTION_COLLECTORS}}

**Over what timeframe was the data collected?**
{{COLLECTION_TIMEFRAME}}

**Were any ethical review processes conducted?**
{{COLLECTION_ETHICS}}

**Did you collect the data from the individuals in question directly, or obtain it via third parties or other sources?**
{{COLLECTION_SOURCE}}

**Were the individuals in question notified about the data collection?**
{{COLLECTION_NOTIFICATION}}

**Did the individuals in question consent to the collection and use of their data?**
{{COLLECTION_CONSENT}}

**If consent was obtained, were the consenting individuals provided with a mechanism to revoke their consent in the future or for certain uses?**
{{COLLECTION_REVOCATION}}

**Has an analysis of the potential impact of the dataset and its use on data subjects been conducted?**
{{COLLECTION_IMPACT}}

**Any other comments?**
{{COLLECTION_OTHER}}

## Preprocessing / Cleaning / Labeling

**Was any preprocessing/cleaning/labeling of the data done?**
{{PREPROCESSING_DONE}}

**Was the "raw" data saved in addition to the preprocessed/cleaned/labeled data?**
{{PREPROCESSING_RAW}}

**Is the software that was used to preprocess/clean/label the data available?**
{{PREPROCESSING_SOFTWARE}}

**Any other comments?**
{{PREPROCESSING_OTHER}}

## Uses

**Has the dataset been used for any tasks already?**
{{USES_PRIOR}}

**Is there a repository that links to any or all papers or systems that use the dataset?**
{{USES_REPOSITORY}}

**What (other) tasks could the dataset be used for?**
{{USES_OTHER_TASKS}}

**Is there anything about the composition of the dataset or the way it was collected and preprocessed/cleaned/labeled that might impact future uses?**
{{USES_IMPACT}}

**Are there tasks for which the dataset should not be used?**
{{USES_NOT_FOR}}

**Any other comments?**
{{USES_OTHER}}

## Distribution

**Will the dataset be distributed to third parties outside of the entity on behalf of which the dataset was created?**
{{DISTRIBUTION_THIRD_PARTY}}

**How will the dataset be distributed?**
{{DISTRIBUTION_METHOD}}

**When will the dataset be distributed?**
{{DISTRIBUTION_TIMING}}

**Will the dataset be distributed under a copyright or other intellectual property (IP) license, and/or under applicable terms of use (ToU)?**
{{DISTRIBUTION_LICENSE}}

**Have any third parties imposed IP-based or other restrictions on the data associated with the instances?**
{{DISTRIBUTION_RESTRICTIONS}}

**Do any export controls or other regulatory restrictions apply to the dataset or to individual instances?**
{{DISTRIBUTION_EXPORT}}

**Any other comments?**
{{DISTRIBUTION_OTHER}}

## Maintenance

**Who will be supporting/hosting/maintaining the dataset?**
{{MAINTENANCE_MAINTAINER}}

**How can the owner/curator/manager of the dataset be contacted?**
{{MAINTENANCE_CONTACT}}

**Is there an erratum?**
{{MAINTENANCE_ERRATUM}}

**Will the dataset be updated (e.g., to correct labeling errors, add new instances, delete instances)?**
{{MAINTENANCE_UPDATES}}

**If the dataset relates to people, are there applicable limits on the retention of the data associated with the instances?**
{{MAINTENANCE_RETENTION}}

**Will older versions of the dataset continue to be supported/hosted/maintained?**
{{MAINTENANCE_VERSIONING}}

**If others want to extend/augment/build on/contribute to the dataset, is there a mechanism for them to do so?**
{{MAINTENANCE_CONTRIBUTIONS}}

**Any other comments?**
{{MAINTENANCE_OTHER}}

## Statistics Appendix

{{STATISTICS_APPENDIX}}

## Citation

If you use this datasheet or dataset, please cite:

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
