import csv
import io
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parent.parent

def money_to_cents(value):
    raw = str(value or '').strip().replace('R$', '').replace(' ', '')
    if ',' in raw and '.' in raw: raw = raw.replace('.', '').replace(',', '.')
    elif ',' in raw: raw = raw.replace(',', '.')
    return int(round(float(raw) * 100))

def parse_date(value):
    value = str(value).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d'):
        try: return datetime.strptime(value, fmt).date().isoformat()
        except ValueError: pass
    raise ValueError('Data inválida. Use DD/MM/AAAA ou AAAA-MM-DD.')

def norm(value): return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', (value or '').lower())).strip()

def get_db(app):
    path = app.config['DATABASE_URL'].replace('sqlite:///', '')
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path); con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    return con

def row(item): return dict(item) if item else None

def api_error(message, status=400): return jsonify(error=message), status

def init_db(app):
    con = get_db(app)
    con.executescript((ROOT / 'migrations' / '001_initial.sql').read_text(encoding='utf-8'))
    if not con.execute('SELECT 1 FROM accounts LIMIT 1').fetchone():
        con.execute("INSERT INTO accounts(name,type,bank,initial_balance_cents) VALUES ('Conta Corrente','checking','Banco Exemplo',250000)")
        con.execute("INSERT INTO accounts(name,type,bank,initial_balance_cents,credit_limit_cents,closing_day,due_day) VALUES ('Cartão Principal','credit_card','Banco Exemplo',0,500000,25,5)")
        for name, color in [('Alimentação','#16a34a'),('Transporte','#f97316'),('Moradia','#7c3aed'),('Assinaturas','#db2777'),('Saúde','#0891b2'),('Salário','#2563eb'),('Outros','#64748b')]:
            con.execute('INSERT INTO categories(name,color) VALUES (?,?)',(name,color))
        seed = [('2026-08-01','SALÁRIO EMPRESA','Empresa',650000,'income','Salário',1,''),('2026-08-02','SUPERMERCADO VERDE','Supermercado Verde',-24580,'expense','Alimentação',1,'Compra semanal'),('2026-08-05','UBER TRIP','Uber',-3250,'expense','Transporte',2,''),('2026-08-12','NETFLIX.COM','Netflix',-3990,'expense','Assinaturas',2,''),('2026-08-17','FARMÁCIA VIDA','Farmácia Vida',-7890,'expense','Saúde',1,''),('2026-08-21','RESTAURANTE SOL','Restaurante Sol',-12600,'expense','Alimentação',2,'Jantar')]
        for d, desc, ben, amount, typ, cat, account, notes in seed:
            bid = beneficiary(con, ben); cid = con.execute('SELECT id FROM categories WHERE name=?',(cat,)).fetchone()['id']
            con.execute('INSERT INTO transactions(transaction_date,description,beneficiary_id,amount_cents,type,category_id,account_id,notes) VALUES (?,?,?,?,?,?,?,?)',(d,desc,bid,amount,typ,cid,account,notes))
    con.commit(); con.close()

def beneficiary(con, name):
    name = (name or '').strip() or 'Não informado'; normalized = norm(name)
    existing = con.execute('SELECT id FROM beneficiaries WHERE normalized_name=?',(normalized,)).fetchone()
    if existing: return existing['id']
    return con.execute('INSERT INTO beneficiaries(name,normalized_name) VALUES (?,?)',(name,normalized)).lastrowid

def tx_query(con, args):
    where=[]; values=[]
    for key,col in [('category_id','t.category_id'),('account_id','t.account_id'),('beneficiary_id','t.beneficiary_id'),('type','t.type')]:
        if args.get(key): where.append(f'{col}=?'); values.append(args[key])
    if args.get('from'): where.append('t.transaction_date>=?'); values.append(args['from'])
    if args.get('to'): where.append('t.transaction_date<=?'); values.append(args['to'])
    if args.get('min'): where.append('ABS(t.amount_cents)>=?'); values.append(money_to_cents(args['min']))
    if args.get('max'): where.append('ABS(t.amount_cents)<=?'); values.append(money_to_cents(args['max']))
    if args.get('q'):
        where.append("(t.description LIKE ? OR b.name LIKE ? OR t.notes LIKE ? OR c.name LIKE ?)"); values += ['%'+args['q']+'%']*4
    sql='''SELECT t.*, b.name beneficiary_name, c.name category_name, c.color category_color, a.name account_name FROM transactions t
    LEFT JOIN beneficiaries b ON b.id=t.beneficiary_id LEFT JOIN categories c ON c.id=t.category_id JOIN accounts a ON a.id=t.account_id'''
    if where: sql += ' WHERE ' + ' AND '.join(where)
    return sql, values

def create_app():
    app=Flask(__name__, static_folder='static'); app.config['DATABASE_URL']=os.getenv('DATABASE_URL', str(ROOT/'data'/'finance.db'))
    init_db(app)
    @app.get('/')
    def index(): return send_from_directory(app.static_folder, 'index.html')
    @app.get('/api/health')
    def health(): return jsonify(status='ok')
    @app.get('/api/accounts')
    def accounts():
        con=get_db(app); data=con.execute('''SELECT a.*, a.initial_balance_cents + COALESCE(SUM(CASE WHEN t.type='expense' THEN t.amount_cents ELSE t.amount_cents END),0) current_balance_cents FROM accounts a LEFT JOIN transactions t ON t.account_id=a.id GROUP BY a.id ORDER BY a.name''').fetchall(); con.close(); return jsonify([row(x) for x in data])
    @app.post('/api/accounts')
    def add_account():
        body=request.json or {}; name=body.get('name','').strip(); typ=body.get('type')
        if not name or typ not in ('checking','credit_card'): return api_error('Informe nome e tipo de conta.')
        con=get_db(app); id=con.execute('INSERT INTO accounts(name,type,bank,initial_balance_cents,credit_limit_cents,closing_day,due_day) VALUES (?,?,?,?,?,?,?)',(name,typ,body.get('bank',''),money_to_cents(body.get('initial_balance',0)),money_to_cents(body.get('credit_limit',0)) if body.get('credit_limit') else None,body.get('closing_day') or None,body.get('due_day') or None)).lastrowid; con.commit(); con.close(); return jsonify(id=id),201
    @app.put('/api/accounts/<int:id>')
    def update_account(id):
        body=request.json or {}; con=get_db(app); con.execute('UPDATE accounts SET name=?, type=?, bank=?, initial_balance_cents=?, credit_limit_cents=?, closing_day=?, due_day=?, updated_at=CURRENT_TIMESTAMP WHERE id=?',(body['name'].strip(),body['type'],body.get('bank',''),money_to_cents(body.get('initial_balance',0)),money_to_cents(body.get('credit_limit',0)) if body.get('credit_limit') else None,body.get('closing_day') or None,body.get('due_day') or None,id)); con.commit(); con.close(); return jsonify(ok=True)
    @app.delete('/api/accounts/<int:id>')
    def delete_account(id):
        con=get_db(app)
        try: con.execute('DELETE FROM accounts WHERE id=?',(id,)); con.commit()
        except sqlite3.IntegrityError: return api_error('Não é possível excluir uma conta com transações.',409)
        finally: con.close()
        return jsonify(ok=True)
    @app.route('/api/categories', methods=['GET','POST'])
    def categories():
        con=get_db(app)
        if request.method=='POST':
            body=request.json or {}
            if not body.get('name','').strip(): return api_error('Informe o nome da categoria.')
            try: con.execute('INSERT INTO categories(name,color,parent_id) VALUES (?,?,?)',(body['name'].strip(),body.get('color','#2563eb'),body.get('parent_id') or None)); con.commit()
            except sqlite3.IntegrityError: return api_error('Esta categoria já existe.',409)
            finally: con.close()
            return jsonify(ok=True),201
        data=con.execute('SELECT * FROM categories ORDER BY name').fetchall(); con.close(); return jsonify([row(x) for x in data])
    @app.route('/api/categories/<int:id>', methods=['PUT','DELETE'])
    def category(id):
        con=get_db(app)
        if request.method=='DELETE': con.execute('DELETE FROM categories WHERE id=?',(id,)); con.commit(); con.close(); return jsonify(ok=True)
        body=request.json or {}; con.execute('UPDATE categories SET name=?,color=?,parent_id=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(body['name'].strip(),body.get('color','#2563eb'),body.get('parent_id') or None,id)); con.commit(); con.close(); return jsonify(ok=True)
    @app.get('/api/beneficiaries')
    def beneficiaries():
        con=get_db(app); data=con.execute('SELECT * FROM beneficiaries ORDER BY name').fetchall(); con.close(); return jsonify([row(x) for x in data])
    @app.route('/api/transactions', methods=['GET','POST'])
    def transactions():
        con=get_db(app)
        if request.method=='POST':
            body=request.json or {}
            try: d=parse_date(body.get('date')); amount=money_to_cents(body.get('amount')); typ=body.get('type'); account=int(body.get('account_id')); description=body.get('description','').strip()
            except (ValueError,TypeError): return api_error('Preencha data, valor e conta corretamente.')
            if not description or typ not in ('income','expense','transfer') or not amount: return api_error('Descrição, tipo e valor são obrigatórios.')
            if typ=='expense': amount=-abs(amount)
            if typ=='income': amount=abs(amount)
            bid=beneficiary(con,body.get('beneficiary') or description)
            id=con.execute('INSERT INTO transactions(transaction_date,description,beneficiary_id,amount_cents,type,category_id,account_id,notes) VALUES (?,?,?,?,?,?,?,?)',(d,description,bid,amount,typ,body.get('category_id') or None,account,body.get('notes',''))).lastrowid; con.commit(); con.close(); return jsonify(id=id),201
        sql,values=tx_query(con,request.args); sql+=' ORDER BY t.transaction_date DESC,t.id DESC'; data=con.execute(sql,values).fetchall(); con.close(); return jsonify([row(x) for x in data])
    @app.route('/api/transactions/<int:id>', methods=['GET','PUT','DELETE'])
    def transaction(id):
        con=get_db(app)
        if request.method=='GET':
            data=con.execute(tx_query(con, {})[0]+' WHERE t.id=?',(id,)).fetchone(); con.close(); return jsonify(row(data)) if data else api_error('Transação não encontrada.',404)
        if request.method=='DELETE': con.execute('DELETE FROM transactions WHERE id=?',(id,)); con.commit(); con.close(); return jsonify(ok=True)
        body=request.json or {}; amount=money_to_cents(body.get('amount')); typ=body['type']; amount=-abs(amount) if typ=='expense' else abs(amount) if typ=='income' else amount; bid=beneficiary(con,body.get('beneficiary') or body['description']); con.execute('UPDATE transactions SET transaction_date=?,description=?,beneficiary_id=?,amount_cents=?,type=?,category_id=?,account_id=?,notes=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(parse_date(body['date']),body['description'].strip(),bid,amount,typ,body.get('category_id') or None,body['account_id'],body.get('notes',''),id)); con.commit(); con.close(); return jsonify(ok=True)
    @app.post('/api/imports/preview')
    def preview_import():
        f=request.files.get('file'); account_id=request.form.get('account_id')
        if not f or not account_id: return api_error('Selecione um arquivo e uma conta.')
        text=f.read().decode('utf-8-sig','replace'); filename=f.filename.lower(); parsed=[]
        if filename.endswith('.ofx'):
            chunks=re.findall(r'<STMTTRN>(.*?)</STMTTRN>',text,re.S|re.I)
            for x in chunks:
                grab=lambda tag: (re.search(r'<'+tag+r'>([^<\r\n]+)',x,re.I).group(1).strip() if re.search(r'<'+tag+r'>([^<\r\n]+)',x,re.I) else '')
                parsed.append({'date':grab('DTPOSTED')[:8], 'description':grab('MEMO') or grab('NAME'), 'amount':grab('TRNAMT'), 'bank_identifier':grab('FITID')})
        else:
            dialect=csv.Sniffer().sniff(text[:2048], delimiters=';,\t') if text.strip() else csv.excel
            for r in csv.DictReader(io.StringIO(text),dialect=dialect):
                lower={norm(k):v for k,v in r.items()}; parsed.append({'date':lower.get('data') or lower.get('date') or '', 'description':lower.get('descricao') or lower.get('description') or lower.get('historico') or '', 'amount':lower.get('valor') or lower.get('amount') or '', 'bank_identifier':lower.get('id') or lower.get('fitid') or ''})
        con=get_db(app); out=[]
        for p in parsed:
            try: d=parse_date(p['date'][:10] if '-' in p['date'] else p['date']); cents=money_to_cents(p['amount']); desc=p['description'].strip(); dup=con.execute('SELECT id FROM transactions WHERE transaction_date=? AND amount_cents=? AND account_id=? AND description=?',(d,cents,account_id,desc)).fetchone(); out.append({'date':d,'description':desc,'beneficiary':desc,'amount_cents':cents,'type':'income' if cents>0 else 'expense','duplicate':bool(dup),'bank_identifier':p['bank_identifier']})
            except (ValueError,TypeError): pass
        con.close(); return jsonify(filename=f.filename,account_id=int(account_id),transactions=out)
    @app.post('/api/imports/confirm')
    def confirm_import():
        body=request.json or {}; items=body.get('transactions',[]); account=body.get('account_id')
        if not account: return api_error('Conta inválida.')
        con=get_db(app); import_id=con.execute('INSERT INTO imports(filename,format) VALUES (?,?)',(body.get('filename','importação'),body.get('format','csv'))).lastrowid; saved=skipped=0
        for p in items:
            if p.get('skip'): skipped+=1; continue
            existing=con.execute('SELECT id FROM transactions WHERE transaction_date=? AND amount_cents=? AND account_id=? AND description=?',(p['date'],p['amount_cents'],account,p['description'])).fetchone()
            if existing and not p.get('force'): skipped+=1; continue
            bid=beneficiary(con,p.get('beneficiary') or p['description']); con.execute('INSERT INTO transactions(transaction_date,description,beneficiary_id,amount_cents,type,account_id,notes,bank_identifier,import_id) VALUES (?,?,?,?,?,?,?,?,?)',(p['date'],p['description'],bid,p['amount_cents'],p['type'],account,p.get('notes',''),p.get('bank_identifier'),import_id)); saved+=1
        con.execute('UPDATE imports SET imported_count=?,skipped_duplicates=? WHERE id=?',(saved,skipped,import_id)); con.commit(); con.close(); return jsonify(imported=saved,skipped=skipped)
    @app.get('/api/dashboard')
    def dashboard():
        con=get_db(app); sql,vals=tx_query(con,request.args); rows=con.execute(sql,vals).fetchall(); con.close(); xs=[row(x) for x in rows]; income=sum(x['amount_cents'] for x in xs if x['type']=='income'); expense=-sum(x['amount_cents'] for x in xs if x['type']=='expense');
        def group(key):
            result={}
            for x in xs:
                if x['type']!='expense': continue
                name=x[key] or 'Sem categoria'; result[name]=result.get(name,0)+abs(x['amount_cents'])
            return [{'name':k,'value':v} for k,v in sorted(result.items(),key=lambda i:i[1],reverse=True)]
        daily={}
        for x in xs:
            if x['type']=='expense': daily[x['transaction_date']]=daily.get(x['transaction_date'],0)+abs(x['amount_cents'])
        monthly={}
        for d,v in daily.items(): monthly[d[:7]]=monthly.get(d[:7],0)+v
        weekly={}
        for d,v in daily.items(): wk=date.fromisoformat(d)-timedelta(days=date.fromisoformat(d).weekday()); weekly[wk.isoformat()]=weekly.get(wk.isoformat(),0)+v
        return jsonify(summary={'income':income,'expense':expense,'balance':income-expense,'count':len(xs),'average':expense/max(1,sum(1 for x in xs if x['type']=='expense'))},categories=group('category_name'),accounts=group('account_name'),beneficiaries=group('beneficiary_name')[:int(request.args.get('limit',5))],monthly=[{'date':k,'value':v} for k,v in sorted(monthly.items())],weekly=[{'date':k,'value':v} for k,v in sorted(weekly.items())],daily=[{'date':k,'value':v} for k,v in sorted(daily.items())])
    return app

app=create_app()
