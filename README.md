# Legacy-to-Dataverse Migration

**Independent technical portfolio project | December 2026**  
Eduardo Bautista, PhD — Legacy to Graphs Consulting LLC

## Overview

This project demonstrates a controlled legacy data migration preparation and validation workflow for Microsoft Dynamics 365 and Dataverse. It uses reproducible synthetic CSV extracts representing six related business entities. The emphasis is on data quality, transformation, independent reconciliation and migration readiness rather than production deployment.

## Architecture

```text
Synthetic legacy CSV extracts
    -> Independent profiling and exception register
    -> Controlled cleansing and quarantine
    -> Source-to-target transformation
    -> Dataverse-oriented staging CSVs
    -> Independent field and financial reconciliation
    -> Planned authenticated Dataverse load (not executed)
```

## Results

| Entity | Validated staged records | Field comparisons | Mismatches |
|---|---:|---:|---:|
| Customer | 979 | 12,727 | 0 |
| Contact | 1,467 | 14,670 | 0 |
| Product | 490 | 5,390 | 0 |
| Sales order | 1,880 | 22,560 | 0 |
| Order detail | 2,819 | 33,828 | 0 |
| Payment | 527 | 4,743 | 0 |
| **Total** | **8,162** | **93,918** | **0** |

- 8,570 generated source records; 105 deliberately injected defects; 408 records excluded from the accepted dataset through cleansing and quarantine.
- Eleven independent financial controls reconciled with zero variance, including USD 7,200,140.78 in simulated sales orders, USD 2,597,491.26 in payments and USD 25,086,415.00 in customer credit limits.
- These results describe synthetic data and source-to-staging validation, not live Dataverse records.

## Reproduce the workflow

Python 3 is required (original development used Python 3.14). All eight scripts use the Python standard library. No Microsoft account, cloud subscription, credentials or third-party Python packages are needed for this offline workflow.

From a fresh repository checkout, open a terminal at the repository root and execute these commands in order. Use `python3` instead of `python` if required by your system.

```bash
python 06_ETL_Scripts/L2DV_003_Generate_Source_Data.py
python 06_ETL_Scripts/L2DV_004_Profile_Source_Data.py
python 06_ETL_Scripts/L2DV_009_Cleanse_Source_Data.py
python 06_ETL_Scripts/L2DV_010_Transform_Customer.py
python 06_ETL_Scripts/L2DV_011_Validate_Customer.py
python 06_ETL_Scripts/L2DV_012_Validate_Customer_Fields.py
python 06_ETL_Scripts/L2DV_013_Transform_Remaining_Entities.py
python 06_ETL_Scripts/L2DV_014_Validate_Remaining_Entities.py
```

The scripts create source data, profiling reports, cleansing outputs, staging files and independent validation reports in their expected relative directories. Existing run directories are protected against accidental overwrite; use a fresh checkout or explicitly specify new input/output paths for another run. Each script supports `--help`.

Key output reports:

- `03_Data_Profiling/Profiling_Run_001/Profiling_Summary.csv`
- `06_ETL_Scripts/Validation_Run_001/Customer_Independent_Controls.csv`
- `06_ETL_Scripts/Field_Validation_Run_001/Customer_Field_Controls.csv`
- `06_ETL_Scripts/Validation_Remaining_Run_001/Field_Validation_Summary.csv`
- `06_ETL_Scripts/Validation_Remaining_Run_001/Financial_Reconciliation.csv`

## Dataverse preparation and scope

The separate target configuration exercise included tables, relationships, custom fields, currency, units, a price list, and Web API metadata/reference-data verification. Staging-only pending lookup and status columns require resolution during a future authenticated load. Environment-specific configuration, identifiers and metadata are intentionally excluded from this public repository.

The offline pipeline has been independently rerun on Linux. Live transactional loading, application authentication, final status transitions and post-load reconciliation remain outside the completed scope. The scripts are a demonstration tailored to the fixed synthetic dataset and its expected control totals, not a general-purpose production migration engine.

## Skills demonstrated

Legacy data analysis, relational data modeling, Python ETL preparation, data profiling, exception management, referential integrity, source-to-target mapping, financial reconciliation, independent validation, Microsoft Dataverse and Dynamics 365 migration planning.
