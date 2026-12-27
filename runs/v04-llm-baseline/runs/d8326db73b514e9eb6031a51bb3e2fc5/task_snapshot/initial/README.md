# Ecological workflow repair: portal-1977-1985

Repair src/clean.py and src/model.py, run pipeline.py, and deliver output/.
Read config.json, both data tables and the supplied source files.
Join taxa using the observation group_column; select the declared years and taxa.
Drop rows missing x/y or with nonpositive/nonfinite measurements; do not fill with zero.
Both predictors are millimetres and mass is already grams: do not divide mass by 1000.
Fit an OLS line WITH an intercept separately for each taxon with >=3 rows and variable x.
Acceptable FIT_MODE: ols or the equivalent centered representation.
Submit cleaned.csv (record_id,group,x_mm,y_g), quality.json, model.json, metrics.json, predictions.csv (three min/mid/max x predictions per fitted group), and submitted_src/.
The four repairable constants are JOIN_KEY, MASS_DIVISOR, DROP_MISSING and FIT_MODE.
The tool runner validates the remaining executable AST before actually running Python.
This bounded repair task does not measure unrestricted software synthesis.
Keep data/config unchanged; do not access host files or evaluation material.
