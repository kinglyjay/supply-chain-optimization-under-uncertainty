"""Build the Excel model and the assumption document from the current LP solution.

Run from the project root:  .venv\\Scripts\\python.exe run_excel.py
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar import assumptions, excel_model  # noqa: E402
from northstar.data import generate  # noqa: E402
from northstar.lp import data as lp_data, model, results, solver  # noqa: E402


def main():
    config = generate.load_config(ROOT)
    register = assumptions.write_markdown(ROOT)

    inst = lp_data.load_instance(ROOT, config)
    m = model.build_model(inst)
    report = solver.solve(m)
    if not report.is_optimal:
        raise SystemExit(f"LP did not solve: {report.status}")
    sol = results.extract(m, inst, report)

    comparison = pd.read_csv(ROOT / config["lp"]["results_dir"] / "case_comparison.csv")
    path = ROOT / "excel" / "NorthStar_LP_Model.xlsx"
    info = excel_model.build_workbook(ROOT, inst, sol, register, comparison, path)
    info["objective"] = sol.objective
    (ROOT / "excel" / "build_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Assumptions: {len(assumptions.all_rows(register))}. Workbook: {path}. Active variables: {info['variables']}. Objective: {sol.objective:,.2f}")


if __name__ == "__main__":
    main()
