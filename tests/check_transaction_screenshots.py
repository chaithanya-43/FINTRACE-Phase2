"""Synthetic payment screenshots and statements against the actual R2 upload API."""
import argparse
from datetime import datetime
import hashlib
from io import BytesIO
import json
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.pdfgen import canvas


def image_file(lines, format_name, blur=0):
    image = Image.new("RGB", (780, 70 + 47 * len(lines)), "#fcfbfa")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arial.ttf", 30)
    for index, line in enumerate(lines):
        draw.text((32, 27 + 47 * index), line, fill="#171916", font=font)
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    output = BytesIO()
    image.save(output, format=format_name)
    return output.getvalue()


def text_pdf(lines):
    output = BytesIO()
    pdf = canvas.Canvas(output)
    pdf.setFont("Helvetica", 19)
    for index, line in enumerate(lines):
        pdf.drawString(36, 760 - index * 33, line)
    pdf.save()
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5181/api")
    parser.add_argument("--output-dir", type=Path, default=Path(".local/transaction-screenshots"))
    args = parser.parse_args()
    root = args.output_dir
    root.mkdir(parents=True, exist_ok=True)
    sample = [
        "Google Pay", "Paid to Harshini", "₹3,500", "Completed", "18 January 2023, 5:04 PM",
        "Bank: Canara Bank", "UPI transaction ID", "301850155161", "From: SANGEETHA P",
    ]
    expected_sample = {
        "amount": "3500.00", "utr": "301850155161", "upi_transaction_id": "301850155161",
        "app_transaction_id": None, "recipient": "Harshini", "sender": "SANGEETHA P",
        "bank": "Canara Bank", "transaction_date": "2023-01-18", "transaction_time": "17:04",
        "payment_status": "Completed", "payment_application": "Google Pay",
    }
    statement = ["Bank statement", "Amount: INR 450.75", "UTR: 552211336688", "Receipt ID: REC-552211"]
    fixtures = [
        ("google-pay.png", "image/png", image_file(sample, "PNG"), expected_sample),
        ("google-pay-ids.png", "image/png", image_file(sample + ["Google transaction ID: GPA-123456"], "PNG"),
         {**expected_sample, "app_transaction_id": "GPA-123456"}),
        ("phonepe.jpg", "image/jpeg", image_file([
            "PhonePe", "Paid to Demo Merchant", "Successful", "INR 475.25", "UPI Ref No: 442211335566",
            "PhonePe Transaction ID: PHX-990088",
        ], "JPEG"), {"amount": "475.25", "upi_transaction_id": "442211335566", "app_transaction_id": "PHX-990088",
                      "recipient": "Demo Merchant", "payment_status": "Successful", "payment_application": "PhonePe"}),
        ("paytm.webp", "image/webp", image_file([
            "Paytm", "Amount: INR 81.50", "Status: Pending", "Paytm transaction ID: PTM-557733", "UPI transaction ID: 561244229988",
        ], "WEBP"), {"amount": "81.50", "upi_transaction_id": "561244229988", "app_transaction_id": "PTM-557733",
                      "payment_status": "Pending", "payment_application": "Paytm"}),
        ("amount-only.png", "image/png", image_file(["INR 900.00"], "PNG"),
         {"amount": "900.00", "utr": None, "document_id": None, "bank": None}),
        ("no-id.png", "image/png", image_file(["To: Sample Merchant", "Completed", "INR 90", "Account number: 112233445566"], "PNG"),
         {"amount": "90.00", "utr": None, "upi_transaction_id": None, "document_id": None, "recipient": "Sample Merchant"}),
        ("multiple-numbers.png", "image/png", image_file([
            "Account number: 999999001234", "Date: 03/02/2025", "Bank: Canara Bank", "UPI transaction ID: 712345678900",
            "Google transaction ID: GPA-246800", "To: Canara Bank", "Amount: INR 150.00",
        ], "PNG"), {"amount": "150.00", "utr": "712345678900", "app_transaction_id": "GPA-246800",
                     "bank": "Canara Bank", "recipient": None, "transaction_date": "2025-02-03"}),
        ("blurry.png", "image/png", image_file(["Google Pay", "INR 130.00", "UTR: 321789456123"], "PNG", blur=1.3),
         {"amount": "130.00", "utr": "321789456123"}),
        ("bank-text.pdf", "application/pdf", text_pdf(statement),
         {"amount": "450.75", "utr": "552211336688", "document_id": "REC-552211"}),
        ("bank-scanned.pdf", "application/pdf", image_file(statement, "PDF"),
         {"amount": "450.75", "utr": "552211336688", "document_id": "REC-552211"}),
        ("upi-long-labels.png", "image/png", image_file([
            "PhonePe", "Transaction Amount (INR): 475.25", "UPI Transaction Reference Number",
            "442211335566", "Account number: 112233445566",
        ], "PNG"), {"amount": "475.25", "utr": "442211335566", "upi_transaction_id": "442211335566"}),
        ("statement-transaction-labels.pdf", "application/pdf", image_file([
            "Bank statement", "Account number: 112233445566", "Debit amount: 450.75",
            "Transaction reference number: 552211336688", "Receipt ID: REC-552211",
        ], "PDF"), {"amount": "450.75", "utr": "552211336688", "document_id": "REC-552211"}),
    ]
    results = []
    with httpx.Client(base_url=args.base_url, timeout=55, trust_env=False) as client:
        response = client.post("/cases", json={"outcome": "approved", "description": "Synthetic OCR regression case."})
        response.raise_for_status()
        case = response.json()
        path = f"/cases/{case['id']}"
        headers = {"Authorization": f"Bearer {case['access_token']}"}
        for name, media, data, expected in fixtures:
            (root / name).write_bytes(data)
            upload = client.post(path + "/evidence", headers=headers, files={"file": (name, data, media)})
            upload.raise_for_status()
            record = upload.json()
            assert not record["incident"].get("transaction") and not record["incident"]["utr"]
            item = next(entry for entry in record["evidence"] if entry["name"] == name)
            assert item["sha256"] == hashlib.sha256(data).hexdigest()
            assert item["ocr"]["elapsed_ms"] > 0
            datetime.fromisoformat(item["uploaded_at"])
            assert client.get(f"{path}/evidence/{item['id']}", headers=headers).content == data
            actual = item["ocr"].get("fields", {})
            mismatches = {key: {"expected": value, "read": actual.get(key)} for key, value in expected.items()
                          if key not in actual or actual[key] != value}
            results.append({"file": name, "mismatches": mismatches, "actual": actual})
            print(f"{'FAIL' if mismatches else 'PASS'} {name}: {mismatches}", flush=True)
        rescanned = client.post(f"{path}/evidence/{item['id']}/ocr", headers=headers)
        rescanned.raise_for_status()
        rescanned_files = rescanned.json()["evidence"]
        assert len(rescanned_files) == len(fixtures)
        rescanned_item = next(entry for entry in rescanned_files if entry["id"] == item["id"])
        assert rescanned_item["sha256"] == item["sha256"]
        assert rescanned_item["uploaded_at"] == item["uploaded_at"]
        assert rescanned_item["ocr"]["fields"] == item["ocr"]["fields"]
        assert rescanned_item["ocr"]["elapsed_ms"] > 0
        assert client.post(path + "/evidence", headers=headers, files={"file": ("invalid.webp", b"RIFFnotwebp", "image/webp")}).status_code == 415
        confirmed = client.patch(path + "/reference", headers=headers, json={
            "utr": "301850155161", "amount": "3500.00",
            "transaction": {**{key: value for key, value in expected_sample.items() if key not in {"utr", "amount", "app_transaction_id"}},
                            "recipient": "Corrected recipient", "app_transaction_id": "MANUAL-123456"},
        })
        confirmed.raise_for_status()
        refreshed = client.get(path, headers=headers)
        refreshed.raise_for_status()
        assert refreshed.json()["incident"]["transaction"]["recipient"] == "Corrected recipient"
        assert refreshed.json()["incident"]["transaction"]["app_transaction_id"] == "MANUAL-123456"
        assert refreshed.json()["incident"]["transaction"]["upi_transaction_id"] == "301850155161"
        assert refreshed.json()["incident"]["amount"] == "3500.00"
    (root / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    assert not any(item["mismatches"] for item in results)
    print("PASS unsupported file, metadata and original bytes, and confirmed details after a fresh GET.")


if __name__ == "__main__":
    main()
