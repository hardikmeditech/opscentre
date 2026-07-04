"""CSV import & template generation for any module."""
import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List

from modules_schema import MODULES


def build_template_csv(module_key: str) -> str:
    """Generate a downloadable template CSV with headers for a module."""
    schema = MODULES[module_key]
    fields = [f for f in schema["fields"] if f["type"] != "attachments"]
    headers = [f["label"] for f in fields]

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)

    # Add one hint row as a comment
    hints = []
    for f in fields:
        if f["type"] == "date":
            hints.append("YYYY-MM-DD")
        elif f["type"] in ("select", "status") and f.get("options"):
            hints.append(" | ".join(f["options"]))
        elif f["type"] == "number":
            hints.append("number")
        elif f["type"] == "currency":
            hints.append("amount (INR)")
        else:
            hints.append("")
    writer.writerow(hints)
    return output.getvalue()


def parse_csv_upload(module_key: str, csv_bytes: bytes) -> Dict[str, Any]:
    """Parse a CSV upload and return list of validated records (as data dicts).

    Returns: {records: [...], errors: [...], skipped: int}
    """
    schema = MODULES[module_key]
    fields = [f for f in schema["fields"] if f["type"] != "attachments"]
    label_to_field = {f["label"]: f for f in fields}
    key_to_field = {f["key"]: f for f in fields}

    text = csv_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    records: List[Dict[str, Any]] = []
    errors: List[str] = []
    skipped = 0

    # Map CSV headers to field keys (accept either label OR key)
    header_map = {}
    for h in reader.fieldnames or []:
        h_stripped = h.strip()
        if h_stripped in label_to_field:
            header_map[h] = label_to_field[h_stripped]["key"]
        elif h_stripped in key_to_field:
            header_map[h] = h_stripped
        # else: ignored

    if not header_map:
        return {"records": [], "errors": ["No matching column headers found. Download the template to see expected columns."], "skipped": 0}

    for idx, row in enumerate(reader, start=2):  # start=2 because of 1-based + header
        # Skip hint row (all values look like hints or empty)
        if idx == 2 and all(
            (not v) or "YYYY" in (v or "") or "|" in (v or "") or (v or "").lower() in ("number", "amount (inr)")
            for v in row.values()
        ):
            skipped += 1
            continue

        data: Dict[str, Any] = {}
        row_ok = True
        for csv_h, val in row.items():
            if csv_h not in header_map:
                continue
            key = header_map[csv_h]
            f = key_to_field[key]
            v = (val or "").strip()
            if v == "":
                continue
            try:
                if f["type"] in ("number", "currency"):
                    data[key] = float(v) if "." in v else int(float(v))
                else:
                    data[key] = v
            except Exception:
                errors.append(f"Row {idx}: cannot parse '{v}' for field '{f['label']}'")
                row_ok = False

        # Required fields
        for f in fields:
            if f.get("required") and not data.get(f["key"]):
                errors.append(f"Row {idx}: missing required field '{f['label']}'")
                row_ok = False
                break

        if row_ok and data:
            records.append(data)
        elif not data:
            skipped += 1

    return {"records": records, "errors": errors, "skipped": skipped}
