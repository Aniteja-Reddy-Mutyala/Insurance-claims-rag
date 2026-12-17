# Real Kaggle data run (2026-12-17)

Downloaded with `scripts/download_data.py --dataset all` (kagglehub 1.0.3, token file in `~/.kaggle/access_token`, never read into output). Files land in `data/kaggle/` (gitignored).

| key | slug | files / rows |
|---|---|---|
| claims | leandrenash/enhanced-health-insurance-claims-dataset | enhanced_health_insurance_claims.csv: 4,500 rows |
| fraud | rohitrox/healthcare-provider-fraud-detection-analysis | Train_Inpatientdata 40,474; Train_Outpatientdata 517,737; Train_Beneficiarydata 138,556; Train 5,410; Test_Inpatientdata 9,551; Test_Outpatientdata 125,841; Test_Beneficiarydata 63,968; Test 1,353 |
| costs | mirichoi0218/insurance | insurance.csv: 1,338 rows (no claim ID, not ingestible as claims) |

Ingested (separate `DATA_DIR=data/kaggle_run`): all 4,500 enhanced claims plus the first 20,000 Train_Inpatientdata claims with DOB joined from Train_Beneficiarydata = 24,500 claims, 24,528 chunks, 0 blocked by the PHI guard, about 14 s total.

Retrieval eval on that store (same `evaluation.run_eval`, k=5, seed 0, 300 cases; the `para` kind is absent because these datasets have no denial reasons):
id 1.0, attrs 0.996, member 1.0, overall 0.9987. These queries are lexically easy; see the `para` weakness in RETRIEVAL_EVAL.md.

Caveats: the fraud files are Medicare-style with ICD-9 codes, no names/SSNs, and no status column (a positive reimbursement is mapped to `paid`). The enhanced dataset's codes are synthetic placeholders. Neither dataset carries real denial reasons.
