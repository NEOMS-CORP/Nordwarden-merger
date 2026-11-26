#!/usr/bin/env python3
"""
nordwarden-merge: turn the merged CSV back into files NordPass and
Bitwarden can import.

Usage:
    python3 export_vaults.py notion_import.csv

Input can be the file merge_vaults.py made, the "_excel" copy, or a CSV
exported from your Notion database after you've cleaned it up.

Writes:
    nordpass_import.csv   -> NordPass: Settings > Import Items > CSV
    bitwarden_import.json -> Bitwarden: Tools > Import data > "Bitwarden (json)"

Bitwarden's JSON format is used because its CSV format can't hold cards
or identities.
"""
import argparse
import csv
import json
import re
import sys
import uuid

NORDPASS_COLUMNS = [
    "name", "url", "username", "password", "note", "cardholdername",
    "cardnumber", "cvc", "expirydate", "zipcode", "folder", "full_name",
    "phone_number", "email", "address1", "address2", "city", "country",
    "state", "totp", "shared_folder",
]

BW_TYPE = {"Login": 1, "Secure Note": 2, "Card": 3, "Identity": 4}
EXCEL_WRAPPED = re.compile(r'^="(.*)"$', re.S)


def clean(v):
    """Undo the ="..." wrapping from the Excel-safe copy."""
    v = (v or "").strip("﻿")
    m = EXCEL_WRAPPED.match(v)
    return m.group(1).replace('""', '"') if m else v


def yes(v):
    return clean(v).strip().lower() in ("yes", "true", "1", "checked")


def read_rows(path):
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = [{(k or "").strip(): clean(v) for k, v in r.items() if k} for r in reader]
            headers = [h.strip() for h in (reader.fieldnames or [])]
    except FileNotFoundError:
        sys.exit(f"Can't find '{path}'. Check the file name and that it's in this folder.")
    missing = {"Name", "Type", "Username", "Password"} - set(headers)
    if missing:
        sys.exit(f"'{path}' doesn't look like a merged CSV from NordWarden CSVMerger "
                 f"(missing columns: {', '.join(sorted(missing))}).")
    return rows


def extra_note(r, skip_for):
    """Fields one manager has no place for get added to the end of the note."""
    lines = []
    for label in ("Additional URLs", "PIN", "Custom Fields", "Shared Folder"):
        if label in skip_for:
            continue
        v = r.get(label, "").strip()
        if v:
            lines.append(f"{label}: {v}")
    for k, v in r.items():  # extra columns kept by merge_vaults.py
        if (k.startswith("NordPass: ") or k.startswith("Bitwarden: ")) and v.strip():
            lines.append(f"{k}: {v}")
    note = r.get("Notes", "").strip()
    if lines:
        note = (note + "\n\n" if note else "") + "\n".join(lines)
    return note


# ---------- NordPass ----------

TYPE_NAMES = {
    "login": "Login", "password": "Login",
    "secure note": "Secure Note", "note": "Secure Note", "secure_note": "Secure Note",
    "card": "Card", "credit_card": "Card", "credit card": "Card",
    "identity": "Identity", "contact": "Identity", "personal_info": "Identity",
    "personal info": "Identity",
}
CONTACT_FIELDS = ["Full Name", "Phone", "Email", "Address 1", "Address 2", "City", "State", "Country", "ZIP"]
LOGIN_OR_CARD_FIELDS = ["URL", "Username", "Password", "TOTP", "Cardholder Name", "Card Number", "CVC", "Expiry Date"]


# Notion turns these columns into Number columns, which export empty cells as 0
NUMBERISH_FIELDS = ["Card Number", "CVC", "PIN", "Phone", "ZIP", "Expiry Date"]
NOTION_ZERO = re.compile(r"^0(\.0+)?$")


def luhn_ok(digits):
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def card_problem(number):
    """Return why a card number looks wrong, or None."""
    digits = re.sub(r"[\s-]", "", number)
    if not digits:
        return None
    if not re.fullmatch(r"\d{12,19}", digits):
        return "isn't 12 to 19 digits"
    if not luhn_ok(digits):
        return "fails the card-number checksum"
    return None


def normalize(r):
    """Tidy the Type and make sure contacts have a full name (NordPass needs one)."""
    for k in NUMBERISH_FIELDS:
        if NOTION_ZERO.match(r.get(k, "").strip()):
            r[k] = ""
    t = TYPE_NAMES.get(r.get("Type", "").strip().lower(), r.get("Type", "").strip())
    has = lambda ks: any(r.get(k, "").strip() for k in ks)
    # Contacts mislabeled by an older merge: contact details and nothing else
    if t in ("", "Secure Note", "Login") and has(CONTACT_FIELDS) and not has(LOGIN_OR_CARD_FIELDS):
        t = "Identity"
    r["Type"] = t or "Login"
    if r["Type"] == "Identity" and not r.get("Full Name", "").strip():
        r["Full Name"] = r.get("Name", "")
    return r


def to_nordpass(r):
    full_name = r.get("Full Name", "")
    return {
        "name": r.get("Name", ""),
        "url": r.get("URL", ""),
        "username": r.get("Username", ""),
        "password": r.get("Password", ""),
        "note": extra_note(r, skip_for={"Shared Folder"}),
        "cardholdername": r.get("Cardholder Name", ""),
        "cardnumber": r.get("Card Number", ""),
        "cvc": r.get("CVC", ""),
        "expirydate": r.get("Expiry Date", ""),
        "zipcode": r.get("ZIP", ""),
        "folder": r.get("Folder", ""),
        "full_name": full_name,
        "phone_number": r.get("Phone", ""),
        "email": r.get("Email", ""),
        "address1": r.get("Address 1", ""),
        "address2": r.get("Address 2", ""),
        "city": r.get("City", ""),
        "country": r.get("Country", ""),
        "state": r.get("State", ""),
        "totp": r.get("TOTP", ""),
        "shared_folder": r.get("Shared Folder", ""),
    }


# ---------- Bitwarden ----------

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_expiry(v):
    """'05/29', '5/2029', '2029-05', 'Dec-28', '12 2030' -> ('5', '2029')"""
    v = v.strip()
    if not v:
        return None, None
    m = re.match(r"^(\d{4})[-/](\d{1,2})$", v)
    if m:
        return str(int(m.group(2))), m.group(1)
    m = re.match(r"^(\d{1,2})\s*[-/.\s]\s*(\d{2}|\d{4})$", v)
    if m:
        y = m.group(2)
        return str(int(m.group(1))), ("20" + y if len(y) == 2 else y)
    m = re.match(r"^([A-Za-z]{3})[A-Za-z]*\s*[-/\s]\s*(\d{2}|\d{4})$", v)
    if m and m.group(1).lower() in MONTHS:
        y = m.group(2)
        return str(MONTHS[m.group(1).lower()]), ("20" + y if len(y) == 2 else y)
    return None, None


def card_brand(number):
    n = re.sub(r"\D", "", number)
    if n.startswith("4"):
        return "Visa"
    if re.match(r"^(5[1-5]|2[2-7])", n):
        return "Mastercard"
    if re.match(r"^3[47]", n):
        return "Amex"
    if re.match(r"^(6011|65|64[4-9])", n):
        return "Discover"
    return None


def parse_fields(text):
    """Bitwarden exports custom fields as 'name: value' lines."""
    fields = []
    for line in text.splitlines():
        if not line.strip():
            continue
        name, sep, value = line.partition(": ")
        if not sep:
            name, value = "Field", line
        fields.append({"name": name.strip(), "value": value, "type": 0, "linkedId": None})
    return fields


DATA_FIELDS = [
    "URL", "Username", "Password", "TOTP", "Cardholder Name", "Card Number", "CVC",
    "Expiry Date", "ZIP", "Full Name", "Phone", "Email", "Address 1", "Address 2",
    "City", "State", "Country",
]
USED_BY_TYPE = {  # fields each Bitwarden type stores (card ZIP/expiry are noted separately)
    1: {"URL", "Username", "Password", "TOTP"},
    2: set(),
    3: {"Cardholder Name", "Card Number", "CVC", "Expiry Date", "ZIP"},
    4: {"Full Name", "Phone", "Email", "Address 1", "Address 2", "City", "State",
        "Country", "ZIP", "Username"},
}


def to_bitwarden(r, folder_ids, warnings):
    typ = r.get("Type", "").strip() or "Login"
    bw_type = BW_TYPE.get(typ, 1)
    item = {
        "id": str(uuid.uuid4()),
        "folderId": folder_ids.get(r.get("Folder", "").strip()),
        "type": bw_type,
        "reprompt": 1 if yes(r.get("Reprompt", "")) else 0,
        "name": r.get("Name", "") or "(no name)",
        "notes": None,
        "favorite": yes(r.get("Favorite", "")),
        "fields": parse_fields(r.get("Custom Fields", "")),
        "collectionIds": None,
    }
    # Bitwarden has a place for custom fields, so don't repeat them in the note
    note = extra_note(r, skip_for={"Custom Fields"})

    if bw_type == 1:
        uris = [r.get("URL", "")] + [u.strip() for u in r.get("Additional URLs", "").split(",")]
        item["login"] = {
            "uris": [{"match": None, "uri": u} for u in uris if u.strip()],
            "username": r.get("Username", "") or None,
            "password": r.get("Password", "") or None,
            "totp": r.get("TOTP", "") or None,
        }
        # URLs went into the login itself, so take them back out of the note
        note = "\n".join(l for l in note.splitlines() if not l.startswith("Additional URLs: ")).strip()
    elif bw_type == 2:
        item["secureNote"] = {"type": 0}
    elif bw_type == 3:
        problem = card_problem(r.get("Card Number", ""))
        if problem:
            warnings.append(f"Card number on '{item['name']}' {problem}. Notion may have stored it as a "
                            "number and changed it. Check it against your original export.")
        month, year = parse_expiry(r.get("Expiry Date", ""))
        if r.get("Expiry Date", "").strip() and not month:
            warnings.append(f"Couldn't read expiry '{r['Expiry Date']}' on card '{item['name']}'; added it to the note.")
            note = (note + "\n" if note else "") + f"Expiry Date: {r['Expiry Date']}"
        item["card"] = {
            "cardholderName": r.get("Cardholder Name", "") or None,
            "brand": card_brand(r.get("Card Number", "")),
            "number": r.get("Card Number", "") or None,
            "expMonth": month,
            "expYear": year,
            "code": r.get("CVC", "") or None,
        }
        if r.get("ZIP", "").strip():
            note = (note + "\n" if note else "") + f"ZIP: {r['ZIP']}"
    elif bw_type == 4:
        parts = r.get("Full Name", "").split()
        first = parts[0] if parts else None
        last = parts[-1] if len(parts) > 1 else None
        middle = " ".join(parts[1:-1]) or None
        item["identity"] = {
            "title": None, "firstName": first, "middleName": middle, "lastName": last,
            "address1": r.get("Address 1", "") or None,
            "address2": r.get("Address 2", "") or None,
            "address3": None,
            "city": r.get("City", "") or None,
            "state": r.get("State", "") or None,
            "postalCode": r.get("ZIP", "") or None,
            "country": r.get("Country", "") or None,
            "company": None,
            "email": r.get("Email", "") or None,
            "phone": r.get("Phone", "") or None,
            "ssn": None, "username": r.get("Username", "") or None,
            "passportNumber": None, "licenseNumber": None,
        }
    # Anything this item type has no place for goes into the note, so nothing is lost
    leftovers = [f"{k}: {r[k]}" for k in DATA_FIELDS
                 if k not in USED_BY_TYPE[bw_type] and r.get(k, "").strip()]
    if leftovers:
        note = (note + "\n\n" if note else "") + "\n".join(leftovers)
    item["notes"] = note or None
    return item


def main():
    p = argparse.ArgumentParser(
        description="Turn a merged NordWarden CSVMerger CSV back into NordPass and Bitwarden import files.")
    p.add_argument("merged", help="notion_import.csv, its _excel copy, or a CSV exported from Notion")
    p.add_argument("--nordpass", default="nordpass_import.csv", help="NordPass output file")
    p.add_argument("--bitwarden", default="bitwarden_import.json", help="Bitwarden output file")
    p.add_argument("--skip-archived", action="store_true", help="leave out rows marked Archived")
    args = p.parse_args()

    rows = read_rows(args.merged)
    if args.skip_archived:
        rows = [r for r in rows if not yes(r.get("Archived", ""))]
    rows = [normalize(r) for r in rows if any(v.strip() for v in r.values())]

    conflicts = sum(1 for r in rows if yes(r.get("Conflict", "")))

    # NordPass
    with open(args.nordpass, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=NORDPASS_COLUMNS)
        w.writeheader()
        w.writerows(to_nordpass(r) for r in rows)

    # Bitwarden
    folder_names = sorted({r.get("Folder", "").strip() for r in rows} - {""})
    folder_ids = {name: str(uuid.uuid4()) for name in folder_names}
    warnings = []
    data = {
        "encrypted": False,
        "folders": [{"id": i, "name": n} for n, i in folder_ids.items()],
        "items": [to_bitwarden(r, folder_ids, warnings) for r in rows],
    }
    with open(args.bitwarden, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"{len(rows)} items written to {args.nordpass} and {args.bitwarden}")
    for w_ in warnings:
        print("  note:", w_)
    if conflicts:
        print(f"  warning: {conflicts} rows are still marked Conflict. Both versions of those "
              "logins were exported. Delete the wrong one in Notion first if you want only one.")
    print("Delete these files after importing: they contain your passwords in plain text.")


if __name__ == "__main__":
    main()
