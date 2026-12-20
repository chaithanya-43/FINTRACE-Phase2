"""Run with a local Phase 2 app. This creates synthetic test cases."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from io import BytesIO
import json
from math import ceil
from pathlib import Path
import random
from statistics import median

import httpx
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader


PRODUCTS = {
    "upi": ("UPI", "UPI provider", "UPI fraud", "UTR"),
    "card": ("CARD", "card issuer", "card fraud", "RRN"),
    "loan_app": ("LOAN APP", "loan-app payment", "fraudulent loan app", "Reference number"),
    "investment": ("INVESTMENT", "Stop further payments", "investment scam", "Reference ID"),
}
FORMATS = (("png", "image/png"), ("jpg", "image/jpeg"), ("pdf", "application/pdf"))
FIELDS = ("utr", "amount", "document_id")
SCENARIOS = {
    "upi": "The caller claimed to be from payment support.",
    "card": "The statement showed a charge from an unfamiliar merchant.",
    "loan_app": "An app called Demo Lender contacted me about an advance fee.",
    "investment": "A group called Demo Returns contacted me about an investment.",
}


def font(size, family):
    try:
        return ImageFont.truetype(family, size)
    except OSError:
        return ImageFont.load_default(size=size)


def sample_receipt(product, index, random_source):
    """Freeze the fixture formats and expected fields before running OCR."""
    label, _, _, reference_label = PRODUCTS[product]
    extension, media = FORMATS[(index - 1) % len(FORMATS)]
    amount = Decimal(random_source.randint(10100, 9999999)) / 100
    reference = str(random_source.randint(100000000000, 999999999999))
    identifier = f"{random_source.choice(('TXN', 'DOC', 'REC'))}-{random_source.randint(110001, 999998)}"
    answers = {"utr": reference, "amount": f"{amount:.2f}", "document_id": identifier}
    heading = ["Payment confirmation", "Transaction record", "Receipt copy"][index % 3]
    sample_amount = f"{amount:,.2f}"
    currency = ["INR", "Rs.", "₹"][index % 3]
    rows = [
        f"{reference_label}: {reference}",
        f"{['Total amount', 'Amount paid', 'Amount'][index % 3]}: {currency} {sample_amount}",
        f"{['Receipt ID', 'Transaction ID', 'Payment ID'][index % 3]}: {identifier}",
    ]
    if index % 2 == 0:
        rows = [rows[1], rows[2], rows[0]]
    background = ["#fffefa", "#edf2f6", "#f2f3e9"][index % 3]
    family = ["arial.ttf", "consola.ttf", "calibri.ttf"][index % 3]
    size = [23, 26, 28][index % 3]
    image = Image.new("RGB", (740 + index * 35, 390), background)
    draw = ImageDraw.Draw(image)
    draw.text((38, 27), f"{label} | {heading}", font=font(size + 8, family), fill="#143b39")
    draw.text((38, 79), "SYNTHETIC FIXTURE   /   18 DEC 2026", font=font(20, family), fill="#435452")
    draw.line((38, 118, image.width - 38, 118), fill="#8ba3a1", width=2)
    for line, text in enumerate(rows):
        draw.text((40, 142 + line * 47), text, fill="#132827", font=font(size, family))
    draw.text((38, 326), "For local test use only", font=font(19, family), fill="#435452")
    if index in (2, 5):
        image = image.rotate(1.4 if index == 2 else -1.4, resample=Image.Resampling.BICUBIC, fillcolor=background)
    buffer = BytesIO()
    if extension == "pdf":
        image.save(buffer, "PDF", resolution=120)
    elif extension == "jpg":
        image.save(buffer, "JPEG", quality=57)
    else:
        image.save(buffer, "PNG")
    name = f"{product}-sample-{index:02d}.{extension}"
    return name, media, buffer.getvalue(), answers


def ok(response):
    response.raise_for_status()
    return response


def incident(fraud_type, outcome):
    outcome_detail = {
        "approved": "I approved the payment after being misled.",
        "unrecognized": "I noticed a payment I had not authorized.",
        "no_loss": "I received a suspicious message and lost no money.",
    }[outcome]
    return {
        "fraud_type": fraud_type,
        "outcome": outcome,
        "amount": None if outcome == "no_loss" else "2500.00",
        "utr": "",
        "description": f"Synthetic case. {SCENARIOS[fraud_type]} {outcome_detail}",
    }


def write_dataset(directory, seed):
    files_dir = directory / "evidence"
    files_dir.mkdir(parents=True, exist_ok=True)
    source = random.Random(seed)
    manifest = []
    for product in PRODUCTS:
        for index in range(1, 7):
            name, media, data, expected = sample_receipt(product, index, source)
            relative_path = f"evidence/{name}"
            (directory / relative_path).write_bytes(data)
            manifest.append({
                "file": relative_path, "fraud_type": product, "media_type": media,
                "sha256": hashlib.sha256(data).hexdigest(), "expected": expected,
            })
    with (directory / "ocr-labels.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=("file", "fraud_type", "media_type", "sha256", *FIELDS))
        writer.writeheader()
        for entry in manifest:
            writer.writerow({k: v for k, v in entry.items() if k != "expected"} | entry["expected"])
    cases = [incident(product, outcome) for product in PRODUCTS
             for outcome in ("approved", "unrecognized", "no_loss")]
    (directory / "incidents.json").write_text(json.dumps(cases, indent=2), encoding="utf-8")
    (directory / "README.txt").write_text(
        f"FINTRACE R1 and R2 synthetic dataset. Seed {seed}.\n"
        "12 fictional incident payloads and 24 labeled evidence files.\n"
        "OCR labels are stored in ocr-labels.csv. Each file has a reference, an INR amount, and a document ID.\n"
        "The benchmark scores exact field matches. These fixtures approximate several layouts and formats "
        "and contain no real customer or transaction data.\n",
        encoding="utf-8",
    )
    return manifest


def verify_guidance(client):
    cases = {}
    first_actions = set()
    for fraud_type, (_, action, subject, _) in PRODUCTS.items():
        for outcome in ("approved", "unrecognized", "no_loss"):
            payload = incident(fraud_type, outcome)
            case = ok(client.post("/cases", json=payload)).json()
            assert case["incident"]["fraud_type"] == fraud_type
            assert case["steps"][0]["target"] == "Do now"
            cybercrime = next(step for step in case["steps"] if step["id"] == "cybercrime")
            assert cybercrime["target"] == "Do now"
            assert ("1930" in cybercrime["detail"]) == (outcome != "no_loss")
            assert all(step["due_at"] for step in case["steps"])
            assert "Within 2 hours" in [step["target"] for step in case["steps"]]
            assert subject in case["draft"]
            assert "Not provided" in case["draft"]
            assert payload["description"] in case["draft"]
            if outcome == "approved":
                assert action in case["steps"][0]["title"]
                first_actions.add(case["steps"][0]["title"])
                cases[fraud_type] = case
            elif outcome == "no_loss":
                assert case["steps"][0]["id"] == "secure"
    assert len(first_actions) == len(PRODUCTS)
    assert client.post("/cases", json={
        "fraud_type": "unknown", "outcome": "approved", "description": "Synthetic report for validation.",
    }).status_code == 422
    print("R1: passed all four fraud categories and all three outcomes per category.", flush=True)
    return cases


def verify_pdf(client, case_path, headers, saved_files, output_dir):
    assert client.get(f"{case_path}/evidence-index.pdf").status_code == 401
    response = ok(client.get(f"{case_path}/evidence-index.pdf", headers=headers))
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF-")
    pages = PdfReader(BytesIO(response.content)).pages
    assert len(pages) >= 2
    text = "\n".join(page.extract_text() for page in pages)
    for metadata in saved_files:
        stamp = datetime.fromisoformat(metadata["uploaded_at"]).astimezone(timezone.utc).isoformat(timespec="seconds")
        for value in (metadata["name"], metadata["sha256"], stamp):
            assert value in text, f"Missing PDF value: {value}"
    output = output_dir / "mc2-evidence-index.pdf"
    output.write_bytes(response.content)
    print(f"R2 PDF: verified {len(saved_files)} file rows, all timestamps and all hashes on {len(pages)} pages.", flush=True)
    return len(pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5181/api")
    parser.add_argument("--output-dir", type=Path, default=Path(".local"))
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--dataset-only", action="store_true", help="Generate files without contacting the app.")
    parser.add_argument("--benchmark-summary", type=Path, help="Publish aggregate OCR metrics to the specified JSON file.")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    dataset = args.output_dir / "synthetic-dataset"
    manifest = write_dataset(dataset, args.seed)
    if args.dataset_only:
        print(f"Generated {len(manifest)} evidence files and 12 fictional incidents in {dataset}")
        return
    scores = Counter()
    mismatches = []
    samples = []
    saved_files = []
    timings = []
    with httpx.Client(base_url=args.base_url, timeout=60, trust_env=False) as client:
        cases = verify_guidance(client)
        case = cases["upi"]
        case_path = f"/cases/{case['id']}"
        headers = {"Authorization": f"Bearer {case['access_token']}"}
        for name, data, content_type, status in (
            ("invalid.png", b"plain text", "image/png", 415),
            ("oversized.png", b"\x89PNG\r\n\x1a\n" + bytes(5 * 1024 * 1024), "image/png", 413),
        ):
            rejected = client.post(f"{case_path}/evidence", headers=headers, files={"file": (name, data, content_type)})
            assert rejected.status_code == status, rejected.status_code
        for entry in manifest:
            file = dataset / entry["file"]
            name, media, data, expected = file.name, entry["media_type"], file.read_bytes(), entry["expected"]
            result = ok(client.post(
                f"{case_path}/evidence", headers=headers, files={"file": (name, data, media)}
            )).json()
            assert result["incident"]["utr"] == "", "OCR must not modify an unconfirmed case."
            metadata = next(item for item in result["evidence"] if item["name"] == name)
            assert metadata["sha256"] == entry["sha256"]
            downloaded = ok(client.get(f"{case_path}/evidence/{metadata['id']}", headers=headers))
            assert downloaded.content == data
            assert client.get(f"{case_path}/evidence/{metadata['id']}").status_code == 401
            saved_files.append(metadata)
            scan = metadata.get("ocr") or {}
            observed = scan.get("fields", {})
            elapsed = scan.get("elapsed_ms")
            if scan.get("status") == "complete" and isinstance(elapsed, int):
                timings.append(elapsed)
            samples.append({"file": name, "type": media, "expected": expected, "actual": observed, "elapsed_ms": elapsed})
            for field in FIELDS:
                if observed.get(field) == expected[field]:
                    scores[field] += 1
                else:
                    mismatches.append({"file": name, "field": field, "expected": expected[field], "actual": observed.get(field)})
            print(f"Scanned {name}: {sum(observed.get(field) == expected[field] for field in FIELDS)}/3", flush=True)
        pages = verify_pdf(client, case_path, headers, saved_files, args.output_dir)
        corrected_reference = "MC2-REVIEW-01"
        first_expected = samples[0]["expected"]
        confirmed = ok(client.patch(f"{case_path}/reference", headers=headers, json={
            "utr": corrected_reference, "amount": first_expected["amount"],
        })).json()
        assert confirmed["incident"]["utr"] == corrected_reference
        assert corrected_reference in confirmed["draft"]
        assert f"INR {Decimal(first_expected['amount']):,.2f}" in confirmed["draft"]
        edited_draft = confirmed["draft"] + "\nSynthetic follow-up note."
        ok(client.patch(f"{case_path}/draft", headers=headers, json={"text": edited_draft}))
        assert ok(client.get(case_path, headers=headers)).json()["draft"] == edited_draft
    total = len(saved_files) * len(FIELDS)
    accuracy = sum(scores.values()) / total
    timings.sort()
    summary = {
        "seed": args.seed, "documents": len(saved_files), "field_count": total, "correct": sum(scores.values()),
        "accuracy_percent": round(accuracy * 100, 2), "scores_by_field": {field: scores[field] for field in FIELDS},
        "timed_scans": len(timings), "median_ms": round(median(timings)) if timings else None,
        "p95_ms": timings[ceil(len(timings) * .95) - 1] if timings else None,
    }
    results = {**summary, "pdf_pages": pages, "mismatches": mismatches, "samples": samples}
    (args.output_dir / "mc2-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"OCR: {results['correct']}/{total} exact field matches ({accuracy:.2%}).", flush=True)
    for field in FIELDS:
        print(f"  {field}: {scores[field]}/{len(saved_files)}", flush=True)
    print(f"OCR processing time: {summary['median_ms']} ms median, {summary['p95_ms']} ms p95 ({len(timings)} scans).", flush=True)
    if args.benchmark_summary:
        if len(timings) != len(saved_files):
            raise SystemExit("The benchmark needs a recorded processing time for each file before publishing.")
        args.benchmark_summary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if accuracy < 0.85:
        raise SystemExit("OCR did not meet the 85% exact-field target.")


if __name__ == "__main__":
    main()
