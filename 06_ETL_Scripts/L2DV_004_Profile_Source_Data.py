"""Independent profiling of L2DV synthetic extracts. Standard library only."""
import csv, re, argparse
from pathlib import Path
from collections import Counter, defaultdict
from decimal import Decimal as D
from datetime import datetime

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

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f); return r.fieldnames,list(r)

def write(path, fields, rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def valid_date(s):
    try: return bool(re.fullmatch(r'\d{8}',s)) and bool(datetime.strptime(s,'%Y%m%d'))
    except ValueError: return False

def main():
    root=Path(__file__).resolve().parent.parent
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,default=root/'02_Source_Data'/'Generated_Run_001')
    p.add_argument('--output',type=Path,default=root/'03_Data_Profiling'/'Profiling_Run_001')
    a=p.parse_args(); tables={}; issues=[]; controls=[]
    for t,fields in SCHEMA.items():
        header,rows=read(a.source/(t+'.csv'))
        if tuple(header or [])!=fields or any(None in r or None in r.values() for r in rows):
            raise ValueError(f'{t}: unexpected CSV structure; profiling stopped')
        tables[t]=rows
        print(f'{t:15} {len(rows):5,} rows | {len(fields)} fields | count {"PASS" if len(rows)==COUNTS[t] else "FAIL"}')
    def flag(rule,t,i,field,expected):
        r=tables[t][i]; issues.append(dict(rule_id=rule,table=t,csv_row=i+2,record_key='|'.join(r[k] for k in KEYS[t]),field=field,actual_value=r[field],expected=expected))
    ids={t:{r[KEYS[t][0]].strip() for r in rows} for t,rows in tables.items()}
    seen=set(); line_sums=defaultdict(D)
    for t,rows in tables.items():
        seen.clear()
        for i,r in enumerate(rows):
            key=tuple(r[k].strip() for k in KEYS[t])
            if key in seen: flag('DQ-001' if t=='CUSTOMER' else 'PK-001',t,i,KEYS[t][0],'Unique key')
            seen.add(key)
            def check(b,rule,field,expected):
                if b: flag(rule,t,i,field,expected)
            if t=='CUSTOMER':
                check(not r['CUST_NAME'].strip(),'DQ-002','CUST_NAME','Nonblank')
                check(r['STATE_CD'] not in STATES,'DQ-003','STATE_CD','US state code')
            elif t=='CONTACT':
                check(bool(r['EMAIL_ADDR'].strip()) and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',r['EMAIL_ADDR']),'DQ-004','EMAIL_ADDR','Basic email syntax')
                check(r['CUST_ID'].strip() not in ids['CUSTOMER'],'DQ-005','CUST_ID','Existing customer')
            elif t=='PRODUCT':
                check(D(r['UNIT_PRICE'])<0,'DQ-006','UNIT_PRICE','Nonnegative')
                check(r['PROD_STATUS'] not in ('A','I'),'DQ-007','PROD_STATUS','A or I')
            elif t=='SALES_ORDER':
                check(not valid_date(r['ORDER_DT']),'DQ-008','ORDER_DT','Valid YYYYMMDD')
                total=sum(D(r[k]) for k in ('SUBTOTAL','TAX_AMT','SHIP_AMT'))
                check(D(r['TOTAL_AMT'])!=total,'DQ-009','TOTAL_AMT',str(total))
                check(r['CUST_ID'].strip() not in ids['CUSTOMER'],'FK-001','CUST_ID','Existing customer')
            elif t=='ORDER_DETAIL':
                check(r['PROD_ID'].strip() not in ids['PRODUCT'],'DQ-010','PROD_ID','Existing product')
                net=D(r['ORDER_QTY'])*D(r['UNIT_PRICE'])-D(r['DISC_AMT'])
                check(D(r['LINE_AMT'])!=net,'DQ-011','LINE_AMT',str(net))
                check(int(r['SHIP_QTY'])>int(r['ORDER_QTY']),'DQ-012','SHIP_QTY','At most '+r['ORDER_QTY'])
                check(r['ORDER_ID'].strip() not in ids['SALES_ORDER'],'FK-002','ORDER_ID','Existing order')
                line_sums[r['ORDER_ID']]+=D(r['LINE_AMT'])
            elif t=='PAYMENT':
                check(r['ORDER_ID'].strip() not in ids['SALES_ORDER'],'DQ-013','ORDER_ID','Existing order')
                check(r['PAYMENT_TYPE'] not in ('CC','CK','AC'),'DQ-014','PAYMENT_TYPE','CC, CK or AC')
    for i,r in enumerate(tables['SALES_ORDER']):
        total=line_sums[r['ORDER_ID']]
        if D(r['SUBTOTAL'])!=total: flag('BR-003','SALES_ORDER',i,'SUBTOTAL',str(total))
    # Persist independent findings before opening the manifest.
    a.output.mkdir(parents=True,exist_ok=False)
    write(a.output/'L2DV_006_Exception_Register.csv',['rule_id','table','csv_row','record_key','field','actual_value','expected'],issues)
    counts=Counter(r['rule_id'] for r in issues)
    summary=[dict(rule_id=k,planned_injections=EXPECTED.get(k,0),detected_exceptions=counts[k]) for k in sorted(EXPECTED.keys()|counts.keys())]
    write(a.output/'Profiling_Summary.csv',['rule_id','planned_injections','detected_exceptions'],summary)
    _,baseline=read(a.source/'Control_Totals.csv')
    ref={(r['stage'],r['table'],r['metric']):D(r['value']) for r in baseline}
    for t,rows in tables.items():
        metrics={'ROW_COUNT':D(len(rows))}
        for field in ('SUBTOTAL','TAX_AMT','SHIP_AMT','TOTAL_AMT','DISC_AMT','LINE_AMT','PAYMENT_AMT'):
            if field in SCHEMA[t]: metrics[field]=sum((D(r[field]) for r in rows),D(0))
        for metric,actual in metrics.items():
            clean=ref['CLEAN_BASELINE',t,metric]; raw=ref['RAW_EXTRACT',t,metric]
            controls.append(dict(table=t,metric=metric,clean_baseline=clean,reported_raw=raw,independent_raw=actual,raw_variance=actual-raw,clean_variance=actual-clean))
    write(a.output/'Financial_Reconciliation.csv',['table','metric','clean_baseline','reported_raw','independent_raw','raw_variance','clean_variance'],controls)
    _,manifest=read(a.source/'Injection_Manifest.csv')
    def signature(r): return (r['rule_id'],r['table'],int(r['csv_row']),r['field'])
    found={signature(r) for r in issues}; planned={signature(r) for r in manifest}
    comparison=[dict(rule_id=k[0],table=k[1],csv_row=k[2],field=k[3],result='MATCHED' if k in found and k in planned else 'ADDITIONAL' if k in found else 'MISSED') for k in sorted(found|planned)]
    write(a.output/'Manifest_Comparison.csv',['rule_id','table','csv_row','field','result'],comparison)
    print('\nIndependent exceptions:',len(issues))
    print('Injected defects detected:',len(found&planned),'/',len(planned))
    print('Additional findings:',len(found-planned))
    print('Missed injections:',len(planned-found))
    print('Raw control totals:', 'PASS' if all(r['raw_variance']==0 for r in controls) else 'FAIL')
    print('Output:',a.output)

if __name__=='__main__': main()
