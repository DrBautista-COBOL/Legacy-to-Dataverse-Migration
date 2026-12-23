"""Independent, read-only source-to-staging Customer reconciliation."""
import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


def read_records(path, key_field, amount_field, side, issues):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        header = reader.fieldnames or []
        if len(header) != len(set(header)) or not {key_field, amount_field} <= set(header):
            raise ValueError(f"{side}: invalid or incomplete CSV header")
        records = list(reader)

    grouped = defaultdict(list)
    total = Decimal("0")
    invalid_amounts = 0
    for index, row in enumerate(records, start=2):
        key = (row.get(key_field) or "").strip()
        if None in row or any(v is None for v in row.values()):
            issues.append((side, key, "INVALID_ROW", f"CSV record {index}: malformed"))
        if not key:
            issues.append((side, key, "BLANK_KEY", f"CSV record {index}"))
        try:
            amount = Decimal(row.get(amount_field) or "")
            if not amount.is_finite():
                raise InvalidOperation
            total += amount
        except (InvalidOperation, ValueError):
            amount = None
            invalid_amounts += 1
            issues.append((side, key, "INVALID_AMOUNT", f"CSV record {index}: {row.get(amount_field)}"))
        grouped[key].append(amount)
    for key, amounts in grouped.items():
        if len(amounts) > 1:
            issues.append((side, key, "DUPLICATE_KEY", f"{len(amounts)} occurrences"))
    return records, grouped, total, invalid_amounts


def main():
    root = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=root / "Cleansing_Run_001" / "Cleansed" / "CUSTOMER.csv")
    p.add_argument("--target", type=Path, default=root / "Transformation_Run_001" / "ACCOUNT_Staging.csv")
    p.add_argument("--output", type=Path, default=root / "Validation_Run_001")
    p.add_argument("--expected-count", type=int, default=979)
    p.add_argument("--expected-total", type=Decimal, default=Decimal("25086415.00"))
    a = p.parse_args()
    issues = []
    sr, si, st, sbad = read_records(a.source, "CUST_ID", "CREDIT_LMT", "SOURCE", issues)
    tr, ti, tt, tbad = read_records(a.target, "accountnumber", "creditlimit", "TARGET", issues)
    sk, tk = set(si), set(ti)
    for key in sorted(sk - tk):
        issues.append(("TARGET", key, "MISSING_TARGET", "Source key not found in staging"))
    for key in sorted(tk - sk):
        issues.append(("TARGET", key, "UNEXPECTED_TARGET", "Staging key not found in source"))
    compared = 0
    for key in sorted((sk & tk) - {""}):
        if len(si[key]) != 1 or len(ti[key]) != 1:
            continue
        x, y = si[key][0], ti[key][0]
        if x is None or y is None:
            continue
        compared += 1
        if x != y:
            issues.append(("BOTH", key, "CREDIT_LIMIT_MISMATCH", f"Source={x}; target={y}; variance={x-y}"))
    if len(sr) != a.expected_count or len(tr) != a.expected_count:
        issues.append(("BOTH", "", "COUNT_CONTROL", f"Expected {a.expected_count}; source={len(sr)}; target={len(tr)}"))
    if sbad or tbad or st != a.expected_total or tt != a.expected_total:
        issues.append(("BOTH", "", "AMOUNT_CONTROL", f"Expected={a.expected_total}; source={st}; target={tt}; invalid amounts={sbad+tbad}"))
    counts = Counter(x[2] for x in issues)
    metrics = [
        ("Source records", len(sr)), ("Target records", len(tr)),
        ("Count variance (source minus target)", len(sr)-len(tr)),
        ("Source credit limit total (parseable)", st),
        ("Target credit limit total (parseable)", tt),
        ("Financial variance (parseable)", st-tt),
        ("Missing target keys", counts["MISSING_TARGET"]),
        ("Unexpected target keys", counts["UNEXPECTED_TARGET"]),
        ("Duplicate source keys", sum(len(v)>1 for v in si.values())),
        ("Duplicate target keys", sum(len(v)>1 for v in ti.values())),
        ("Customer credit limits compared", compared),
        ("Customer credit limit mismatches", counts["CREDIT_LIMIT_MISMATCH"]),
        ("Total discrepancies", len(issues)),
        ("Independent reconciliation", "PASS" if not issues else "FAIL"),
    ]
    # Never overwrite prior reports or modify source/target files.
    a.output.mkdir(parents=True, exist_ok=False)
    with (a.output / "Customer_Independent_Discrepancies.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["side", "customer_id", "rule", "details"]); w.writerows(issues)
    with (a.output / "Customer_Independent_Controls.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["metric", "value"]); w.writerows(metrics)
    for k,v in metrics:
        print(f"{k}: {v}")
    print("Output:", a.output.resolve())
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
