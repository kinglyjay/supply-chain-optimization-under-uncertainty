"""Run the NorthStar data pipeline from the project root.

    python run_data_pipeline.py all        generate, validate and report
    python run_data_pipeline.py generate   build the 13 CSV files
    python run_data_pipeline.py validate   check the existing CSV files
    python run_data_pipeline.py report     rebuild statistics, figures and dictionary

Exits with status 1 if any validation check fails.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from northstar.data import generate, report, validate  # noqa: E402


def step_generate(config):
    print("Generating tables from M5...")
    tables, extras = generate.build_tables(config, ROOT / config["paths"]["m5_zip"])
    manifest = generate.write_tables(tables, extras, config, ROOT / config["paths"]["final_dir"], ROOT / config["paths"]["metadata_dir"], ROOT / config["paths"]["sensitivity_dir"])
    for name, info in manifest["files"].items():
        print(f"  {name:26s} {info['rows']:>7,} rows")
    print(f"  plus {len(manifest['preset_files'])} sensitivity preset files")


def step_validate(config):
    final, sensitivity = ROOT / config["paths"]["final_dir"], ROOT / config["paths"]["sensitivity_dir"]
    summary = ROOT / config["paths"]["summary_dir"]
    all_passed = True
    cases = [
        (validate.BASE, validate.load_tables(final), ROOT / config["paths"]["m5_zip"], summary / "validation_report.md"),
    ]
    for preset in config["sensitivity_presets"]:
        cases.append((preset, validate.load_preset(final, sensitivity, preset), None, summary / f"validation_report_{preset}.md"))
    for profile, tables, zip_path, report_path in cases:
        results = validate.run_all(tables, config, zip_path, profile)
        validate.write_report(results, report_path)
        failed = [r for r in results if not r.passed]
        print(f"Validation [{profile}]: {len(results) - len(failed)} of {len(results)} checks passed, {len(failed)} failed.")
        for r in failed:
            print(f"  FAIL [{r.group}] {r.name}: {r.detail}")
        all_passed = all_passed and not failed
    return all_passed


def step_report(config):
    tables = validate.load_tables(ROOT / config["paths"]["final_dir"])
    metadata = ROOT / config["paths"]["metadata_dir"]
    with open(metadata / "generation_manifest.json", encoding="utf-8") as handle:
        manifest = json.load(handle)
    curves = pd.read_csv(metadata / "forecast_error_curves.csv")
    dow = pd.read_csv(metadata / "dow_indices.csv")
    uplifts = pd.read_csv(metadata / "snap_uplifts.csv")
    presets = {p: validate.load_tables(ROOT / config["paths"]["sensitivity_dir"] / p) for p in config["sensitivity_presets"]}
    report.build_all(tables, manifest, config, curves, dow, uplifts, presets, ROOT / config["paths"]["summary_dir"], ROOT / config["paths"]["docs_dir"])
    print("Report written.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["all", "generate", "validate", "report"])
    args = parser.parse_args()
    config = generate.load_config(ROOT)
    passed = True
    if args.step in ("all", "generate"):
        step_generate(config)
    if args.step in ("all", "validate"):
        passed = step_validate(config)
    if args.step in ("all", "report"):
        step_report(config)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
