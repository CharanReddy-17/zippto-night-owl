"""Single-command end-to-end reproduction script for Zippto Night Owl.

Usage:
    python src/run_all.py
"""
import subprocess
import sys

STEPS = [
    ("Phase 1: Clean raw data (DuckDB) & DATA_QUALITY.md", [sys.executable, "src/clean_data.py"]),
    ("Phase 2: Generate 12 answers & unit economics (DuckDB)", [sys.executable, "src/generate_answers.py"]),
    ("Phase 2: Verify all 12 answers independently (pandas)", [sys.executable, "src/verify_pandas.py"]),
    ("Phase 3: Experiment, CUPED, bootstrap & novelty analysis", [sys.executable, "src/experiment.py"]),
    ("Phase 4: Differentiators (OOS Keep/Fix/Close, Habit, Thresholds)", [sys.executable, "src/differentiators.py"]),
    ("Phase 5: Build compact dashboard assets in data/app/", [sys.executable, "src/build_app_assets.py"]),
    ("Phase 6: Generate 1-page CFO_MEMO.pdf", [sys.executable, "src/generate_memo_pdf.py"]),
]


def main():
    for label, cmd in STEPS:
        print(f"\n>>> {label} ...")
        res = subprocess.run(cmd)
        if res.returncode != 0:
            print(f"FAILED at: {label}")
            sys.exit(res.returncode)
    print("\nALL STEPS COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
