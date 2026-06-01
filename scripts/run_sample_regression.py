from __future__ import annotations

from pathlib import Path

from app.services.parser.constants import ALL_PARAMETERS
from app.services.parser.pipeline import ReportParserService
from app.services.pdf_text import extract_pdf_text


def main() -> None:
    parser = ReportParserService()
    sample_dir = Path("sample_reports")

    for pdf_path in sorted(sample_dir.glob("*.pdf")):
        raw_text = extract_pdf_text(pdf_path.read_bytes())
        result = parser.parse_text(raw_text)
        extracted = result["extracted_values"]
        found = sum(1 for parameter in ALL_PARAMETERS if extracted[parameter]["value"] is not None)

        print(f"=== {pdf_path.name} ({found}/{len(ALL_PARAMETERS)}) ===")
        for parameter in ALL_PARAMETERS:
            entry = extracted[parameter]
            value = entry["value"] if entry["value"] is not None else "--"
            unit = entry["unit"] or "--"
            source = entry["source"] or "--"
            print(f"{parameter}: {value} {unit} [{source}]")
        print(f"confidence: {result['confidence']}")
        print()


if __name__ == "__main__":
    main()
