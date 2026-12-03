# Uso: python scripts/consolidado_a_mayor.py balanza_consolidada.csv salida.csv
# Convierte la balanza consolidada mensual de los financieros (2024-2025) en un libro mayor
# con un movimiento neto por cuenta y mes, para cargar historia sin los mayores originales.
# NOTA: asume el layout del archivo de trabajo de Come Verde (24 meses desde 2024-01).
# Ledger sintético 2024-01..2025-12 (un movimiento neto por cuenta y mes) desde la balanza consolidada
import csv, re, sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
import io
from app.ledger import _num, _decode
rows=list(csv.reader(io.StringIO(_decode(open(sys.argv[1],'rb').read()))))
months=[f'{y}-{m:02d}' for y in (2024,2025) for m in range(1,13)]
bs_start=[i for i,r in enumerate(rows) if r[0].startswith('BALANCE GENERAL')][0]
acc={}  # code -> (name, [net per month debit-positive])
credit_groups=('401','402','403','702','704')
for r in rows[5:bs_start]:
    code=r[0].strip()
    if not re.match(r'^\d',code): continue
    vals=[_num(r[3+i]) for i in range(24)]
    s=-1 if code.startswith(credit_groups) else 1
    acc[code]=(r[1].strip(),[s*v for v in vals])
section=None
for r in rows[bs_start:]:
    lab=r[1].strip()
    if lab.startswith('ACTIVO'): section=1
    if lab.startswith('PASIVO') or lab.startswith('CAPITAL'): section=-1
    if lab.startswith('CUENTAS DE ORDEN'): section=1
    code=r[0].strip()
    if not re.match(r'^\d',code): continue
    clos=[section*_num(r[3+i]) for i in range(24)]
    net=[clos[0]]+[clos[i]-clos[i-1] for i in range(1,24)]
    acc[code]=(lab,net)
w=csv.writer(open(sys.argv[2],'w'))
w.writerow(['Período','2024-01-01 - 2025-12-31','Empresa','GRUPO COME VERDE'])
w.writerow([])
w.writerow(['Código','Nombre de cuenta','Fecha','Contacto','Moneda','Debe','Haber','Balance'])
tot=0
for code,(name,net) in sorted(acc.items()):
    d=sum(v for v in net if v>0); h=sum(-v for v in net if v<0)
    w.writerow([code,name,'','','',round(d,2),round(h,2),round(d-h,2)])
    for m,v in zip(months,net):
        if abs(v)>0.004:
            w.writerow(['','',m+'-28','Saldo neto del mes','MXN',round(max(v,0),2),round(max(-v,0),2),''])
            tot+=v
print('accounts',len(acc),'sum net',round(tot,2))
