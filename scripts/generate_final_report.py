"""
Writes the model card and the evaluation report for the live model.

Every number comes from a file in the repository. A missing file or value is an error: nothing is filled in.
"""
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from src.explainability.governance import GovernanceReportGenerator  # noqa: E402


def main() -> None:
    registry = json.loads((PROJECT_ROOT / "models/registry.json").read_text(encoding="utf-8"))
    folder = PROJECT_ROOT / registry["artifact_directory"]
    files = registry["artifacts"]

    def read(key: str) -> dict:
        return json.loads((folder / files[key]).read_text(encoding="utf-8"))

    benchmark = json.loads((PROJECT_ROOT / "reports/benchmark_metrics.json").read_text(encoding="utf-8"))
    target = PROJECT_ROOT / "reports/explainability/model_card.md"
    GovernanceReportGenerator.generate_model_card(
        registry["champion_model_version"], read("metadata"), read("threshold"), read("reference_priors"),
        len(read("feature_order")), benchmark, target,
    )
    print(f"Wrote {target.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
