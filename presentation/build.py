# /// script
# requires-python = ">=3.14"
# ///
import argparse
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DECKS = [HERE / "slides-pl.html", HERE / "slides-en.html"]


def build(page: Path, output: Path, chrome: str) -> None:
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            "--run-all-compositor-stages-before-draw",
            "--virtual-time-budget=40000",
            f"--print-to-pdf={output.resolve()}",
            page.resolve().as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    print(output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the slide decks to PDF with headless Chrome or Chromium.")
    parser.add_argument("pages", type=Path, nargs="*", help="HTML decks to render (default: both languages)")
    parser.add_argument("--chrome", default="google-chrome", help="browser binary, e.g. chromium")
    args = parser.parse_args()
    for page in args.pages or DECKS:
        build(page, page.with_suffix(".pdf"), args.chrome)


if __name__ == "__main__":
    main()
