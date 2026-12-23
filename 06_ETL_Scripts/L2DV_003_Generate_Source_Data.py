"""L2DV-003: reproducible synthetic CSV extracts; Python standard library only."""
import csv
import random
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
from collections import Counter
import argparse


def money(x):
    return Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent.parent / '02_Source_Data' / 'Generated_Run_001')
    args = parser.parse_args()
    rng = random.Random(20261216)
    tables = {t: [] for t in ('CUSTOMER','CONTACT','PRODUCT','SALES_ORDER','ORDER_DETAIL','PAYMENT')}
    def add(t, **row):
        tables[t].append(row)
    def cid(i): return f'C{i:07d}'
    def pid(i): return f'P{i:07d}'
    def oid(i): return f'O{i:09d}'
    for i in range(1,1001):
        city,state,zip_code = rng.choice([('Miami','FL','33101'),('Atlanta','GA','30301'),('Austin','TX','78701')])
        add('CUSTOMER', CUST_ID=cid(i), CUST_NAME=f'Synthetic Customer {i}', CUST_TYPE='B', ADDR_LINE1=f'{i} Example Way', ADDR_LINE2='', CITY=city, STATE_CD=state, ZIP_CD=zip_code, COUNTRY_CD='USA', CREDIT_LMT=money(rng.randint(1000,50000)), CUST_STATUS='A', CREATE_DT='20200115')
    for i in range(1,1501):
        add('CONTACT', CONT_ID=f'T{i:07d}', CUST_ID=cid((i-1)%1000+1), FIRST_NAME='Contact', LAST_NAME=f'Example{i}', JOB_TITLE='Buyer', EMAIL_ADDR=f'contact{i}@example.com', PHONE_NO=f'305-555-01{i%100:02d}', PRIMARY_FLG='Y' if i<=1000 else 'N', CONT_STATUS='A', CREATE_DT='20200116')
    for i in range(1,501):
        price=money(Decimal(rng.randint(500,50000))/100)
        add('PRODUCT', PROD_ID=pid(i), PROD_NAME=f'Synthetic Product {i}', PROD_DESC='Simulated distribution item', CATEGORY_CD=rng.choice(['PKG','OFC','EQP']), UNIT_PRICE=price, UNIT_COST=money(price*Decimal('.6')), UOM_CD=rng.choice(['EA','BOX','CS']), STOCK_QTY=rng.randint(0,1000), PROD_STATUS='A', CREATE_DT='20200101')
    for i in range(1,2001):
        status='S' if i%3 else 'O'
        subtotal=money(0)
        for line in range(1,3 if i<=1000 else 2):
            p=rng.randint(1,500); price=tables['PRODUCT'][p-1]['UNIT_PRICE']; qty=rng.randint(1,20); pct=money(rng.choice([0,5,10])); disc=money(qty*price*pct/100); net=money(qty*price-disc); subtotal+=net
            add('ORDER_DETAIL', ORDER_ID=oid(i), LINE_NO=line, PROD_ID=pid(p), ORDER_QTY=qty, UNIT_PRICE=price, DISC_PCT=pct, DISC_AMT=disc, LINE_AMT=net, SHIP_QTY=qty if status=='S' else 0, LINE_STATUS=status)
        tax=money(subtotal*Decimal('.07')); ship=money(5)
        add('SALES_ORDER', ORDER_ID=oid(i), CUST_ID=cid((i-1)%1000+1), ORDER_DT='20260110', SHIP_DT='20260112' if status=='S' else '', ORDER_STATUS=status, SUBTOTAL=subtotal, TAX_AMT=tax, SHIP_AMT=ship, TOTAL_AMT=subtotal+tax+ship, CURRENCY_CD='USD')
    for i in range(1,571):
        add('PAYMENT', PAYMENT_ID=f'R{i:09d}', ORDER_ID=oid(i), PAYMENT_DT='20260115', PAYMENT_AMT=tables['SALES_ORDER'][i-1]['TOTAL_AMT'], PAYMENT_TYPE=rng.choice(['CC','CK','AC']), REFERENCE_NO=f'REF{i:06d}', PAYMENT_STATUS='P', CURRENCY_CD='USD')
    def controls(stage):
        result=[]
        for t, rows in tables.items():
            result.append(dict(stage=stage,table=t,metric='ROW_COUNT',value=len(rows)))
            for field in ('SUBTOTAL','TAX_AMT','SHIP_AMT','TOTAL_AMT','DISC_AMT','LINE_AMT','PAYMENT_AMT'):
                if field in rows[0]:
                    result.append(dict(stage=stage,table=t,metric=field,value=sum(r[field] for r in rows)))
        return result
    totals=controls('CLEAN_BASELINE')
    manifest=[]; used={t:set() for t in tables}
    def inject(rule,t,field,count,change,indices=None):
        available=[i for i in (range(len(tables[t])) if indices is None else indices) if i not in used[t]]
        for i in rng.sample(available,count):
            row=tables[t][i]; old=row[field]; new=change(row); assert old!=new
            manifest.append(dict(rule_id=rule,table=t,csv_row=i+2,field=field,original_value=old,injected_value=new))
            row[field]=new; used[t].add(i)
    inject('DQ-001','CUSTOMER','CUST_ID',5,lambda r:cid(1),range(995,1000))
    inject('DQ-002','CUSTOMER','CUST_NAME',5,lambda r:'',range(1,995))
    inject('DQ-003','CUSTOMER','STATE_CD',10,lambda r:'ZZ',range(1,995))
    inject('DQ-004','CONTACT','EMAIL_ADDR',15,lambda r:'invalid-email')
    inject('DQ-005','CONTACT','CUST_ID',5,lambda r:'C9999999')
    inject('DQ-006','PRODUCT','UNIT_PRICE',5,lambda r:-r['UNIT_PRICE'])
    inject('DQ-007','PRODUCT','PROD_STATUS',5,lambda r:'X')
    inject('DQ-008','SALES_ORDER','ORDER_DT',10,lambda r:'20260230')
    inject('DQ-009','SALES_ORDER','TOTAL_AMT',10,lambda r:r['TOTAL_AMT']+money(10))
    inject('DQ-010','ORDER_DETAIL','PROD_ID',10,lambda r:'P9999999')
    inject('DQ-011','ORDER_DETAIL','LINE_AMT',10,lambda r:r['LINE_AMT']+money(5))
    inject('DQ-012','ORDER_DETAIL','SHIP_QTY',5,lambda r:r['ORDER_QTY']+1)
    inject('DQ-013','PAYMENT','ORDER_ID',5,lambda r:'O999999999')
    inject('DQ-014','PAYMENT','PAYMENT_TYPE',5,lambda r:'XX')
    totals+=controls('RAW_EXTRACT')
    assert [len(v) for v in tables.values()]==[1000,1500,500,2000,3000,570]
    assert len(manifest)==105
    # Never overwrite an existing extract directory.
    args.output.mkdir(parents=True,exist_ok=False)
    def write(name,rows):
        with (args.output/name).open('w',encoding='utf-8',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    for t,rows in tables.items():
        write(t+'.csv',rows); print(f'{t:15} {len(rows):5,} rows | {len(rows[0])} fields')
    write('Control_Totals.csv',totals)
    write('Injection_Manifest.csv',manifest)
    print(f'Total: {sum(map(len,tables.values())):,} rows; {len(manifest)} injected defects')
    print('Output:',args.output)

if __name__=='__main__':
    main()
