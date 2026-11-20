# Source Documents

This folder is where source documents for the project are stored locally.

Some of these documents are confidential. Due to confidentiality requirements, the documents themselves are not included in this public repository.

## Folder structure

Documents are grouped first by RSRS step, then by ISO 3166-1 alpha-2 country code.

```
!source_documents/
  countries.csv
  step_2_school_infra_policy/
    BJ/
    GN/
    ML/
    NE/
  step_3_construction_environment/
    BJ/
    GN/
    ML/
    NE/
  step_4_financial_environment/
    BJ/
    GN/
    ML/
    NE/
```

`countries.csv` maps those codes to names. `BJ` is Benin, `GN` is Guinea, `ML` is Mali, and `NE` is Niger.

## Adding documents

Place your source files (`.pdf`, `.docx`, `.xlsx`) in the matching step and country folder.

## Adding a new country

1. Add a row to `countries.csv` with the alpha-2 code and full name.
2. Create a folder named with that code under each step that has files for the country.

Document contents are gitignored. Git tracks `countries.csv`, this README, and `.gitkeep` files in each country folder.
