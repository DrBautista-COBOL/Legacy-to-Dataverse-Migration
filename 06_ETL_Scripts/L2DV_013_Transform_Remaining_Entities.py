"""Prepare five Dataverse staging entities from cleansed synthetic source data.
No Dataverse connection. Provisional column names and legacy lookup keys.
Any exception blocks release of the entire batch; no silent corrections.
"""
import csv
import re
import argparse
from pathlib import Path
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from collections import Counter, defaultdict

COUNTS = {"CONTACT":1467,"PRODUCT":490,"SALES_ORDER":1880,"ORDER_DETAIL":2819,"PAYMENT":527}
KEYS = {"CONTACT":("CONT_ID",),"PRODUCT":("PROD_ID",),"SALES_ORDER":("ORDER_ID",),"ORDER_DETAIL":("ORDER_ID","LINE_NO"),"PAYMENT":("PAYMENT_ID",)}
FILES = {"CONTACT":"CONTACT_Staging.csv","PRODUCT":"PRODUCT_Staging.csv","SALES_ORDER":"SALES_ORDER_Staging.csv","ORDER_DETAIL":"ORDER_DETAIL_Staging.csv","PAYMENT":"PAYMENT_Staging.csv"}
D = Decimal
CENT = D("0.01")

def required(v):
    v=v.strip()
    if not v: raise ValueError("Required value missing")
    return v

def opt(v): return v.strip()
def code(pattern):
    def f(v):
        v=required(v)
        if not re.fullmatch(pattern,v): raise ValueError("Invalid identifier")
        return v
    return f

def choice(mapping): return lambda v: mapping[required(v)]
def dt(v):
    v=required(v)
    if not re.fullmatch(r"[0-9]{8}",v): raise ValueError("Expected YYYYMMDD")
    return date(int(v[:4]),int(v[4:6]),int(v[6:])).isoformat()
def optional_date(v): return dt(v) if v.strip() else ""
def decimal(v):
    n=D(required(v))
    if not n.is_finite(): raise ValueError("Nonfinite amount")
    return n
def money(v):
    n=decimal(v)
    if n<0 or n!=n.quantize(CENT): raise ValueError("Nonnegative amount with cent precision required")
    return format(n,'.2f')
def positive_money(v):
    n=money(v)
    if D(n)<=0: raise ValueError("Positive payment required")
    return n
def percentage(v):
    n=decimal(v)
    if not 0<=n<=100: raise ValueError("Percentage outside 0–100")
    return format(n,'f')
def integer(v,minimum=0):
    n=int(required(v))
    if n<minimum: raise ValueError("Integer outside permitted range")
    return str(n)
def positive(v): return integer(v,1)
def email(v):
    v=opt(v)
    if v and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",v): raise ValueError("Invalid email")
    return v
C=code(r"C[0-9]{7}"); P=code(r"P[0-9]{7}"); O=code(r"O[0-9]{9}")
STATUS=choice({"A":"A","I":"I"})
ORDERSTATUS=choice({"O":"Open","S":"Shipped","C":"Cancelled"})
USD=choice({"USD":"USD"})
# Source field, target staging field, transformation.
MAP={
"CONTACT":[("CONT_ID","l2dv_contactid",code(r"T[0-9]{7}")),("CUST_ID","parent_accountnumber_pending",C),("FIRST_NAME","firstname",required),("LAST_NAME","lastname",required),("JOB_TITLE","jobtitle",opt),("EMAIL_ADDR","emailaddress1",email),("PHONE_NO","telephone1",opt),("PRIMARY_FLG","l2dv_primaryflag",choice({"Y":"true","N":"false"})),("CONT_STATUS","legacy_status_pending",STATUS),("CREATE_DT","l2dv_legacycreated",dt)],
"PRODUCT":[("PROD_ID","productnumber",P),("PROD_NAME","name",required),("PROD_DESC","description",opt),("CATEGORY_CD","l2dv_category",choice({"PKG":"Packaging","OFC":"Office","EQP":"Equipment"})),("UNIT_PRICE","price",money),("UNIT_COST","standardcost",money),("UOM_CD","unit_code_pending",choice({"EA":"EA","BOX":"BOX","CS":"CS"})),("STOCK_QTY","quantityonhand",integer),("PROD_STATUS","legacy_status_pending",STATUS),("CREATE_DT","l2dv_legacycreated",dt)],
"SALES_ORDER":[("ORDER_ID","l2dv_orderid",O),("CUST_ID","customer_accountnumber_pending",C),("ORDER_DT","l2dv_orderdate",dt),("SHIP_DT","l2dv_shipdate",optional_date),("ORDER_STATUS","l2dv_orderstatus",ORDERSTATUS),("SUBTOTAL","l2dv_sourcesubtotal",money),("TAX_AMT","l2dv_sourcetax",money),("SHIP_AMT","freightamount",money),("TOTAL_AMT","l2dv_sourcetotal",money),("CURRENCY_CD","currency_pending",USD)],
"ORDER_DETAIL":[("ORDER_ID","order_legacyid_pending",O),("LINE_NO","l2dv_lineno",positive),("PROD_ID","productnumber_pending",P),("ORDER_QTY","quantity",positive),("UNIT_PRICE","priceperunit",money),("DISC_PCT","l2dv_discountpct",percentage),("DISC_AMT","manualdiscountamount",money),("LINE_AMT","l2dv_sourcelineamount",money),("SHIP_QTY","l2dv_shipqty",integer),("LINE_STATUS","l2dv_linestatus",ORDERSTATUS)],
"PAYMENT":[("PAYMENT_ID","l2dv_paymentid",code(r"R[0-9]{9}")),("ORDER_ID","order_legacyid_pending",O),("PAYMENT_DT","l2dv_paymentdate",dt),("PAYMENT_AMT","l2dv_amount",positive_money),("PAYMENT_TYPE","l2dv_method",choice({"CC":"Card","CK":"Check","AC":"ACH"})),("REFERENCE_NO","l2dv_reference",required),("PAYMENT_STATUS","l2dv_status",choice({"P":"Posted","V":"Voided"})),("CURRENCY_CD","currency_pending",USD)]
}
EXTRA={"CONTACT":[],"PRODUCT":["currency_pending"],"SALES_ORDER":["name","price_list_pending"],"ORDER_DETAIL":["unit_code_pending","price_override_pending"],"PAYMENT":["primary_name_pending"]}
FIN={"PRODUCT":[("UNIT_PRICE","price"),("UNIT_COST","standardcost")],"SALES_ORDER":[("SUBTOTAL","l2dv_sourcesubtotal"),("TAX_AMT","l2dv_sourcetax"),("SHIP_AMT","freightamount"),("TOTAL_AMT","l2dv_sourcetotal")],"ORDER_DETAIL":[("DISC_AMT","manualdiscountamount"),("LINE_AMT","l2dv_sourcelineamount")],"PAYMENT":[("PAYMENT_AMT","l2dv_amount")]}
def read(path,fields=None):
    with path.open(encoding="utf-8-sig",newline="") as f:
        r=csv.DictReader(f,strict=True)
        if fields is not None and tuple(r.fieldnames or [])!=tuple(fields): raise ValueError(f"Unexpected columns: {path}")
        rows=list(r)
        if any(None in v or None in v.values() for v in rows): raise ValueError(f"Malformed CSV: {path}")
        return rows
def write(path,fields,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def cents(n): return n.quantize(CENT,rounding=ROUND_HALF_UP)

def main():
    root=Path(__file__).resolve().parent
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=root/"Cleansing_Run_001"/"Cleansed")
    p.add_argument("--accounts",type=Path,default=root/"Transformation_Run_001"/"ACCOUNT_Staging.csv")
    p.add_argument("--output",type=Path,default=root/"Transformation_Remaining_Run_001")
    a=p.parse_args()
    source={t:read(a.source/(t+".csv"),[s for s,_,_ in MAP[t]]) for t in MAP}
    accounts=read(a.accounts)
    ac={r["accountnumber"]:r for r in accounts}
    errors=[]; audit=[]; stage={t:[] for t in MAP}; rejects=[]
    def err(table,key,field,actual,expected):
        errors.append(dict(table=table,record_key=key,field=field,actual=actual,expected=expected))
    if len(accounts)!=979 or len(ac)!=len(accounts) or "" in ac:
        err("CUSTOMER","","accountnumber",len(ac),"979 unique nonblank accepted accounts")
    products={}; orders={}
    primary=Counter()
    # Preserve row-level exceptions and gate the entire batch if any are found.
    for t,rows in source.items():
        rawkeys=Counter(tuple(r[k].strip() for k in KEYS[t]) for r in rows)
        if len(rows)!=COUNTS[t]: err(t,"","ROW_COUNT",len(rows),COUNTS[t])
        for ordinal,r in enumerate(rows,2):
            key=tuple(r[k].strip() for k in KEYS[t]); keystr="|".join(key)
            start=len(errors); target={}
            if rawkeys[key]!=1: err(t,keystr,"KEY",rawkeys[key],"Unique key")
            for s,tf,func in MAP[t]:
                try: target[tf]=func(r[s])
                except (ValueError,KeyError,ArithmeticError) as e: err(t,keystr,s,r[s],str(e))
            if len(errors)==start:
                def check(ok,field,actual,expected):
                    if not ok: err(t,keystr,field,actual,expected)
                if t=="CONTACT":
                    cust=target["parent_accountnumber_pending"]
                    check(cust in ac,"CUST_ID",cust,"Accepted account")
                    if cust in ac: check(target["l2dv_legacycreated"]>=ac[cust]["l2dv_legacycreated"],"CREATE_DT",target["l2dv_legacycreated"],"Not before account creation")
                    if target["l2dv_primaryflag"]=="true": primary[cust]+=1
                elif t=="PRODUCT":
                    target["currency_pending"]="USD"
                elif t=="SALES_ORDER":
                    cust=target["customer_accountnumber_pending"]
                    check(cust in ac,"CUST_ID",cust,"Accepted account")
                    if cust in ac: check(target["l2dv_orderdate"]>=ac[cust]["l2dv_legacycreated"],"ORDER_DT",target["l2dv_orderdate"],"Not before account creation")
                    sh=target["l2dv_shipdate"]; od=target["l2dv_orderdate"]
                    check((not sh or sh>=od) and (target["l2dv_orderstatus"]!="Shipped" or bool(sh)),"SHIP_DT",sh,"Shipped order requires date >= order date")
                    sub,tax,freight,total=(D(target[n]) for n in ("l2dv_sourcesubtotal","l2dv_sourcetax","freightamount","l2dv_sourcetotal"))
                    check(tax==cents(sub*D(".07")),"TAX_AMT",tax,"7% rounded to cents")
                    check(total==sub+tax+freight,"TOTAL_AMT",total,str(sub+tax+freight))
                    target["name"]=target["l2dv_orderid"]; target["price_list_pending"]="UNRESOLVED"
                elif t=="ORDER_DETAIL":
                    oid=target["order_legacyid_pending"]; pid=target["productnumber_pending"]
                    check(oid in orders,"ORDER_ID",oid,"Accepted order")
                    check(pid in products,"PROD_ID",pid,"Accepted product")
                    qty=D(target["quantity"]); price=D(target["priceperunit"]); pct=D(target["l2dv_discountpct"]); disc=D(target["manualdiscountamount"]); net=D(target["l2dv_sourcelineamount"]); shipped=D(target["l2dv_shipqty"])
                    check(disc==cents(qty*price*pct/100),"DISC_AMT",disc,"Rounded quantity × price × percent")
                    check(net==qty*price-disc,"LINE_AMT",net,str(qty*price-disc))
                    check(shipped<=qty and (target["l2dv_linestatus"]!="Shipped" or shipped==qty),"SHIP_QTY",shipped,"Within quantity; shipped line fully shipped")
                    target["unit_code_pending"]=products[pid]["unit_code_pending"] if pid in products else ""
                    target["price_override_pending"]="true"
                elif t=="PAYMENT":
                    oid=target["order_legacyid_pending"]
                    check(oid in orders,"ORDER_ID",oid,"Accepted order")
                    if oid in orders:
                        check(target["l2dv_paymentdate"]>=orders[oid]["l2dv_orderdate"],"PAYMENT_DT",target["l2dv_paymentdate"],"Not before order date")
                        check(target["currency_pending"]==orders[oid]["currency_pending"],"CURRENCY_CD",target["currency_pending"],"Same as order currency")
                    target["primary_name_pending"]=target["l2dv_paymentid"]
            if len(errors)>start:
                rejects.append(dict(table=t,csv_record=ordinal,record_key=keystr,source_record=repr(r)))
                audit.append(dict(table=t,csv_record=ordinal,record_key=keystr,disposition="REJECTED"))
                continue
            stage[t].append(target)
            audit.append(dict(table=t,csv_record=ordinal,record_key=keystr,disposition="STAGED"))
            if t=="PRODUCT": products[target["productnumber"]]=target
            if t=="SALES_ORDER": orders[target["l2dv_orderid"]]=target
    for k,n in primary.items():
        if n>1: err("CONTACT",k,"PRIMARY_FLG",n,"At most one primary contact per account")
    lines=defaultdict(D); line_count=Counter(); posted=defaultdict(D)
    for r in stage["ORDER_DETAIL"]:
        oid=r["order_legacyid_pending"]; line_count[oid]+=1
        if r["l2dv_linestatus"]!="Cancelled": lines[oid]+=D(r["l2dv_sourcelineamount"])
    for r in stage["PAYMENT"]:
        if r["l2dv_status"]=="Posted": posted[r["order_legacyid_pending"]]+=D(r["l2dv_amount"])
    for oid,r in orders.items():
        if not line_count[oid] or lines[oid]!=D(r["l2dv_sourcesubtotal"]): err("SALES_ORDER",oid,"SUBTOTAL",lines[oid],r["l2dv_sourcesubtotal"])
        if posted[oid]>D(r["l2dv_sourcetotal"]): err("PAYMENT",oid,"POSTED_TOTAL",posted[oid],r["l2dv_sourcetotal"])
    a.output.mkdir(parents=True,exist_ok=False)
    controls=[]
    for t,rows in stage.items():
        path=a.output/FILES[t]
        fields=[tf for _,tf,_ in MAP[t]]+EXTRA[t]
        write(path,fields,rows)
        persisted=read(path,fields)
        count_ok=len(persisted)==len(source[t])==COUNTS[t]
        controls.append(dict(table=t,metric="ROWS",source=len(source[t]),staged=len(persisted),variance=len(source[t])-len(persisted)))
        if not count_ok: err(t,"","ROW_ACCOUNTABILITY",len(persisted),len(source[t]))
        for sf,tf in FIN.get(t,[]):
            try:
                vals=[D(r[sf]) for r in source[t]]
                if not all(v.is_finite() for v in vals): raise ValueError("Nonfinite source")
                x=sum(vals,D(0)); y=sum((D(r[tf]) for r in persisted),D(0))
                controls.append(dict(table=t,metric=sf,source=x,staged=y,variance=x-y))
                if x!=y: err(t,"",sf,y,x)
            except (ValueError,ArithmeticError): err(t,"",sf,"Nonparseable source","Cannot reconcile")
        print(f"{t:15} source={len(source[t]):5} staged={len(persisted):5} expected={COUNTS[t]:5}")
    write(a.output/"Transformation_Exceptions.csv",["table","record_key","field","actual","expected"],errors)
    write(a.output/"Transformation_Row_Audit.csv",["table","csv_record","record_key","disposition"],audit)
    write(a.output/"Transformation_Rejected.csv",["table","csv_record","record_key","source_record"],rejects)
    write(a.output/"Transformation_Controls.csv",["table","metric","source","staged","variance"],controls)
    pending=[
      ("All","Verify actual publisher prefix, logical names, required fields, writable attributes, active keys and privileges"),
      ("Contact","Resolve parent account key to GUID; verify primary flag type, legacy date, native state transition and optional account primary contact"),
      ("Product","Resolve unit and unit group, USD currency, price list, quantity decimals; verify price/stock writability and product lifecycle"),
      ("Sales order","Resolve account, currency and price list; verify choice values and editable native state; preserve source totals separately"),
      ("Order detail","Resolve order/product/unit lookups, line identity, historic price override, discount semantics and tax allocation; compare native calculated amounts"),
      ("Payment","Verify custom table/columns, primary name, order/currency lookups, method and status choices"),
      ("All","Staging-only *_pending fields are not native import columns; do not import directly until metadata and connector behavior confirmed"),
    ]
    write(a.output/"Target_Metadata_Pending.csv",["entity","verification_required"],[dict(entity=x,verification_required=y) for x,y in pending])
    print("Total staged:",sum(map(len,stage.values())))
    print("Rejected rows:",len(rejects))
    print("Exceptions:",len(errors))
    print("Staging quality gate:","PASS" if not errors else "FAIL - ENTIRE BATCH BLOCKED")
    print("Dataverse readiness: PENDING")
    print("Output:",a.output.resolve())
    return int(bool(errors))
if __name__=="__main__": raise SystemExit(main())
