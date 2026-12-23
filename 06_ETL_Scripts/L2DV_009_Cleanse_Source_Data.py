"""L2DV-009 | Controlled cleansing of synthetic legacy data, before Dataverse.
Python standard library only. Does not use Injection_Manifest.csv.
Raw files and the exception register are read-only. A new run folder is required.
"""
import argparse
import csv
import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

SCHEMA = {
    'CUSTOMER': ('CUST_ID', 'CUST_NAME', 'CUST_TYPE', 'ADDR_LINE1', 'ADDR_LINE2', 'CITY', 'STATE_CD', 'ZIP_CD', 'COUNTRY_CD', 'CREDIT_LMT', 'CUST_STATUS', 'CREATE_DT'),
    'CONTACT': ('CONT_ID', 'CUST_ID', 'FIRST_NAME', 'LAST_NAME', 'JOB_TITLE', 'EMAIL_ADDR', 'PHONE_NO', 'PRIMARY_FLG', 'CONT_STATUS', 'CREATE_DT'),
    'PRODUCT': ('PROD_ID', 'PROD_NAME', 'PROD_DESC', 'CATEGORY_CD', 'UNIT_PRICE', 'UNIT_COST', 'UOM_CD', 'STOCK_QTY', 'PROD_STATUS', 'CREATE_DT'),
    'SALES_ORDER': ('ORDER_ID', 'CUST_ID', 'ORDER_DT', 'SHIP_DT', 'ORDER_STATUS', 'SUBTOTAL', 'TAX_AMT', 'SHIP_AMT', 'TOTAL_AMT', 'CURRENCY_CD'),
    'ORDER_DETAIL': ('ORDER_ID', 'LINE_NO', 'PROD_ID', 'ORDER_QTY', 'UNIT_PRICE', 'DISC_PCT', 'DISC_AMT', 'LINE_AMT', 'SHIP_QTY', 'LINE_STATUS'),
    'PAYMENT': ('PAYMENT_ID', 'ORDER_ID', 'PAYMENT_DT', 'PAYMENT_AMT', 'PAYMENT_TYPE', 'REFERENCE_NO', 'PAYMENT_STATUS', 'CURRENCY_CD'),
}
COUNTS = dict(zip(SCHEMA,[1000,1500,500,2000,3000,570]))
KEYS = dict(zip(SCHEMA,[('CUST_ID',),('CONT_ID',),('PROD_ID',),('ORDER_ID',),('ORDER_ID','LINE_NO'),('PAYMENT_ID',)]))
EXPECTED = dict(zip((f'DQ-{i:03}' for i in range(1,15)),[5,5,10,15,5,5,5,10,10,10,10,5,5,5]))
STATES = set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split())

REGISTER_FIELDS = ('rule_id','table','csv_row','record_key','field','actual_value','expected')
REPAIR_RULES = {'DQ-004','DQ-009','DQ-011'}
FINANCIAL = ('SUBTOTAL','TAX_AMT','SHIP_AMT','TOTAL_AMT','DISC_AMT','LINE_AMT','PAYMENT_AMT')

def money(value):
    return Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def read(path, expected):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != tuple(expected):
            raise ValueError(f'Unexpected columns: {path}')
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f'Malformed CSV row: {path}')
        return rows

def write(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

def key(table, row):
    return '|'.join(row[f] for f in KEYS[table])

def valid_date(value):
    try:
        return bool(re.fullmatch(r'\d{8}', value)) and bool(datetime.strptime(value, '%Y%m%d'))
    except ValueError:
        return False

def profile(data):
    """Independently evaluate the existing 14 rules and relationship checks."""
    issues = set()
    ids = {t: {r[KEYS[t][0]].strip() for r in rows} for t, rows in data.items()}
    sums = defaultdict(Decimal)
    for t, rows in data.items():
        seen = set()
        for i, r in enumerate(rows):
            def check(condition, rule, field):
                if condition:
                    issues.add((rule,t,i,field))
            k = tuple(r[f].strip() for f in KEYS[t])
            check(k in seen, 'DQ-001' if t == 'CUSTOMER' else 'PK-001', KEYS[t][0])
            seen.add(k)
            if t == 'CUSTOMER':
                check(not r['CUST_NAME'].strip(),'DQ-002','CUST_NAME')
                check(r['STATE_CD'] not in STATES,'DQ-003','STATE_CD')
            elif t == 'CONTACT':
                check(bool(r['EMAIL_ADDR'].strip()) and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',r['EMAIL_ADDR']),'DQ-004','EMAIL_ADDR')
                check(r['CUST_ID'].strip() not in ids['CUSTOMER'],'DQ-005','CUST_ID')
            elif t == 'PRODUCT':
                check(Decimal(r['UNIT_PRICE'])<0,'DQ-006','UNIT_PRICE')
                check(r['PROD_STATUS'] not in ('A','I'),'DQ-007','PROD_STATUS')
            elif t == 'SALES_ORDER':
                check(not valid_date(r['ORDER_DT']),'DQ-008','ORDER_DT')
                check(Decimal(r['TOTAL_AMT']) != sum(Decimal(r[f]) for f in ('SUBTOTAL','TAX_AMT','SHIP_AMT')),'DQ-009','TOTAL_AMT')
                check(r['CUST_ID'].strip() not in ids['CUSTOMER'],'FK-001','CUST_ID')
            elif t == 'ORDER_DETAIL':
                check(r['PROD_ID'].strip() not in ids['PRODUCT'],'DQ-010','PROD_ID')
                check(Decimal(r['LINE_AMT']) != Decimal(r['ORDER_QTY'])*Decimal(r['UNIT_PRICE'])-Decimal(r['DISC_AMT']),'DQ-011','LINE_AMT')
                check(int(r['SHIP_QTY'])>int(r['ORDER_QTY']),'DQ-012','SHIP_QTY')
                check(r['ORDER_ID'].strip() not in ids['SALES_ORDER'],'FK-002','ORDER_ID')
                if r['LINE_STATUS'] != 'C':
                    sums[r['ORDER_ID']] += Decimal(r['LINE_AMT'])
            elif t == 'PAYMENT':
                check(r['ORDER_ID'].strip() not in ids['SALES_ORDER'],'DQ-013','ORDER_ID')
                check(r['PAYMENT_TYPE'] not in ('CC','CK','AC'),'DQ-014','PAYMENT_TYPE')
    for i,r in enumerate(data['SALES_ORDER']):
        if Decimal(r['SUBTOTAL']) != sums[r['ORDER_ID']]:
            issues.add(('BR-003','SALES_ORDER',i,'SUBTOTAL'))
    return issues

def main():
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=root/'02_Source_Data'/'Generated_Run_001')
    parser.add_argument('--exceptions', type=Path, default=root/'03_Data_Profiling'/'Profiling_Run_001'/'L2DV_006_Exception_Register.csv')
    parser.add_argument('--output', type=Path, default=root/'06_ETL_Scripts'/'Cleansing_Run_001')
    a = parser.parse_args()
    if a.output.exists():
        raise FileExistsError(f'Output already exists; choose a new --output folder: {a.output}')
    raw = {t: read(a.source/(t+'.csv'), fields) for t, fields in SCHEMA.items()}
    if any(len(raw[t]) != COUNTS[t] for t in SCHEMA):
        raise ValueError('Unexpected source record counts; stop and investigate.')
    register = read(a.exceptions, REGISTER_FIELDS)
    registered = set()
    for e in register:
        t,i,f = e['table'],int(e['csv_row'])-2,e['field']
        if t not in raw or not 0 <= i < len(raw[t]) or f not in SCHEMA[t]:
            raise ValueError(f'Invalid register reference: {e}')
        r = raw[t][i]
        if key(t,r) != e['record_key'] or r[f] != e['actual_value']:
            raise ValueError(f'Stale exception register: {t} row {i+2}')
        registered.add((e['rule_id'],t,i,f))
    if len(registered)!=len(register) or registered!=profile(raw):
        raise ValueError('Exception register does not match independent source checks. Re-profile before cleansing.')
    data = {t:[r.copy() for r in rows] for t,rows in raw.items()}
    blocked = defaultdict(set)
    corrections = []
    def quarantine(t,i,reason):
        blocked[t,i].add(reason)
    def repair(t,i,field,value,rule):
        old = data[t][i][field]
        if old != value:
            data[t][i][field] = value
            corrections.append(dict(table=t,csv_row=i+2,record_key=key(t,raw[t][i]),field=field,old_value=old,new_value=value,rule_id=rule))
    for rule,t,i,field in sorted(registered):
        if rule not in REPAIR_RULES and rule != 'BR-003':
            quarantine(t,i,rule)
    # All occurrences of a duplicate key, including the first, are ambiguous.
    for t,rows in data.items():
        freq = Counter(key(t,r).strip() for r in rows)
        for i,r in enumerate(rows):
            if freq[key(t,r).strip()] > 1:
                quarantine(t,i,'AMBIGUOUS_KEY')
    # Repair line amounts from validated inputs before checking headers.
    for rule,t,i,field in sorted(registered):
        if (t,i) in blocked:
            continue
        r = data[t][i]
        if rule == 'DQ-004':
            repair(t,i,field,'',rule)
        elif rule == 'DQ-011':
            qty,price,pct,discount = (Decimal(r[f]) for f in ('ORDER_QTY','UNIT_PRICE','DISC_PCT','DISC_AMT'))
            if qty<=0 or price<0 or not 0<=pct<=100 or discount!=money(qty*price*pct/100):
                quarantine(t,i,'UNVERIFIED_LINE_COMPONENTS')
            else:
                repair(t,i,field,str(money(qty*price-discount)),rule)
        elif rule == 'DQ-009':
            parts = [Decimal(r[f]) for f in ('SUBTOTAL','TAX_AMT','SHIP_AMT')]
            if min(parts)<0 or parts[1]!=money(parts[0]*Decimal('.07')):
                quarantine(t,i,'UNVERIFIED_HEADER_COMPONENTS')
            else:
                repair(t,i,field,str(money(sum(parts))),rule)
    # Cascade until all dependencies stabilize. Never migrate a partial order.
    while True:
        before = len(blocked)
        customers = {r['CUST_ID'] for i,r in enumerate(data['CUSTOMER']) if ('CUSTOMER',i) not in blocked}
        products = {r['PROD_ID'] for i,r in enumerate(data['PRODUCT']) if ('PRODUCT',i) not in blocked}
        for t in ('CONTACT','SALES_ORDER'):
            for i,r in enumerate(data[t]):
                if r['CUST_ID'] not in customers:
                    quarantine(t,i,'CUSTOMER_NOT_ACCEPTED')
        for i,r in enumerate(data['ORDER_DETAIL']):
            if r['PROD_ID'] not in products:
                quarantine('ORDER_DETAIL',i,'PRODUCT_NOT_ACCEPTED')
        damaged = {r['ORDER_ID'] for i,r in enumerate(data['ORDER_DETAIL']) if ('ORDER_DETAIL',i) in blocked}
        sums = defaultdict(Decimal)
        line_counts = Counter()
        for i,r in enumerate(data['ORDER_DETAIL']):
            if ('ORDER_DETAIL',i) not in blocked:
                line_counts[r['ORDER_ID']] += 1
                if r['LINE_STATUS']!='C':
                    sums[r['ORDER_ID']] += Decimal(r['LINE_AMT'])
        for i,r in enumerate(data['SALES_ORDER']):
            if r['ORDER_ID'] in damaged:
                quarantine('SALES_ORDER',i,'INCOMPLETE_ORDER')
            if ('SALES_ORDER',i) not in blocked and (not line_counts[r['ORDER_ID']] or Decimal(r['SUBTOTAL'])!=sums[r['ORDER_ID']]):
                quarantine('SALES_ORDER',i,'UNRESOLVED_HEADER_DETAIL')
        orders = {r['ORDER_ID']:r for i,r in enumerate(data['SALES_ORDER']) if ('SALES_ORDER',i) not in blocked}
        for t in ('ORDER_DETAIL','PAYMENT'):
            for i,r in enumerate(data[t]):
                if r['ORDER_ID'] not in orders:
                    quarantine(t,i,'ORDER_NOT_ACCEPTED')
        if len(blocked)==before:
            break
    # Preserve valid partial payments; reject groups that exceed their order total.
    payment_groups = defaultdict(list)
    for i,r in enumerate(data['PAYMENT']):
        if ('PAYMENT',i) not in blocked:
            order = orders[r['ORDER_ID']]
            if Decimal(r['PAYMENT_AMT'])<=0 or r['CURRENCY_CD']!=order['CURRENCY_CD'] or not valid_date(r['PAYMENT_DT']) or r['PAYMENT_DT']<order['ORDER_DT']:
                quarantine('PAYMENT',i,'INVALID_PAYMENT_COMPONENTS')
            elif r['PAYMENT_STATUS']=='P':
                payment_groups[r['ORDER_ID']].append(i)
    for order_id,indices in payment_groups.items():
        if sum(Decimal(data['PAYMENT'][i]['PAYMENT_AMT']) for i in indices)>Decimal(orders[order_id]['TOTAL_AMT']):
            for i in indices:
                quarantine('PAYMENT',i,'POSTED_PAYMENTS_EXCEED_TOTAL')
    accepted = {t:[r for i,r in enumerate(rows) if (t,i) not in blocked] for t,rows in data.items()}
    remaining = profile(accepted)
    if remaining:
        raise ValueError(f'Accepted records still violate {len(remaining)} profiling checks. No output written.')
    # Only report corrections actually applied to accepted records.
    applied = [c for c in corrections if (c['table'],c['csv_row']-2) not in blocked]
    corrected = {(c['table'],c['csv_row']-2) for c in applied}
    rule_refs = defaultdict(set)
    for rule,t,i,f in registered:
        rule_refs[t,i].add(rule)
    disposition=[]; summary=[]; totals=[]
    for t,rows in raw.items():
        rejected = [r for i,r in enumerate(rows) if (t,i) in blocked]
        for i,r in enumerate(rows):
            status = 'QUARANTINED' if (t,i) in blocked else 'ACCEPTED_CORRECTED' if (t,i) in corrected else 'ACCEPTED_UNCHANGED'
            disposition.append(dict(table=t,csv_row=i+2,record_key=key(t,r),disposition=status,profiling_rules=';'.join(sorted(rule_refs[t,i])),quarantine_reasons=';'.join(sorted(blocked.get((t,i),set())))))
        nc = sum((t,i) in corrected for i in range(len(rows)))
        summary.append(dict(table=t,raw_rows=len(rows),accepted_rows=len(accepted[t]),quarantined_rows=len(rejected),corrected_accepted_rows=nc,unchanged_accepted_rows=len(accepted[t])-nc,unaccounted_rows=len(rows)-len(accepted[t])-len(rejected)))
        for f in FINANCIAL:
            if f not in SCHEMA[t]:
                continue
            raw_sum = sum((Decimal(r[f]) for r in rows),Decimal(0))
            rejected_sum = sum((Decimal(r[f]) for r in rejected),Decimal(0))
            delta = sum((Decimal(c['new_value'])-Decimal(c['old_value']) for c in applied if c['table']==t and c['field']==f),Decimal(0))
            accept_sum = sum((Decimal(r[f]) for r in accepted[t]),Decimal(0))
            residual = raw_sum-rejected_sum+delta-accept_sum
            if residual:
                raise ValueError(f'Unexplained financial variance: {t}.{f}')
            totals.append(dict(table=t,metric=f,raw_total=raw_sum,quarantined_raw_total=rejected_sum,accepted_correction_delta=delta,accepted_total=accept_sum,unexplained_variance=residual))
    a.output.mkdir(parents=True,exist_ok=False)
    for t,rows in raw.items():
        write(a.output/'Cleansed'/f'{t}.csv',SCHEMA[t],accepted[t])
        write(a.output/'Quarantine'/f'{t}.csv',SCHEMA[t],[r for i,r in enumerate(rows) if (t,i) in blocked])
    write(a.output/'Row_Disposition.csv',list(disposition[0]),disposition)
    write(a.output/'Correction_Audit.csv',['table','csv_row','record_key','field','old_value','new_value','rule_id'],applied)
    write(a.output/'Cleansing_Summary.csv',list(summary[0]),summary)
    write(a.output/'Cleansing_Control_Totals.csv',list(totals[0]),totals)
    print('Independent exception register verification: PASS',len(registered))
    print(f'{"TABLE":15} {"RAW":>6} {"ACCEPTED":>9} {"QUARANTINE":>11} {"CORRECTED":>10}')
    for r in summary:
        print(f"{r['table']:15} {r['raw_rows']:6,} {r['accepted_rows']:9,} {r['quarantined_rows']:11,} {r['corrected_accepted_rows']:10,}")
    print('Total source rows:',sum(COUNTS.values()))
    print('Accepted rows:',sum(map(len,accepted.values())))
    print('Quarantined rows:',len(blocked))
    print('Corrected accepted rows:',len(corrected))
    print('Remaining profiling exceptions in accepted data: 0')
    print('Record accountability: PASS')
    print('Financial accountability: PASS (zero unexplained variance)')
    print('Output:',a.output)

if __name__ == '__main__':
    main()
