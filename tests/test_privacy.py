from hooks.check_privacy import check_index, is_private


def test_private_exports_are_blocked_anywhere() -> None:
    for folder in (".archive/data", "docs/data", "docs/.archive/posts", "archive"):
        for name in (
            "runalyze-activities.csv",
            "runalyze-activities-2.csv",
            "running.json",
            "running.parquet",
            "ride.FIT",
            "run.gpx",
            "training.tcx",
            "backup.bundle",
        ):
            assert is_private(f"{folder}/{name}")
    assert is_private("docs/data/visualization.png")
    assert not is_private("docs/running.md")
    assert not is_private("docs/data/palettes.json")


def test_public_repository_has_no_activity_exports() -> None:
    check_index()
