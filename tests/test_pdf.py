from pathlib import Path

import pytest
from mkdocs.exceptions import PluginError

from hooks.pdf import find_chrome, pdf_name, print_pdf, serve


def test_pdf_name_is_optional() -> None:
    assert pdf_name({}) is None


def test_pdf_name_accepts_a_plain_file_name() -> None:
    assert pdf_name({"pdf": "Some_CV.pdf"}) == "Some_CV.pdf"


@pytest.mark.parametrize(
    "value", [True, "cv.html", "../cv.pdf", "sub/cv.pdf", "sub\\cv.pdf"]
)
def test_pdf_name_rejects_anything_else(value: object) -> None:
    with pytest.raises(PluginError):
        pdf_name({"pdf": value})


def test_chrome_path_from_environment_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHROME_PATH", "/opt/my/chrome")

    assert find_chrome() == "/opt/my/chrome"


def test_prints_a_served_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHROME_PATH", raising=False)
    chrome = find_chrome()
    if chrome is None:
        pytest.skip("Chrome not installed")
    site = tmp_path / "site"
    (site / "cv").mkdir(parents=True)
    (site / "cv" / "index.html").write_text(
        "<!doctype html><title>CV</title><h1>Hello PDF</h1>"
    )
    output = site / "cv" / "out.pdf"

    with serve(site) as base_url:
        print_pdf(chrome, base_url + "cv/", output)

    assert output.read_bytes().startswith(b"%PDF")
