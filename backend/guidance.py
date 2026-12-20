from datetime import timedelta
from decimal import Decimal

GUIDANCE = {
    "upi": {
        "label": "UPI",
        "approved": ("Contact your bank and report it to your UPI provider", "Use your bank’s official fraud helpline or app. Explain that you approved the payment after being misled. You can also flag the transaction in the UPI app’s Help section. Keep the complaint number."),
        "unrecognized": ("Report the unrecognized UPI payment to your bank", "Use your bank’s official fraud helpline or app immediately. Say the payment was not authorized and ask the bank to secure your account. Keep the complaint number."),
        "no_loss": ("Secure your UPI account", "Check recent activity in the official app and stop responding to the suspicious sender."),
        "proof": ("Save the UPI receipt and messages", "Keep the original receipt, transaction reference, and relevant messages."),
        "draft": "Report of a suspected UPI fraud incident",
    },
    "card": {
        "label": "Card",
        "approved": ("Contact your card issuer about the payment", "Use the number on your card or in the issuer’s official app. Explain how you were misled, ask about the dispute process, and keep the complaint number."),
        "unrecognized": ("Contact your card issuer about the unrecognized charge", "Use the number on your card or in the issuer’s official app. Report the unauthorized charge, ask the issuer to secure the card, and keep the complaint number."),
        "no_loss": ("Check your card activity with the issuer", "Use the official banking app and ask about securing the card if you shared card details."),
        "proof": ("Save the charge and merchant details", "Keep the statement entry, merchant descriptor, and relevant messages. Leave out full card numbers and CVVs."),
        "draft": "Request to review a suspected card fraud incident",
    },
    "loan_app": {
        "label": "Loan app",
        "approved": ("Report the loan-app payment", "Call your bank or payment provider through its official fraud channel. Tell them the app name, the payment amount, and how you were misled. Keep the complaint number."),
        "unrecognized": ("Report the unexpected loan-app charge", "Use your bank’s official fraud channel. Report the charge, ask how to secure the account, and keep the complaint number."),
        "no_loss": ("Preserve the messages and review app access", "Record the app name and messages, then review the app’s permissions on your device."),
        "proof": ("Save the app name, demands, and receipts", "Keep the listing, payment or loan records, and messages about fees or threats."),
        "draft": "Report of a suspected fraudulent loan app",
    },
    "investment": {
        "label": "Investment",
        "approved": ("Stop further payments and report the transfer", "Contact your bank or payment provider through its official fraud channel. Share the platform name and explain how the investment was presented. Keep the complaint number."),
        "unrecognized": ("Report the unrecognized investment charge", "Use your bank’s official fraud channel. Ask the bank to review the transaction and secure the account. Keep the complaint number."),
        "no_loss": ("Pause contact and preserve the investment offer", "Keep the advertisement and messages. Avoid paying a deposit or a fee to unlock a withdrawal."),
        "proof": ("Save investment claims and payment records", "Keep platform names, claimed returns, recipient details, and requests for additional fees."),
        "draft": "Report of a suspected investment scam",
    },
}


def plan(incident, created_at):
    guide = GUIDANCE[incident.get("fraud_type", "upi")]
    no_loss = incident["outcome"] == "no_loss"
    cyber_report = (
        ("Report suspicious contact details", "Use the National Cyber Crime Reporting Portal’s Report Suspect form for a suspicious number, link, or account.")
        if no_loss else
        ("Report financial cyber fraud", "Call 1930 promptly or file on the National Cyber Crime Reporting Portal. If the helpline gives you an acknowledgement number, use it to complete the report online as instructed. Keep that number.")
    )
    steps = [
        ("secure" if no_loss else "contact", *guide[incident["outcome"]], 0, "Do now"),
        ("cybercrime", *cyber_report, 0, "Do now"),
        ("evidence", *guide["proof"], 2, "Within 2 hours"),
        ("complaint", "Review your complaint draft",
         "Check the details and use the draft to prepare what you’ll share. Report urgent fraud through the channels above right away.", 24, "Within 24 hours"),
    ]
    return [
        {"id": key, "title": title, "detail": detail, "target": target,
         "due_at": created_at + timedelta(hours=hours)}
        for key, title, detail, hours, target in steps
    ]


def amount_line(amount):
    return f"Amount: INR {Decimal(amount):,.2f}" if amount else "Amount: Not provided"


def build_draft(incident):
    guide = GUIDANCE[incident.get("fraud_type", "upi")]
    outcome = {
        "approved": "I approved the payment after being misled.",
        "unrecognized": "I do not recognize or recall authorizing the payment.",
        "no_loss": "I encountered a suspicious incident and have not reported a financial loss.",
    }[incident["outcome"]]
    return (
        f"Subject: {guide['draft']}\n\n"
        f"To the support team,\n\n{outcome}\n\n"
        f"{amount_line(incident['amount'])}\n"
        f"Transaction reference (UTR): {incident['utr'] or 'Not provided'}\n\n"
        f"What happened:\n{incident['description']}\n\n"
        "Please review the incident and share a complaint reference and the next steps.\n\n"
        "Name: [Add before sending]"
    )
