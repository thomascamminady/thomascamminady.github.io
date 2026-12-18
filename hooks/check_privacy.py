"""Reject private activity exports, including files added with git add -f."""

import subprocess
from pathlib import PurePosixPath


def is_private(path: str) -> bool:
    file = PurePosixPath(path.lower())
    return (
        file.match("runalyze-activities*.csv*")
        or file.name in {"running.json", "running.parquet"}
        or file.match("data/visualization.png")
        or file.suffix in {".fit", ".tcx", ".gpx", ".bundle"}
    )


def check_index() -> None:
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode(
        "utf-8", errors="surrogateescape"
    )
    if any(is_private(path) for path in paths.split("\0") if path):
        raise SystemExit("Remove private activity data and backups from the index.")

    # Also detect a renamed export by its CSV headers. Never print data rows.
    header = ",".join(("pulseAvg", "pulseMax", "recoveryHr"))
    result = subprocess.run(
        ["git", "grep", "--cached", "-qiF", header, "--", "."]
    )
    if result.returncode == 0:
        raise SystemExit("An indexed file contains private activity export columns.")
    if result.returncode != 1:
        result.check_returncode()


if __name__ == "__main__":
    check_index()
