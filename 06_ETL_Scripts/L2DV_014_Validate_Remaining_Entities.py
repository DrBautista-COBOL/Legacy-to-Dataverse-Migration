"""Independent field and financial reconciliation for five staging tables.
Does not import the transformation script or modify any input files.
Staging validation only; no live Dataverse connection.
"""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
D=Decimal
# Source and target field pairs, independently specified.
# Rule: text (stripped), date, number, or explicit code conversion.
SPEC={
"CONTACT": (1467, 1, [
("CONT_ID","l2dv_contactid","text"),("CUST_ID","parent_accountnumber_pending","text"),
("FIRST_NAME","firstname","text"),("LAST_NAME","lastname","text"),("JOB_TITLE","jobtitle","text"),
("EMAIL_ADDR","emailaddress1","text"),("PHONE_NO","telephone1","text"),
("PRIMARY_FLG","l2dv_primaryflag",{"Y":"true","N":"false"}),("CONT_STATUS","legacy_status_pending","text"),("CREATE_DT","l2dv_legacycreated","date")]),
"PRODUCT":(490,1,[
("PROD_ID","productnumber","text"),("PROD_NAME","name","text"),("PROD_DESC","description","text"),
("CATEGORY_CD","l2dv_category",{"PKG":"Packaging","OFC":"Office","EQP":"Equipment"}),
("UNIT_PRICE","price","money"),("UNIT_COST","standardcost","money"),("UOM_CD","unit_code_pending","text"),
("STOCK_QTY","quantityonhand","number"),("PROD_STATUS","legacy_status_pending","text"),("CREATE_DT","l2dv_legacycreated","date")]),
"SALES_ORDER":(1880,1,[
("ORDER_ID","l2dv_orderid","text"),("CUST_ID","customer_accountnumber_pending","text"),
("ORDER_DT","l2dv_orderdate","date"),("SHIP_DT","l2dv_shipdate","date"),
("ORDER_STATUS","l2dv_orderstatus",{"O":"Open","S":"Shipped","C":"Cancelled"}),
("SUBTOTAL","l2dv_sourcesubtotal","money"),("TAX_AMT","l2dv_sourcetax","money"),("SHIP_AMT","freightamount","money"),
("TOTAL_AMT","l2dv_sourcetotal","money"),("CURRENCY_CD","currency_pending","text")]),
"ORDER_DETAIL":(2819,2,[
("ORDER_ID","order_legacyid_pending","text"),("LINE_NO","l2dv_lineno","number"),("PROD_ID","productnumber_pending","text"),
("ORDER_QTY","quantity","number"),("UNIT_PRICE","priceperunit","money"),("DISC_PCT","l2dv_discountpct","number"),
("DISC_AMT","manualdiscountamount","money"),("LINE_AMT","l2dv_sourcelineamount","money"),("SHIP_QTY","l2dv_shipqty","number"),
("LINE_STATUS","l2dv_linestatus",{"O":"Open","S":"Shipped","C":"Cancelled"})]),
"PAYMENT":(527,1,[
("PAYMENT_ID","l2dv_paymentid","text"),("ORDER_ID","order_legacyid_pending","text"),("PAYMENT_DT","l2dv_paymentdate","date"),
("PAYMENT_AMT","l2dv_amount","money"),("PAYMENT_TYPE","l2dv_method",{"CC":"Card","CK":"Check","AC":"ACH"}),
("REFERENCE_NO","l2dv_reference","text"),("PAYMENT_STATUS","l2dv_status",{"P":"Posted","V":"Voided"}),("CURRENCY_CD","currency_pending","text")])
}
EXTRA={"CONTACT":[], "PRODUCT":["currency_pending"],"SALES_ORDER":["name","price_list_pending"],
"ORDER_DETAIL":["unit_code_pending","price_override_pending"],"PAYMENT":["primary_name_pending"]}
def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f,strict=True); rows=list(reader); cols=reader.fieldnames or []
        if len(cols)!=len(set(cols)) or any(None in r or None in r.values() for r in rows): raise ValueError(f"Malformed file: {p}")
        return cols, rows
def save(p,cols,rows):
    with p.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
def numeric(v):
    n=D(v)
    if not n.is_finite(): raise ValueError("Nonfinite number")
    return n
def expected(v,rule):
    v=v.strip()
    if isinstance(rule,dict): return rule[v]
    if rule=="date": return datetime.strptime(v,"%Y%m%d").date().isoformat() if v else ""
    if rule in ("number","money"): return numeric(v)
    return v
def main():
    root=Path(__file__).resolve().parent
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=root/"Cleansing_Run_001"/"Cleansed")
    p.add_argument("--stage",type=Path,default=root/"Transformation_Remaining_Run_001")
    p.add_argument("--accounts",type=Path,default=root/"Transformation_Run_001"/"ACCOUNT_Staging.csv")
    p.add_argument("--output",type=Path,default=root/"Validation_Remaining_Run_001")
    a=p.parse_args()
    errors=[]; stats=[]; financial=[]; source={}; target={}; total_fields=0; matches=0
    def issue(t,key,field,exp,act):
        errors.append(dict(table=t,key=key,field=field,expected=exp,actual=act))
    def index(t,rows,cols,side):
        result={}
        for r in rows:
            k=tuple(r[c].strip() for c in cols)
            if any(not v for v in k): issue(t,str(k),side+" key","Nonblank",k)
            if k in result: issue(t,str(k),side+" duplicate","Unique",k)
            result[k]=r
        return result
    _,account_rows=read(a.accounts)
    _,customer_rows=read(a.source/"CUSTOMER.csv")
    accounts=index("CUSTOMER",account_rows,["accountnumber"],"stage")
    cust=index("CUSTOMER",customer_rows,["CUST_ID"],"source")
    if len(account_rows)!=979 or set(accounts)!=set(cust): issue("CUSTOMER","","key coverage","979 matching source/customer keys",len(accounts))
    for t,(count,nkey,rules) in SPEC.items():
        sc,s=read(a.source/(t+".csv")); tc,v=read(a.stage/(t+"_Staging.csv"))
        scol=[x[0] for x in rules]; tcol=[x[1] for x in rules]+EXTRA[t]
        if set(sc)!=set(scol): issue(t,"","source schema",scol,sc)
        if set(tc)!=set(tcol): issue(t,"","staging schema",tcol,tc)
        if len(s)!=count or len(v)!=count: issue(t,"","record counts",count,f"{len(s)} / {len(v)}")
        source[t]=index(t,s,scol[:nkey],"source")
        target[t]=index(t,v,[x[1] for x in rules[:nkey]],"stage")
        for k in sorted(source[t].keys()-target[t].keys()): issue(t,str(k),"missing stage row","Present","Missing")
        for k in sorted(target[t].keys()-source[t].keys()): issue(t,str(k),"unexpected stage row","Absent","Present")
        checked=0; good=0
        if set(sc)==set(scol) and set(tc)==set(tcol):
            for k in sorted(source[t].keys() & target[t].keys()):
                r=source[t][k]; q=target[t][k]
                def compare(field,exp,act):
                    nonlocal checked,good
                    checked+=1
                    if exp==act: good+=1
                    else: issue(t,str(k),field,exp,act)
                for sf,tf,rule in rules:
                    try:
                        ex=expected(r[sf],rule)
                        actual=numeric(q[tf]) if rule in ("number","money") else q[tf]
                        compare(tf,ex,actual)
                    except (ValueError,ArithmeticError,KeyError) as e:
                        checked+=1; issue(t,str(k),tf,"Valid transformed field",str(e))
                extras={}
                if t=="PRODUCT": extras={"currency_pending":"USD"}
                elif t=="SALES_ORDER": extras={"name":r["ORDER_ID"].strip(),"price_list_pending":"UNRESOLVED"}
                elif t=="ORDER_DETAIL":
                    prod=source["PRODUCT"].get((r["PROD_ID"].strip(),))
                    extras={"unit_code_pending":prod["UOM_CD"].strip() if prod else None,"price_override_pending":"true"}
                elif t=="PAYMENT": extras={"primary_name_pending":r["PAYMENT_ID"].strip()}
                for col,ex in extras.items(): compare(col,ex,q[col])
            for sf,tf,rule in rules:
                if rule!="money": continue
                try:
                    x=sum((numeric(r[sf]) for r in s),D(0)); y=sum((numeric(r[tf]) for r in v),D(0))
                    financial.append(dict(table=t,metric=sf,source=x,staged=y,variance=x-y))
                    if x!=y: issue(t,"",tf+" total",x,y)
                except (ValueError,ArithmeticError) as e: issue(t,"",tf+" total","Numeric",str(e))
        total_fields+=checked; matches+=good
        stats.append(dict(table=t,source=len(s),staged=len(v),compared=checked,matched=good,mismatched=checked-good))
        print(f"{t:15} source={len(s):5} staged={len(v):5} fields={checked:6} matches={good:6}")
    # Check parent relationships across staged files, independently of source-value comparisons.
    def relation(t,col,parent):
        for k,r in target[t].items():
            if (r.get(col),) not in parent: issue(t,str(k),col,"Existing parent",r.get(col))
    relation("CONTACT","parent_accountnumber_pending",accounts)
    relation("SALES_ORDER","customer_accountnumber_pending",accounts)
    relation("ORDER_DETAIL","order_legacyid_pending",target["SALES_ORDER"])
    relation("ORDER_DETAIL","productnumber_pending",target["PRODUCT"])
    relation("PAYMENT","order_legacyid_pending",target["SALES_ORDER"])
    # Reconcile financial totals per order and line arithmetic from persisted staging data.
    lines=defaultdict(lambda:D(0)); payments=defaultdict(lambda:D(0)); line_count=Counter()
    try:
        for k,r in target["ORDER_DETAIL"].items():
            oid=r["order_legacyid_pending"]; line_count[oid]+=1
            gross=numeric(r["quantity"])*numeric(r["priceperunit"])
            disc=(gross*numeric(r["l2dv_discountpct"])/100).quantize(D(".01"),rounding=ROUND_HALF_UP)
            net=numeric(r["l2dv_sourcelineamount"])
            if disc!=numeric(r["manualdiscountamount"]): issue("ORDER_DETAIL",str(k),"discount calculation",disc,r["manualdiscountamount"])
            if gross-disc!=net: issue("ORDER_DETAIL",str(k),"net calculation",gross-disc,net)
            if r["l2dv_linestatus"]!="Cancelled": lines[oid]+=net
        for k,r in target["PAYMENT"].items():
            if r["l2dv_status"]=="Posted":payments[r["order_legacyid_pending"]]+=numeric(r["l2dv_amount"])
        for k,r in target["SALES_ORDER"].items():
            oid=k[0]; sub=numeric(r["l2dv_sourcesubtotal"]); tax=numeric(r["l2dv_sourcetax"]); total=numeric(r["l2dv_sourcetotal"])
            if not line_count[oid] or lines[oid]!=sub: issue("SALES_ORDER",oid,"line subtotal",sub,lines[oid])
            calc=(sub*D(".07")).quantize(D(".01"),rounding=ROUND_HALF_UP)
            if calc!=tax: issue("SALES_ORDER",oid,"tax",calc,tax)
            if sub+tax+numeric(r["freightamount"])!=total: issue("SALES_ORDER",oid,"total",sub+tax+numeric(r["freightamount"]),total)
            if payments[oid]>total: issue("SALES_ORDER",oid,"posted payment total","At most "+str(total),payments[oid])
    except (ValueError,ArithmeticError,KeyError) as e: issue("ALL","","financial relationship calculation","Valid staged fields",str(e))
    a.output.mkdir(parents=True,exist_ok=False)
    save(a.output/"Field_Validation_Summary.csv",["table","source","staged","compared","matched","mismatched"],stats)
    save(a.output/"Financial_Reconciliation.csv",["table","metric","source","staged","variance"],financial)
    save(a.output/"Validation_Discrepancies.csv",["table","key","field","expected","actual"],errors)
    print("Total source records:",sum(s["source"] for s in stats))
    print("Total staged records:",sum(s["staged"] for s in stats))
    print("Field comparisons:",total_fields)
    print("Matching values:",matches)
    print("Field mismatches:",total_fields-matches)
    print("Total discrepancies:",len(errors))
    print("Independent staging reconciliation:","FAIL" if errors else "PASS")
    print("Dataverse metadata verification: PENDING")
    print("Output:",a.output.resolve())
    return int(bool(errors))
if __name__=="__main__": raise SystemExit(main())
