#!/usr/bin/env python3
"""
nordwarden-merge: merge NordPass and Bitwarden CSV exports into one CSV
ready to import into a Notion database.

Usage:
    python3 merge_vaults.py export1.csv export2.csv [...] -o notion_import.csv

Pass any number of NordPass and/or Bitwarden CSV exports, in any order.
The format of each file is detected from its header row.

Duplicates (same site + same username) are merged into one row. If the
passwords differ, both rows are kept and marked Conflict = Yes so you can
pick the right one.
"""
import argparse
import csv
import re
import sys
from urllib.parse import urlparse

NORDPASS_HEADERS = {"name", "url", "username", "password", "note", "cardnumber"}
BITWARDEN_HEADERS = {"name", "login_uri", "login_username", "login_password"}

# Every column the script maps. Anything else is kept as an extra column.
NORDPASS_KNOWN = {
    "name", "url", "additional_urls", "username", "password", "note",
    "cardholdername", "cardnumber", "cvc", "pin", "expirydate", "zipcode",
    "folder", "shared_folder", "full_name", "phone_number", "email",
    "address1", "address2", "city", "country", "state", "type", "custom_fields",
    "totp",
}
BITWARDEN_KNOWN = {
    "folder", "favorite", "type", "name", "notes", "fields", "reprompt",
    "archiveddate", "login_uri", "login_username", "login_password", "login_totp",
}

COLUMNS = [
    "Name", "Type", "Source", "Folder", "Favorite", "URL", "Additional URLs",
    "Username", "Password", "TOTP", "Notes",
    "Cardholder Name", "Card Number", "CVC", "PIN", "Expiry Date", "ZIP",
    "Full Name", "Phone", "Email", "Address 1", "Address 2", "City",
    "State", "Country", "Custom Fields", "Shared Folder",
    "Reprompt", "Archived", "Conflict",
]

TYPE_MAP = {
    # NordPass
    "password": "Login", "credit_card": "Card", "identity": "Identity",
    "note": "Secure Note", "folder": None,
    "personal_info": "Identity", "personal info": "Identity", "personalinfo": "Identity",
    "contact": "Identity", "contacts": "Identity", "address": "Identity",
    "secure_note": "Secure Note", "secure note": "Secure Note",
    "credit card": "Card", "creditcard": "Card", "payment_card": "Card",
    # Bitwarden (text or numeric)
    "login": "Login", "card": "Card", "1": "Login", "2": "Secure Note",
    "3": "Card", "4": "Identity",
}


def blank():
    return {c: "" for c in COLUMNS}


def read_csv(path):
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            headers = {h.strip().lower() for h in (reader.fieldnames or [])}
    except FileNotFoundError:
        sys.exit(f"Can't find '{path}'. Check the file name and that it's in this folder.")
    return headers, rows


def detect(headers):
    if BITWARDEN_HEADERS <= headers:
        return "Bitwarden"
    if NORDPASS_HEADERS <= headers:
        return "NordPass"
    return None


UNKNOWN_TYPES = set()


def guess_nordpass_type(r):
    """For NordPass files with no (or a blank) type column."""
    if any((r.get(k) or "").strip() for k in ("cardnumber", "cardholdername", "cvc", "expirydate")):
        return "Card"
    if any((r.get(k) or "").strip() for k in ("url", "username", "password", "totp")):
        return "Login"
    if any((r.get(k) or "").strip() for k in ("full_name", "phone_number", "email", "address1",
                                               "address2", "city", "state", "country", "zipcode")):
        return "Identity"
    return "Secure Note"


def from_nordpass(r):
    raw_type = (r.get("type") or "").strip().lower()
    if raw_type in TYPE_MAP:
        t = TYPE_MAP[raw_type]
    else:
        # Missing or unfamiliar type: work it out from the fields that are filled in
        if raw_type:
            UNKNOWN_TYPES.add(raw_type)
        t = guess_nordpass_type(r)
    if t is None:  # NordPass exports folders as their own rows
        return None
    row = blank()
    row.update({
        "Name": r.get("name", ""),
        "Type": t,
        "Source": "NordPass",
        "Folder": r.get("folder", ""),
        "URL": r.get("url", ""),
        "Additional URLs": r.get("additional_urls", ""),
        "Username": r.get("username", ""),
        "Password": r.get("password", ""),
        "TOTP": r.get("totp", ""),
        "Notes": r.get("note", ""),
        "Cardholder Name": r.get("cardholdername", ""),
        "Card Number": r.get("cardnumber", ""),
        "CVC": r.get("cvc", ""),
        "PIN": r.get("pin", ""),
        "Expiry Date": r.get("expirydate", ""),
        "ZIP": r.get("zipcode", ""),
        "Full Name": r.get("full_name", ""),
        "Phone": r.get("phone_number", ""),
        "Email": r.get("email", ""),
        "Address 1": r.get("address1", ""),
        "Address 2": r.get("address2", ""),
        "City": r.get("city", ""),
        "State": r.get("state", ""),
        "Country": r.get("country", ""),
        "Custom Fields": r.get("custom_fields", ""),
        "Shared Folder": r.get("shared_folder", ""),
        "Favorite": "No",
        "Reprompt": "No",
        "Archived": "No",
    })
    return row


def from_bitwarden(r):
    row = blank()
    uris = [u.strip() for u in (r.get("login_uri") or "").split(",") if u.strip()]
    row.update({
        "Name": r.get("name", ""),
        "Type": TYPE_MAP.get((r.get("type") or "").strip().lower(), "Login"),
        "Source": "Bitwarden",
        "Folder": r.get("folder", ""),
        "Favorite": "Yes" if (r.get("favorite") or "").strip() in ("1", "true", "True") else "No",
        "URL": uris[0] if uris else "",
        "Additional URLs": ", ".join(uris[1:]),
        "Username": r.get("login_username", ""),
        "Password": r.get("login_password", ""),
        "TOTP": r.get("login_totp", ""),
        "Notes": r.get("notes", ""),
        "Custom Fields": r.get("fields", ""),
        "Reprompt": "Yes" if (r.get("reprompt") or "").strip() == "1" else "No",
        "Archived": "Yes" if (r.get("archiveddate") or "").strip() else "No",
    })
    return row


def site(url):
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def key(row):
    if row["Type"] != "Login":
        return None  # only dedupe logins
    s = site(row["URL"]) or row["Name"].strip().lower()
    return (s, row["Username"].strip().lower())


def merge_into(a, b):
    """Fill a's empty fields from b and combine notes/URLs."""
    for c in b:  # includes any extra columns
        if not a.get(c) and b[c]:
            a[c] = b[c]
    if b["Notes"] and b["Notes"] not in a["Notes"]:
        a["Notes"] = (a["Notes"] + "\n\n" + b["Notes"]).strip()
    urls = {u.strip() for u in (a["Additional URLs"] + "," + b["Additional URLs"]).split(",") if u.strip()}
    if b["URL"] and b["URL"] != a["URL"]:
        urls.add(b["URL"])
    urls.discard(a["URL"])
    a["Additional URLs"] = ", ".join(sorted(urls))
    if "Yes" in (a["Favorite"], b["Favorite"]):
        a["Favorite"] = "Yes"
    a["Source"] = "Both"


def main():
    p = argparse.ArgumentParser(
        description="Merge NordPass and Bitwarden CSV exports into one Notion-ready CSV.")
    p.add_argument("files", nargs="+", help="NordPass and/or Bitwarden CSV exports")
    p.add_argument("-o", "--out", default="notion_import.csv",
                   help="output file (default: notion_import.csv)")
    p.add_argument("--excel", action="store_true",
                   help="also write <out>_excel.csv, a copy that opens in Excel without "
                        "turning expiry dates into dates or dropping leading zeros")
    args = p.parse_args()

    rows = []
    extra_cols = []
    for path in args.files:
        headers, raw = read_csv(path)
        fmt = detect(headers)
        if fmt == "NordPass":
            convert, known = from_nordpass, NORDPASS_KNOWN
        elif fmt == "Bitwarden":
            convert, known = from_bitwarden, BITWARDEN_KNOWN
        else:
            sys.exit(f"'{path}' doesn't look like a NordPass or Bitwarden CSV export.")
        print(f"{path}: {fmt}, {len(raw)} rows")

        # Keep any columns this script doesn't know about, so no data is lost.
        unknown = [h for h in (raw[0].keys() if raw else []) if h and h.strip().lower() not in known]
        if unknown:
            print(f"  extra columns kept as-is: {', '.join(unknown)}")
        for r in raw:
            row = convert({k.strip().lower(): v for k, v in r.items() if k})
            if row is None:
                continue
            for h in unknown:
                col = f"{fmt}: {h.strip()}"
                if col not in extra_cols:
                    extra_cols.append(col)
                row[col] = r.get(h) or ""
            if row["Type"] == "Identity" and not row["Full Name"].strip():
                row["Full Name"] = row["Name"]  # NordPass needs a full name on contacts
            rows.append(row)

    out, seen = [], {}
    merged = conflicts = 0
    for r in rows:
        k = key(r)
        if k and k in seen:
            existing = seen[k]
            if existing["Password"] == r["Password"] or not r["Password"]:
                merge_into(existing, r)
                merged += 1
                continue
            existing["Conflict"] = r["Conflict"] = "Yes"
            conflicts += 1
        else:
            r["Conflict"] = "No"
            if k:
                seen[k] = r
        out.append(r)

    fields = COLUMNS + extra_cols
    write_csv(args.out, fields, out)
    if UNKNOWN_TYPES:
        print(f"  unfamiliar NordPass types ({', '.join(sorted(UNKNOWN_TYPES))}): "
              "type worked out from the filled-in fields")
    print(f"{len(rows)} items read -> {len(out)} rows written to {args.out}")
    print(f"{merged} duplicates merged, {conflicts} password conflicts flagged")

    if args.excel:
        base = args.out[:-4] if args.out.lower().endswith(".csv") else args.out
        excel_path = base + "_excel.csv"
        write_csv(excel_path, fields, [{c: excel_safe(r.get(c, "")) for c in fields} for r in out])
        print(f"Excel-safe copy written to {excel_path} (for viewing in Excel only;"
              f" import {args.out} into Notion)")


def write_csv(path, fields, rows):
    # utf-8-sig adds a BOM so Excel reads accented characters correctly.
    # Notion ignores it.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)


# Values Excel would turn into dates or numbers (dropping leading zeros or
# rounding long card numbers), and values it would run as formulas.
LOOKS_NUMERIC = re.compile(r"^[\d\s/\-.,+:()eE]*\d[\d\s/\-.,+:()eE]*$")
MONTH_LIKE = re.compile(
    r"^\d{0,4}[\s\-/]?(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?"
    r"|sept?(ember)?|oct(ober)?|nov(ember)?|dec(ember)?)[\s\-/]?\d{0,4}$", re.I)


def excel_safe(value):
    """Wrap a value as ="value" so Excel shows it as text, exactly as written."""
    v = value or ""
    if v and len(v) < 250 and (LOOKS_NUMERIC.match(v) or (MONTH_LIKE.match(v) and re.search(r"\d", v)) or v[0] in "=+-@"):
        return '="' + v.replace('"', '""') + '"'
    return v


if __name__ == "__main__":
    main()
