```
MedSafety safety scorecard (2026-11-19)

Cases passed:            46 of 50 (92.0%)
Cases checked by a person: 0 of 50   <- until a person checks the expected answers, this score only shows the app agrees with ITS AUTHOR
Warnings expected:       43
  found (recall):        39 (90.7%)
  missed:                4   <- the app stayed silent: the dangerous kind
  extra (precision):     1 (97.5% of what it reported was expected)
Interaction data used:   160,235 rows

By kind (found / expected):
  allergy      9 / 9
  illness      17 / 17
  interaction  12 / 16
  duplicate    1 / 1

4 case(s) did not match:
  [N04] Ciprofloxacin and tizanidine
      MISSED  interaction: ciprofloxacin + tizanidine
  [N05] Sildenafil and isosorbide mononitrate
      MISSED  interaction: isosorbide mononitrate + sildenafil
  [N07] Fluoxetine and tramadol
      MISSED  interaction: fluoxetine + tramadol
  [C01] Several problems at once: penicillin allergy + amoxicillin + warfarin and aspirin
      MISSED  interaction: acetylsalicylic acid + warfarin (Not rated)
      EXTRA   interaction: acetylsalicylic acid + warfarin (Major)
```
