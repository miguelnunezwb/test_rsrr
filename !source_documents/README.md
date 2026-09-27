# Source Documents

This folder is where source documents for the project are stored locally.

Some of these documents are confidential. Due to confidentiality requirements, the documents themselves are not included in this public repository.

## Folder structure

Documents are organised by **ISO 3166-1 alpha-2 country code**:

```
!source_documents/
  countries.csv       ← country code → name mapping (committed)
  manifest.csv        ← document sync manifest, auto-generated (committed)
  BF/                 ← Burkina Faso
  GN/                 ← Guinea
  ML/                 ← Mali
  NE/                 ← Niger
```

## Adding documents

Place your source files (`.pdf`, `.docx`, `.xlsx`) in the appropriate country subfolder. Then run `02_load_local_documents` to update the manifest and sync to the Databricks volume.

## Adding a new country

1. Add a row to `countries.csv` with the alpha-2 code and full name.
2. Create the subfolder (e.g. `SN/`) and add an empty `.gitkeep` so git tracks it.
3. Run `02_load_local_documents` — it will validate the new code and create the matching volume subfolder automatically.

Document contents are gitignored; only `countries.csv`, `manifest.csv`, the subfolder names, and `.gitkeep` files are tracked in this repo.
