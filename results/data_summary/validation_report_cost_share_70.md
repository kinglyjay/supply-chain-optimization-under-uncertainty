# Dataset validation report

**398 of 398 checks passed; 0 failed.**

| Check group | Passed | Failed |
|---|---:|---:|
| Files and columns | 26 | 0 |
| Missing values | 96 | 0 |
| Data types | 97 | 0 |
| Duplicate keys | 13 | 0 |
| Foreign keys | 22 | 0 |
| Node relationships | 13 | 0 |
| Lead times | 4 | 0 |
| Negative values | 68 | 0 |
| Scenario probabilities | 5 | 0 |
| 21-day horizon | 5 | 0 |
| Disruptions | 4 | 0 |
| Demand consistency | 12 | 0 |
| Parameter rules | 16 | 0 |
| Approved values | 7 | 0 |
| Capacity sizing | 10 | 0 |

## Key values reported by checks

| Check | Value |
|---|---|
| 2 plants, 2 DCs and 5 markets | (2, 2, 5) |
| 2 product families | 2 |
| demand only at markets | [] |
| scenario demand only at markets | [] |
| market_params only at markets | [] |
| production only at plants | [] |
| changeovers only at plants | [] |
| labor only at plants | [] |
| outages only at plants | [] |
| lanes run plant to DC or DC to market | [] |
| all plant-DC and DC-market lanes exist | 14 lanes |
| all lead times are 1 or 2 days | [1, 2] |
| both 1-day and 2-day lanes exist | {1: 7, 2: 7} |
| distances match the coordinates | largest gap 0.0049 miles |
| probabilities sum to 1 | sum = 1.000000000000 |
| total disruption probability is at most 1 | 0.2000 |
| demand_cases = m5_units / constant | largest gap 3.33e-07 |
| history panel is complete | [1941] |
| scenario panel is complete (210 rows each) | [210] |
| forecast is equal across scenarios | max distinct 1 |
| sigma(21) / sigma(1) meets the configured minimum | lowest ratio 1.250 |
| scenario spread is larger late than early | days 1-7 0.1004, days 15-21 0.1126 |
| scenario means are consistent with forecasts (|z| < 4) | largest |z| 2.39 |
| forecast mean is within 15% of the last 28 days | range 1.000-1.046 |
| line hours fit within open shifts | {'P1': 17.42, 'P2': 19.16} |
| fleet covers mean truck-day need | fleet 18, mean need 14.9 |
| markets open with their day 1 forecast | largest gap 0.00e+00 |
| tightest case still covers mean forecast load | {'P1': 1.383, 'P2': 1.383} |
| each family can still be served at a profit by its cheapest route | cheapest landed {'F1': 23.6, 'F2': 34.43}, lowest penalty {'F1': 30.7, 'F2': 42.66}; worst landed 42.90 |
