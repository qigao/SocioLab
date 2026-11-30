"""Private JSON entry point that isolates NDlib's process-global RNG."""

import json
import sys

from .dataset import NetworkDataset
from .diffusion import _run_threshold


def main() -> None:
    request = json.load(sys.stdin)
    dataset=NetworkDataset.from_mapping(request["dataset"])
    results=[_run_threshold(dataset,seeds=tuple(case["seeds"]),threshold=case["threshold"],
        steps=request["steps"],random_seed=request["random_seed"]) for case in request["cases"]]
    print(json.dumps(results,allow_nan=False))


if __name__ == "__main__":
    main()
