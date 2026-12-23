"""Independently verify each Customer staging field against the source mapping.
No input files are modified. This checks staging values, not Dataverse metadata.
"""
import argparse
import csv
from collections import defaultdict, Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def expected_date(value):
    if len(value) != 8 or not value.isascii() or not value.isdigit():
        raise ValueError("Expected YYYYMMDD")
    return date(int(value[:4]), int(value[4:6]), int(value[6:])).isoformat()


def money(value):
    v = Decimal(value)
    if not v.is_finite():
        raise ValueError("Invalid monetary value")
    return v


# Independent rules derived from the mapping, not the transformation script.
# Each tuple: source column, staging column, expected-value function.
RULES = [
    ("CUST_ID", "accountnumber", str.strip),
    ("CUST_NAME", "name", str.strip),
    ("CUST_TYPE", "l2dv_customertype", lambda v: {"B": "Business", "I": "Individual"}[v.strip()]),
    ("ADDR_LINE1", "address1_line1", str.strip),
    ("ADDR_LINE2", "address1_line2", str.strip),
    ("CITY", "address1_city", str.strip),
    ("STATE_CD", "address1_stateorprovince", str.strip),
    ("ZIP_CD", "address1_postalcode", str.strip),
    ("COUNTRY_CD", "address1_country", lambda v: {"USA": "United States"}[v.strip()]),
    ("CREDIT_LMT", "creditlimit", lambda v: money(v.strip())),
    ("CUST_STATUS", "legacy_status_pending", str.strip),
    ("CREATE_DT", "l2dv_legacycreated", lambda v: expected_date(v.strip())),
    (None, "currency_pending", lambda _: "USD"),
]


def read_grouped(path, key, fields, side, issues):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        header = reader.fieldnames or []
        if len(header) != len(set(header)) or not set(fields).issubset(header):
            raise ValueError(f"{side}: missing fields or duplicate header")
        extra = set(header) - set(fields)
        for field in sorted(extra):
            issues.append(("", field, "UNMAPPED_FIELD", "", side, "Unexpected column"))
        groups = defaultdict(list)
        for i, r in enumerate(reader, 2):
            k = (r.get(key) or "").strip()
            if None in r or any(v is None for v in r.values()):
                issues.append((k, "", "MALFORMED_ROW", "", side, f"CSV record {i}"))
            if not k:
                issues.append((k, key, "BLANK_KEY", "Nonblank", "", side))
            groups[k].append(r)
        return groups


def main():
    root = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=root / "Cleansing_Run_001" / "Cleansed" / "CUSTOMER.csv")
    p.add_argument("--target", type=Path, default=root / "Transformation_Run_001" / "ACCOUNT_Staging.csv")
    p.add_argument("--output", type=Path, default=root / "Field_Validation_Run_001")
    p.add_argument("--expected-count", type=int, default=979)
    a = p.parse_args()
    issues = []
    src = read_grouped(a.source, "CUST_ID", [s for s,t,f in RULES if s], "SOURCE", issues)
    tgt = read_grouped(a.target, "accountnumber", [t for s,t,f in RULES], "TARGET", issues)
    nsrc, ntgt = sum(map(len,src.values())), sum(map(len,tgt.values()))
    if nsrc != a.expected_count or ntgt != a.expected_count:
        issues.append(("", "", "COUNT_MISMATCH", str(a.expected_count), f"source={nsrc}; target={ntgt}", ""))
    for k in sorted(src.keys()-tgt.keys()):
        issues.append((k, "accountnumber", "MISSING_TARGET", k, "", ""))
    for k in sorted(tgt.keys()-src.keys()):
        issues.append((k, "accountnumber", "UNEXPECTED_TARGET", "", k, ""))
    for label, group in (("SOURCE",src),("TARGET",tgt)):
        for k, rows in group.items():
            if len(rows) != 1:
                issues.append((k,"","DUPLICATE_KEY","1",str(len(rows)),label))
    checks, matches, mismatches = Counter(), Counter(), Counter()
    compared = 0
    for k in sorted((src.keys() & tgt.keys()) - {""}):
        if len(src[k]) != 1 or len(tgt[k]) != 1:
            continue
        s,t = src[k][0],tgt[k][0]
        compared += 1
        for sf,tf,transform in RULES:
            checks[tf] += 1
            actual = t.get(tf)
            source_value = s.get(sf) if sf else ""
            try:
                expected = transform(source_value)
                actual_value = money(actual) if tf == "creditlimit" else actual
                if expected == actual_value:
                    matches[tf] += 1
                else:
                    mismatches[tf] += 1
                    issues.append((k,tf,"VALUE_MISMATCH",str(expected),actual,source_value))
            except (ValueError, TypeError, KeyError, AttributeError, InvalidOperation) as exc:
                mismatches[tf] += 1
                issues.append((k,tf,"RULE_ERROR","Valid transformation",actual,f"{source_value}: {exc}"))
    passed = not issues and compared == a.expected_count and sum(checks.values()) == a.expected_count*len(RULES)
    a.output.mkdir(parents=True, exist_ok=False)
    with (a.output/"Customer_Field_Discrepancies.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["customer_id","target_field","rule","expected","actual","source_or_detail"]); w.writerows(issues)
    with (a.output/"Customer_Field_Controls.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["source_field","staging_field","checks","matches","mismatches"])
        for sf,tf,_ in RULES:
            w.writerow([sf or "CONSTANT_USD",tf,checks[tf],matches[tf],mismatches[tf]])
    print("Source records:", nsrc)
    print("Target records:", ntgt)
    print("Customer records compared:", compared)
    print("Source-derived fields:", len(RULES)-1)
    print("Additional staging constant fields:", 1)
    print("Field comparisons:", sum(checks.values()))
    print("Matching values:", sum(matches.values()))
    print("Field mismatches:", sum(mismatches.values()))
    print("Total discrepancies:", len(issues))
    print("Independent field validation:", "PASS" if passed else "FAIL")
    print("Dataverse metadata verification: PENDING")
    print("Output:", a.output.resolve())
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
