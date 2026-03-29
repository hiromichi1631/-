from flask import Flask, render_template, request, redirect, url_for, flash, session
from functools import wraps
from datetime import datetime
import os
import base64

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'sports_shop_secret_2024')

# ===== 認証設定（Renderの環境変数で変更してください） =====
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'sports2024')

# ===== データベース設定 =====
DATABASE_URL = os.environ.get('DATABASE_URL', '')
if DATABASE_URL.startswith('postgres://'):
    DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)
USE_PG = bool(DATABASE_URL)

if USE_PG:
    import psycopg2
    import psycopg2.extras
else:
    import sqlite3
    DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'database.db')


# ===== DB ヘルパー関数 =====
def get_conn():
    if USE_PG:
        return psycopg2.connect(DATABASE_URL)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def fetchall(conn, sql, args=()):
    if USE_PG:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql.replace('?', '%s'), args)
        return [dict(r) for r in cur.fetchall()]
    cur = conn.cursor()
    cur.execute(sql, args)
    return [dict(r) for r in cur.fetchall()]


def fetchone(conn, sql, args=()):
    rows = fetchall(conn, sql, args)
    return rows[0] if rows else None


def execute(conn, sql, args=()):
    """SQLを実行。INSERTの場合は新レコードのIDを返す"""
    if USE_PG:
        cur = conn.cursor()
        if sql.strip().upper().startswith('INSERT'):
            cur.execute((sql + ' RETURNING id').replace('?', '%s'), args)
            row = cur.fetchone()
            conn.commit()
            return row[0] if row else None
        cur.execute(sql.replace('?', '%s'), args)
        conn.commit()
        return None
    cur = conn.cursor()
    cur.execute(sql, args)
    conn.commit()
    return cur.lastrowid


def init_db():
    """DBテーブルの初期化・マイグレーション"""
    conn = get_conn()
    if USE_PG:
        cur = conn.cursor()
        cur.execute('''
            CREATE TABLE IF NOT EXISTS teams (
                id SERIAL PRIMARY KEY,
                team_name TEXT NOT NULL,
                representative_name TEXT DEFAULT '',
                contact TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT NOW(),
                updated_at TIMESTAMP DEFAULT NOW()
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS products (
                id SERIAL PRIMARY KEY,
                team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                product_name TEXT DEFAULT '',
                manufacturer TEXT DEFAULT '',
                product_number TEXT DEFAULT '',
                list_price INTEGER,
                delivery_price INTEGER,
                image_data TEXT,
                image_mime TEXT DEFAULT 'image/jpeg',
                sort_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT NOW()
            )
        ''')
        conn.commit()
    else:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_name TEXT NOT NULL,
                representative_name TEXT DEFAULT '',
                contact TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now','localtime')),
                updated_at TEXT DEFAULT (datetime('now','localtime'))
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_id INTEGER NOT NULL,
                product_name TEXT DEFAULT '',
                manufacturer TEXT DEFAULT '',
                product_number TEXT DEFAULT '',
                list_price INTEGER,
                delivery_price INTEGER,
                image_data TEXT,
                image_mime TEXT DEFAULT 'image/jpeg',
                sort_order INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now','localtime')),
                FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE
            );
        ''')
        # マイグレーション: 古いDBにimage_data/image_mimeカラムを追加
        for col_sql in [
            'ALTER TABLE products ADD COLUMN image_data TEXT',
            "ALTER TABLE products ADD COLUMN image_mime TEXT DEFAULT 'image/jpeg'",
        ]:
            try:
                conn.execute(col_sql)
                conn.commit()
            except Exception:
                pass
    conn.close()


# ===== 認証 =====
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('logged_in'):
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['logged_in'] = True
            session['username'] = username
            flash('ログインしました', 'success')
            return redirect(url_for('index'))
        flash('ユーザー名またはパスワードが正しくありません', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('ログアウトしました', 'info')
    return redirect(url_for('login'))


# ===== 画像処理 =====
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MIME_MAP = {
    'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
    'gif': 'image/gif', 'webp': 'image/webp'
}


def handle_image_upload(req, current_data=None, current_mime=None):
    """画像アップロード → (base64_str, mime) を返す"""
    if 'image' not in req.files:
        return current_data, current_mime
    file = req.files['image']
    if not file or not file.filename:
        return current_data, current_mime
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in ALLOWED_EXTENSIONS:
        return current_data, current_mime
    data = file.read()
    encoded = base64.b64encode(data).decode('utf-8')
    mime = MIME_MAP.get(ext, 'image/jpeg')
    return encoded, mime


def parse_price(value):
    if not value or not str(value).strip():
        return None
    try:
        return int(float(str(value).replace(',', '').replace('¥', '').strip()))
    except (ValueError, TypeError):
        return None


# ===== ルート =====
@app.route('/')
@login_required
def index():
    search = request.args.get('search', '').strip()
    conn = get_conn()
    if search:
        teams = fetchall(conn,
            '''SELECT t.*, COUNT(p.id) as product_count FROM teams t
               LEFT JOIN products p ON t.id = p.team_id
               WHERE t.team_name LIKE ? OR t.representative_name LIKE ?
               GROUP BY t.id ORDER BY t.team_name''',
            (f'%{search}%', f'%{search}%'))
    else:
        teams = fetchall(conn,
            '''SELECT t.*, COUNT(p.id) as product_count FROM teams t
               LEFT JOIN products p ON t.id = p.team_id
               GROUP BY t.id ORDER BY t.team_name''')
    conn.close()
    return render_template('index.html', teams=teams, search=search)


@app.route('/team/add', methods=['GET', 'POST'])
@login_required
def team_add():
    if request.method == 'POST':
        team_name = request.form.get('team_name', '').strip()
        if not team_name:
            flash('チーム名は必須です', 'danger')
            return redirect(url_for('team_add'))
        conn = get_conn()
        team_id = execute(conn,
            'INSERT INTO teams (team_name, representative_name, contact, notes) VALUES (?, ?, ?, ?)',
            (team_name, request.form.get('representative_name', ''),
             request.form.get('contact', ''), request.form.get('notes', '')))
        for i in range(1, 6):
            execute(conn, 'INSERT INTO products (team_id, sort_order) VALUES (?, ?)', (team_id, i))
        conn.close()
        flash(f'「{team_name}」を登録しました', 'success')
        return redirect(url_for('team_detail', team_id=team_id))
    return render_template('team_add.html')


@app.route('/team/<int:team_id>')
@login_required
def team_detail(team_id):
    conn = get_conn()
    team = fetchone(conn, 'SELECT * FROM teams WHERE id = ?', (team_id,))
    if not team:
        flash('チームが見つかりません', 'danger')
        conn.close()
        return redirect(url_for('index'))
    products = fetchall(conn,
        'SELECT * FROM products WHERE team_id = ? ORDER BY sort_order, id', (team_id,))
    conn.close()
    return render_template('team_detail.html', team=team, products=products)


@app.route('/team/<int:team_id>/edit', methods=['GET', 'POST'])
@login_required
def team_edit(team_id):
    conn = get_conn()
    team = fetchone(conn, 'SELECT * FROM teams WHERE id = ?', (team_id,))
    if not team:
        flash('チームが見つかりません', 'danger')
        conn.close()
        return redirect(url_for('index'))
    if request.method == 'POST':
        team_name = request.form.get('team_name', '').strip()
        if not team_name:
            flash('チーム名は必須です', 'danger')
            conn.close()
            return redirect(url_for('team_edit', team_id=team_id))
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        execute(conn,
            'UPDATE teams SET team_name=?, representative_name=?, contact=?, notes=?, updated_at=? WHERE id=?',
            (team_name, request.form.get('representative_name', ''),
             request.form.get('contact', ''), request.form.get('notes', ''), now, team_id))
        conn.close()
        flash('チーム情報を更新しました', 'success')
        return redirect(url_for('team_detail', team_id=team_id))
    conn.close()
    return render_template('team_edit.html', team=team)


@app.route('/team/<int:team_id>/delete', methods=['POST'])
@login_required
def team_delete(team_id):
    conn = get_conn()
    team = fetchone(conn, 'SELECT team_name FROM teams WHERE id = ?', (team_id,))
    team_name = team['team_name'] if team else ''
    execute(conn, 'DELETE FROM products WHERE team_id = ?', (team_id,))
    execute(conn, 'DELETE FROM teams WHERE id = ?', (team_id,))
    conn.close()
    flash(f'「{team_name}」を削除しました', 'success')
    return redirect(url_for('index'))


@app.route('/team/<int:team_id>/product/add', methods=['POST'])
@login_required
def product_add(team_id):
    image_data, image_mime = handle_image_upload(request)
    conn = get_conn()
    max_row = fetchone(conn,
        'SELECT COALESCE(MAX(sort_order), 0) as mo FROM products WHERE team_id = ?', (team_id,))
    next_order = (max_row['mo'] or 0) + 1
    execute(conn,
        '''INSERT INTO products
           (team_id, product_name, manufacturer, product_number,
            list_price, delivery_price, image_data, image_mime, sort_order)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (team_id, request.form.get('product_name', ''),
         request.form.get('manufacturer', ''),
         request.form.get('product_number', ''),
         parse_price(request.form.get('list_price')),
         parse_price(request.form.get('delivery_price')),
         image_data, image_mime, next_order))
    conn.close()
    flash('商品を追加しました', 'success')
    return redirect(url_for('team_detail', team_id=team_id))


@app.route('/product/<int:product_id>/edit', methods=['GET', 'POST'])
@login_required
def product_edit(product_id):
    conn = get_conn()
    product = fetchone(conn, 'SELECT * FROM products WHERE id = ?', (product_id,))
    if not product:
        flash('商品が見つかりません', 'danger')
        conn.close()
        return redirect(url_for('index'))
    team = fetchone(conn, 'SELECT * FROM teams WHERE id = ?', (product['team_id'],))

    if request.method == 'POST':
        image_data = product.get('image_data')
        image_mime = product.get('image_mime', 'image/jpeg')
        if request.form.get('delete_image') == '1':
            image_data, image_mime = None, None
        image_data, image_mime = handle_image_upload(request, image_data, image_mime)
        execute(conn,
            '''UPDATE products SET product_name=?, manufacturer=?, product_number=?,
               list_price=?, delivery_price=?, image_data=?, image_mime=? WHERE id=?''',
            (request.form.get('product_name', ''),
             request.form.get('manufacturer', ''),
             request.form.get('product_number', ''),
             parse_price(request.form.get('list_price')),
             parse_price(request.form.get('delivery_price')),
             image_data, image_mime, product_id))
        conn.close()
        flash('商品を更新しました', 'success')
        return redirect(url_for('team_detail', team_id=product['team_id']))
    conn.close()
    return render_template('product_edit.html', product=product, team=team)


@app.route('/product/<int:product_id>/delete', methods=['POST'])
@login_required
def product_delete(product_id):
    conn = get_conn()
    product = fetchone(conn, 'SELECT team_id FROM products WHERE id = ?', (product_id,))
    team_id = product['team_id'] if product else None
    execute(conn, 'DELETE FROM products WHERE id = ?', (product_id,))
    conn.close()
    flash('商品を削除しました', 'success')
    return redirect(url_for('team_detail', team_id=team_id))


# ===== 起動 =====
if __name__ == '__main__':
    init_db()
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = 'localhost'

    port = int(os.environ.get('PORT', 5000))
    print(f"\n{'='*55}")
    print(f"  ⚾ スポーツ店 顧客管理システム 起動中")
    print(f"{'='*55}")
    print(f"  このPCでアクセス    : http://localhost:{port}")
    if not USE_PG:
        print(f"  他のPCからアクセス  : http://{local_ip}:{port}")
    print(f"{'='*55}")
    print(f"  ※ 終了するには Ctrl+C を押してください")
    print(f"{'='*55}\n")

    app.run(host='0.0.0.0', port=port, debug=False)
