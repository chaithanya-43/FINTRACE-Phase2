"""Extract visible transaction details from receipts and payment-app layouts."""
from datetime import datetime
from decimal import Decimal
import re
import unicodedata

ID = re.compile(r"(?=[A-Z0-9-]{0,31}\d)[A-Z0-9][A-Z0-9-]{5,31}", re.I)
UPI_LABEL = r"UPI +(?:(?:(?:transaction|txn) +)?(?:reference|ref\.?) *(?:ID|no\.?|number)?|(?:transaction|txn) *(?:ID|no\.?|number)?|UTR)"
REFERENCE_LABEL = rf"{UPI_LABEL}|UTR *(?:ID|no\.?|number)?|RRN|(?:transaction +)?reference *(?:ID|number|no\.?)"
APP_LABEL = r"(?:Google(?: +Pay)?|PhonePe|Paytm|app(?:lication)?) +(?:transaction|txn) +ID"
DOC_LABEL = r"(?:transaction|txn|receipt|payment|order|merchant|loan|application) +ID"
CURRENCY = r"(?:INR|Rs\.?|₹)"
AMOUNT_LABEL = rf"(?:total *(?:amount|paid)|(?:(?:transaction|debit) +)?amount *(?:paid|debited)?|paid)(?: *\({CURRENCY}\))?"
NUMBER = r"[0-9]{1,3}(?:,[0-9]{2,3}){1,5}(?:\.[0-9]{1,2})?|[0-9]{1,9}(?:\.[0-9]{1,2})?"
LABELED_AMOUNT = re.compile(rf"(?:(?:{CURRENCY}) *|[^\d\s.,:+¥$£€-] +)?({NUMBER})(?: *INR)?", re.I)
CURRENCY_AMOUNT = re.compile(rf"(?:{CURRENCY}) *({NUMBER})|({NUMBER}) *INR", re.I)
UNCERTAIN_UPI_AMOUNT = re.compile(rf"¥ *({NUMBER})")
DATE_PATTERN = re.compile(
    r"(?<!\d)(?:\d{1,2} +[A-Za-z]{3,9} +\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})(?!\d)"
)
TIME_PATTERN = re.compile(r"(?<!\d)(\d{1,2}:\d{2})(?: *(AM|PM))?(?!\w)", re.I)
BANK_PATTERN = re.compile(r"([\w .&'-]+?\bBank(?: of [\w .&'-]+?)?)(?: *(?:[•*xX-]+ *\d{2,6}|Ltd\.?))?", re.I)
NAME = re.compile(r"[^\W\d_][^\d:@/]{0,99}", re.UNICODE)
PAYMENT_APP = re.compile(r"\b(Google\s*Pay|G\s*Pay|Phone\s*Pe|Paytm)\b", re.I)
APP_NAMES = {"googlepay": "Google Pay", "gpay": "Google Pay", "phonepe": "PhonePe", "paytm": "Paytm"}
STATUS = {
    "completed": "Completed", "successful": "Successful", "success": "Successful",
    "pending": "Pending", "failed": "Failed", "declined": "Declined",
    "refunded": "Refunded", "processing": "Processing", "cancelled": "Cancelled",
}


def values(lines, label):
    pattern = re.compile(rf"^(?:{label})(?: *[:=#-] *| +|$)(.*)$", re.I)
    for index, line in enumerate(lines):
        match = pattern.fullmatch(line)
        if match:
            value = match[1].strip()
            if value:
                yield value
            elif index + 1 < len(lines):
                yield lines[index + 1]


def first_match(candidates, pattern):
    return next((match for value in candidates if (match := pattern.fullmatch(value))), None)


def identifier(lines, label):
    match = first_match((value for value in values(lines, label) if not DATE_PATTERN.fullmatch(value)), ID)
    return match[0].upper() if match else None


def amount_for(lines, upi_receipt=False):
    match = first_match(values(lines, AMOUNT_LABEL), LABELED_AMOUNT)
    if match is None:
        match = first_match(lines, CURRENCY_AMOUNT)
    uncertain = match is None and upi_receipt
    if uncertain:
        # The English OCR model can read the rupee glyph as a yen glyph.
        match = first_match(lines, UNCERTAIN_UPI_AMOUNT)
    if match is None:
        return None, False
    value = Decimal(next(group for group in match.groups() if group).replace(",", ""))
    return (f"{value:.2f}", uncertain) if 0 < value <= 100_000_000 else (None, False)


def person(lines, label):
    for name in values(lines, label):
        if (NAME.fullmatch(name) and not BANK_PATTERN.fullmatch(name)
                and not PAYMENT_APP.fullmatch(name) and name.lower() not in STATUS):
            return name
    return None


def date_and_time(lines):
    explicit = list(values(lines, r"(?:transaction +)?(?:date(?: +and +time)?|time)"))
    found_date = found_time = None
    for line in (*explicit, *lines):
        date_match = DATE_PATTERN.search(line)
        if found_date is None and date_match:
            for style in ("%d %B %Y", "%d %b %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                try:
                    found_date = datetime.strptime(date_match[0], style).date().isoformat()
                    break
                except ValueError:
                    continue
        time_match = TIME_PATTERN.search(line)
        if found_time is None and time_match:
            try:
                value = " ".join(group for group in time_match.groups() if group)
                found_time = datetime.strptime(value, "%I:%M %p" if time_match[2] else "%H:%M").time().isoformat(timespec="minutes")
            except ValueError:
                continue
        if found_date and found_time:
            break
    return found_date, found_time


def parse_fields(text):
    lines = [" ".join(unicodedata.normalize("NFKC", line).split()) for line in text.splitlines()]
    lines = [line for line in lines if line]
    bank = first_match((*values(lines, r"(?:sender +)?bank(?: +name)?"), *lines), BANK_PATTERN)
    app = PAYMENT_APP.search(text)
    app_name = APP_NAMES[re.sub(r"\s+", "", app[1].lower())] if app else None
    if not app_name and re.search(r"(?im)^ *Google +transaction +ID\b", text):
        app_name = "Google Pay"
    statuses = (*values(lines, r"(?:payment +|transaction +)?status"), *lines)
    status = next((STATUS[value.lower()] for value in statuses if value.lower() in STATUS), None)
    transaction_date, transaction_time = date_and_time(lines)
    upi_id = identifier(lines, UPI_LABEL)
    upi_receipt = bool(app_name and upi_id and not re.search(r"\b(?:JPY|yen)\b", text, re.I))
    amount, uncertain_currency = amount_for(lines, upi_receipt)
    return {
        "utr": upi_id or identifier(lines, REFERENCE_LABEL),
        "upi_transaction_id": upi_id,
        "app_transaction_id": identifier(lines, APP_LABEL),
        "amount": amount,
        "amount_needs_currency_review": uncertain_currency,
        "document_id": identifier(lines, DOC_LABEL),
        "recipient": person(lines, r"paid +to|sent +to|recipient(?: +name)?|to"),
        "sender": person(lines, r"paid +by|sender(?: +name)?|from"),
        "bank": bank[1] if bank else None,
        "transaction_date": transaction_date,
        "transaction_time": transaction_time,
        "payment_status": status,
        "payment_application": app_name,
    }
