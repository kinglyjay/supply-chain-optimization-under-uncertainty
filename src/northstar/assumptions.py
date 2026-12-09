"""Render the assumption register to docs/assumptions.md."""
import json
from collections import Counter
from pathlib import Path


def load_register(root):
    with open(Path(root) / "config" / "assumption_register.json", encoding="utf-8") as handle:
        return json.load(handle)


def all_rows(register):
    return [(group["name"], row) for group in register["groups"] for row in group["rows"]]


FINDINGS = """## Findings to carry into the report

**1. The 1.25 growth ratio is imposed, not an M5 finding (D10).** Real fits are 1.087 and 1.091. Before SNAP was added they were 0.96 and 1.08.

**2. Limiting plant cost gaps doesn't guarantee changeovers (R1).** In the base plan both plants make both families on most days, and Layer 4b confirms it once changeovers cost 10 case prices (R9): 32 changeovers, 2.8% above the LP. Under the earlier, dearer R9 rule, the plan dedicated each plant to one family instead.

**3. The forecast still runs low on the holdout (D7).** Food is 5.3% low and Household 2.5% low. The cause isn't established, and the forecast wasn't tuned further, because that would invalidate the out-of-sample test.

**4. The published holding range is unrealistic at this scale (R2).** It's about 3-16% of price per day. The realistic preset shows the effect.

**5. Effective tightness differs from nominal C (R4).** C falls to 1.38, 1.61 and 1.84 against the forecast. Changeover time would tighten it further.

**6. Backtest spikes at h = 4, 11 and 18 are weekday effects, not horizon effects.** All origins fall on one weekday. The cause hasn't been investigated.

**7. The LP understates cost.** It has no setups, workers or whole trucks, and it assumes full trucks and free in-transit holding.

**8. The capacity bottleneck depends on assumptions (I4, I5, R2).** Layer 2 shows capacity is priced only on days 18-19, and those prices disappear without the ending-stock rule. Under the realistic-cost preset, they fall from a sum of 800 to 11 CU per line hour.

**9. The fill-rate constraint doesn't bind because of the cost data (R1, S2).** Unit costs from the published range are only 4-20% of real M5 prices, so serving always beats losing a sale. See `fill_rate_diagnostic.md`.
"""


def render_markdown(register):
    rows = all_rows(register)
    counts = Counter(row["level"] for _, row in rows)
    lines = [
        "# Assumption register",
        "",
        "Every assumption in the project, why it was chosen, and how it was validated. Generated from `config/assumption_register.json`, which also feeds the Excel workbook, so edit that file and run `run_excel.py`.",
        "",
        "**Validation means different things here, so each row has an evidence level. Most assumptions can't be validated against real-world data, because NorthStar is fictional.** A passing check at level D shows a value is applied correctly, not that it's realistic.",
        "",
        "| Level | Meaning | Assumptions |",
        "|---|---|---:|",
    ]
    lines += [f"| {level} | {meaning} | {counts.get(level, 0)} |" for level, meaning in register["levels"].items()]
    lines += ["", f"**Total: {len(rows)} assumptions.** Values can be changed in `config/data_config.json`, then re-run the pipeline.", ""]
    for group in register["groups"]:
        lines += [f"## {group['name']}", "", "| ID | Assumption | Source and status | Why | Validation | Level | Effect |", "|---|---|---|---|---|---|---|"]
        for r in group["rows"]:
            lines.append(f"| {r['id']} | {r['assumption']} | {r['class']}; **{r['status']}** | {r['why']} | {r['validation']} | {r['level']} | {r['impact']} |")
        lines.append("")
    lines += [FINDINGS, "## Sources", "", "Secondary sources are marked. Published details are in `references.md`.", ""]
    lines += [f"- [{s['name']}]({s['url']})" for s in register["sources"]]
    return "\n".join(lines) + "\n"


def write_markdown(root):
    register = load_register(root)
    path = Path(root) / "docs" / "assumptions.md"
    path.write_text(render_markdown(register), encoding="utf-8", newline="\n")
    return register
