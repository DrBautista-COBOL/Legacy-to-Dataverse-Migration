"""Transform cleansed CUSTOMER.csv into an Account staging file, not a live load.

Uses only Python's standard library. The target logical names are provisional.
Choice labels, USD currency and legacy state require target verification.
Each source row is either staged or rejected with an exception and audit record.
"""
import argparse
import csv
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

SOURCE_FIELDS = (
    "CUST_ID", "CUST_NAME", "CUST_TYPE", "ADDR_LINE1", "ADDR_LINE2",
    "CITY", "STATE_CD", "ZIP_CD", "COUNTRY_CD", "CREDIT_LMT",
    "CUST_STATUS", "CREATE_DT",
)
TARGET_FIELDS = (
    "accountnumber", "name", "l2dv_customertype", "address1_line1",
    "address1_line2", "address1_city", "address1_stateorprovince",
    "address1_postalcode", "address1_country", "creditlimit",
    "legacy_status_pending", "l2dv_legacycreated", "currency_pending",
)
STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
CUSTOMER_TYPES = {"B": "Business", "I": "Individual"}


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def parse_money(value):
    try:
        amount = Decimal(value)
        if not amount.is_finite():
            return None
        return amount
    except (InvalidOperation, ValueError):
        return None


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path,
        default=root / "Cleansing_Run_001" / "Cleansed" / "CUSTOMER.csv")
    parser.add_argument("--output", type=Path,
        default=root / "Transformation_Run_001")
    parser.add_argument("--expected-count", type=int, default=979)
    args = parser.parse_args()

    # Read only: never change the cleansed source.
    with args.source.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if tuple(reader.fieldnames or ()) != SOURCE_FIELDS:
            raise SystemExit("FAIL: source header differs from mapping specification.")
        source_rows = list(reader)

    # Reject every occurrence of a duplicated ID, not just later occurrences.
    keys = Counter((r.get("CUST_ID") or "").strip() for r in source_rows)
    staged, rejected, exceptions, audit = [], [], [], []
    source_total = rejected_total = Decimal("0")
    invalid_money_count = 0

    for row_number, raw in enumerate(source_rows, start=2):
        row = {k: (raw.get(k) or "").strip() for k in SOURCE_FIELDS}
        key = row["CUST_ID"]
        errors = []

        def check(ok, field, expected):
            if not ok:
                errors.append({"csv_record": row_number, "customer_id": key,
                    "field": field, "actual": row.get(field, ""),
                    "expected": expected})

        check(None not in raw and all(raw.get(k) is not None for k in SOURCE_FIELDS),
              "CSV_STRUCTURE", "Exactly 12 fields")
        check(bool(re.fullmatch(r"C[0-9]{7}", key)), "CUST_ID", "C plus seven digits")
        check(keys[key] == 1, "CUST_ID", "Unique customer ID")
        for field in ("CUST_NAME", "ADDR_LINE1", "CITY"):
            check(bool(row[field]), field, "Nonblank")
        check(row["CUST_TYPE"] in CUSTOMER_TYPES, "CUST_TYPE", "B or I")
        check(row["STATE_CD"] in STATES, "STATE_CD", "Valid US state")
        check(bool(re.fullmatch(r"[0-9]{5}(-[0-9]{4})?", row["ZIP_CD"])),
              "ZIP_CD", "ZIP or ZIP+4, as text")
        check(row["COUNTRY_CD"] == "USA", "COUNTRY_CD", "USA")
        check(row["CUST_STATUS"] in ("A", "I"), "CUST_STATUS", "A or I")

        amount = parse_money(row["CREDIT_LMT"])
        if amount is None:
            invalid_money_count += 1
        else:
            source_total += amount
        check(amount is not None and amount >= 0 and amount.as_tuple().exponent >= -2,
              "CREDIT_LMT", "Nonnegative decimal, at most two decimal places")

        try:
            if not re.fullmatch(r"[0-9]{8}", row["CREATE_DT"]):
                raise ValueError("Invalid date format")
            created = datetime.strptime(row["CREATE_DT"], "%Y%m%d").date().isoformat()
        except ValueError:
            created = ""
        check(bool(created), "CREATE_DT", "Valid YYYYMMDD date")

        if errors:
            exceptions.extend(errors)
            rejected.append({"csv_record": row_number, **{
                k: raw.get(k) for k in SOURCE_FIELDS}})
            if amount is not None:
                rejected_total += amount
            audit.append({"csv_record": row_number, "customer_id": key,
                          "disposition": "REJECTED", "exception_count": len(errors)})
            continue

        # Implement the source-to-target mapping.
        target = {
            "accountnumber": key,
            "name": row["CUST_NAME"],
            "l2dv_customertype": CUSTOMER_TYPES[row["CUST_TYPE"]],
            "address1_line1": row["ADDR_LINE1"],
            "address1_line2": row["ADDR_LINE2"] or None,
            "address1_city": row["CITY"],
            "address1_stateorprovince": row["STATE_CD"],
            "address1_postalcode": row["ZIP_CD"],
            "address1_country": "United States",
            "creditlimit": format(amount, ".2f"),
            # Staging-only columns: do not import as native Dataverse fields.
            "legacy_status_pending": row["CUST_STATUS"],
            "l2dv_legacycreated": created,
            "currency_pending": "USD",
        }
        staged.append(target)
        audit.append({"csv_record": row_number, "customer_id": key,
                      "disposition": "STAGED", "exception_count": 0})

    # Never overwrite a prior run.
    args.output.mkdir(parents=True, exist_ok=False)
    target_path = args.output / "ACCOUNT_Staging.csv"
    write_csv(target_path, TARGET_FIELDS, staged)
    write_csv(args.output / "Customer_Transformation_Exceptions.csv",
              ["csv_record", "customer_id", "field", "actual", "expected"], exceptions)
    write_csv(args.output / "Customer_Rejected.csv",
              ["csv_record", *SOURCE_FIELDS], rejected)
    write_csv(args.output / "Customer_Row_Audit.csv",
              ["csv_record", "customer_id", "disposition", "exception_count"], audit)

    # Reopen the written file to verify what was actually persisted.
    with target_path.open(encoding="utf-8-sig", newline="") as f:
        output_rows = list(csv.DictReader(f))
    output_total = sum((Decimal(r["creditlimit"]) for r in output_rows), Decimal("0"))
    count_variance = len(source_rows) - len(output_rows) - len(rejected)
    money_variance = source_total - output_total - rejected_total
    count_ok = count_variance == 0 and len(source_rows) == args.expected_count
    money_ok = money_variance == 0 and invalid_money_count == 0
    unique_ok = len({r["accountnumber"] for r in output_rows}) == len(output_rows)
    audit_ok = len(audit) == len(source_rows)
    passed = count_ok and money_ok and unique_ok and audit_ok and not exceptions

    controls = [
        ("Expected source rows", args.expected_count),
        ("Actual source rows", len(source_rows)),
        ("Staged rows", len(output_rows)),
        ("Rejected rows", len(rejected)),
        ("Field exceptions", len(exceptions)),
        ("Record count unexplained variance", count_variance),
        ("Source credit limit total (parseable values)", source_total),
        ("Staged credit limit total", output_total),
        ("Rejected credit limit total (parseable values)", rejected_total),
        ("Credit limit unexplained variance (parseable values)", money_variance),
        ("Unparseable credit values", invalid_money_count),
        ("Record accountability", "PASS" if count_ok else "FAIL"),
        ("Credit limit accountability", "PASS" if money_ok else "FAIL"),
        ("Target key uniqueness", "PASS" if unique_ok else "FAIL"),
        ("Row audit accountability", "PASS" if audit_ok else "FAIL"),
        ("Staging quality gate", "PASS" if passed else "FAIL"),
        ("Dataverse load readiness", "PENDING TARGET METADATA VERIFICATION"),
    ]
    write_csv(args.output / "Customer_Transformation_Controls.csv", ["metric", "value"],
              [dict(metric=k, value=v) for k, v in controls])
    write_csv(args.output / "Customer_Target_Pending.csv", ["item", "verification_required"], [
        {"item": "l2dv_customertype", "verification_required": "Confirm actual logical name and choice option values; staging contains labels only."},
        {"item": "l2dv_legacycreated", "verification_required": "Confirm actual logical name and Date Only behavior."},
        {"item": "legacy_status_pending", "verification_required": "Staging-only; map A/I to verified state/status transition after load."},
        {"item": "currency_pending", "verification_required": "Staging-only; resolve USD transaction currency lookup."},
        {"item": "Account columns and key", "verification_required": "Confirm writable fields, lengths, required fields and active alternate key; blank optional fields become empty CSV cells."},
    ])
    for metric, value in controls:
        print(f"{metric}: {value}")
    print("Output:", args.output.resolve())
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
