
import sqlite3
from functools import wraps
from flask import (
    Flask, request, redirect, url_for, session,
    flash, render_template_string
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "rdm-project-secret-key"
DB = str(__import__("pathlib").Path(__file__).resolve().with_name("rdm.db"))


# ---------------- DATABASE ----------------

def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def add_column_if_missing(con, table, column, definition):
    columns = [row[1] for row in con.execute(f"PRAGMA table_info({table})")]
    if column not in columns:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    """Create missing tables and safely add role/profile links to existing DB."""
    con = connect()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS retailers(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        shop_name TEXT NOT NULL,
        owner_name TEXT NOT NULL,
        location TEXT, phone TEXT, email TEXT
    );
    CREATE TABLE IF NOT EXISTS distributors(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_name TEXT NOT NULL,
        name TEXT NOT NULL,
        location TEXT, phone TEXT, email TEXT
    );
    CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT,
        price REAL NOT NULL,
        stock INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        retailer_id INTEGER NOT NULL,
        distributor_id INTEGER NOT NULL,
        total REAL NOT NULL,
        status TEXT DEFAULT 'Pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(retailer_id) REFERENCES retailers(id),
        FOREIGN KEY(distributor_id) REFERENCES distributors(id)
    );
    CREATE TABLE IF NOT EXISTS order_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        price REAL NOT NULL,
        FOREIGN KEY(order_id) REFERENCES orders(id),
        FOREIGN KEY(product_id) REFERENCES products(id)
    );
    CREATE TABLE IF NOT EXISTS inventory_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER, change_type TEXT, quantity INTEGER,
        notes TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS payments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER, amount REAL, method TEXT,
        status TEXT DEFAULT 'Pending'
    );
    CREATE TABLE IF NOT EXISTS notifications(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message TEXT, is_read INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS support_requests(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT, message TEXT, status TEXT DEFAULT 'Open'
    );
    """)

    # Additive migration: does not delete existing rows or recreate rdm.db.
    add_column_if_missing(con, "users", "role", "TEXT NOT NULL DEFAULT 'retailer'")
    add_column_if_missing(con, "users", "retailer_id", "INTEGER")
    add_column_if_missing(con, "users", "distributor_id", "INTEGER")
    add_column_if_missing(con, "retailers", "user_id", "INTEGER")
    add_column_if_missing(con, "distributors", "user_id", "INTEGER")
    add_column_if_missing(con, "products", "distributor_id", "INTEGER")

    # Link any older login accounts to existing profiles when their email matches.
    con.execute("""UPDATE users SET role='retailer',
        retailer_id=(SELECT id FROM retailers WHERE lower(retailers.email)=lower(users.email) LIMIT 1)
        WHERE lower(email) IN (SELECT lower(email) FROM retailers WHERE email IS NOT NULL AND email!='')
          AND email!='admin@rdm.com'""")
    con.execute("""UPDATE users SET role='distributor',
        distributor_id=(SELECT id FROM distributors WHERE lower(distributors.email)=lower(users.email) LIMIT 1)
        WHERE lower(email) IN (SELECT lower(email) FROM distributors WHERE email IS NOT NULL AND email!='')
          AND email!='admin@rdm.com'""")
    con.execute("""UPDATE retailers SET user_id=(SELECT id FROM users
        WHERE lower(users.email)=lower(retailers.email) AND users.role='retailer' LIMIT 1)
        WHERE user_id IS NULL AND email IS NOT NULL""")
    con.execute("""UPDATE distributors SET user_id=(SELECT id FROM users
        WHERE lower(users.email)=lower(distributors.email) AND users.role='distributor' LIMIT 1)
        WHERE user_id IS NULL AND email IS NOT NULL""")

    # The original demo account remains the administrator.
    admin = con.execute("SELECT id FROM users WHERE email=?", ("admin@rdm.com",)).fetchone()
    if not admin:
        con.execute("INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                    ("Administrator", "admin@rdm.com", generate_password_hash("admin123"), "admin"))
    else:
        con.execute("UPDATE users SET role='admin' WHERE email='admin@rdm.com'")

    # Preserve and attach old demo products to the first distributor only when unassigned.
    first_dist = con.execute("SELECT id FROM distributors ORDER BY id LIMIT 1").fetchone()
    if first_dist:
        con.execute("UPDATE products SET distributor_id=? WHERE distributor_id IS NULL", (first_dist["id"],))

    con.commit()
    con.close()


# ---------------- COMMON DESIGN ----------------

BASE = """
<!DOCTYPE html>
<html>
<head>
<title>Retailer Distributor Management</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
*{box-sizing:border-box}
body{margin:0;font-family:Arial,sans-serif;background:#eef2f8;color:#243247}
nav{background:#102b50;padding:17px 5%;display:flex;align-items:center;
justify-content:space-between;flex-wrap:wrap;gap:15px}
nav .brand{color:white;font-size:21px;font-weight:bold}
nav a{color:white;text-decoration:none;margin:0 9px;font-size:14px}
nav a:hover{color:#72b7ff}
.container{max-width:1150px;margin:35px auto;padding:0 20px}
h1{color:#16365d;margin-bottom:8px}
.subtitle{color:#718096;margin-top:0;margin-bottom:25px}
.hero{background:#173c69;color:white;padding:35px;border-radius:12px;margin-bottom:25px}
.hero h1{color:white;font-size:30px}
.hero p{color:#d9e7f8}
.btn{display:inline-block;background:#2469b2;color:white;padding:10px 16px;
border:0;border-radius:6px;text-decoration:none;cursor:pointer}
.btn:hover{background:#174d89}
.btn-danger{background:#c0392b}
.btn-small{padding:7px 10px;font-size:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:17px;margin:22px 0}
.card,.panel{background:white;padding:22px;border-radius:10px;
box-shadow:0 3px 12px #172b4d0d}
.card h3{font-size:14px;color:#728096;margin:0 0 12px}
.card strong{font-size:27px;color:#16365d}
.panel h2{font-size:19px;color:#173c69;margin-top:0}
.columns{display:grid;grid-template-columns:1fr 1.4fr;gap:20px}
input,select,textarea{width:100%;padding:11px;margin:7px 0 13px;
border:1px solid #d5dce6;border-radius:5px;font-size:14px}
label{font-size:13px;font-weight:bold;color:#46566c}
table{width:100%;border-collapse:collapse;background:white;font-size:14px}
th,td{text-align:left;padding:13px;border-bottom:1px solid #e7ebf0}
th{background:#f3f6fa;color:#344b68}
.table-wrap{overflow-x:auto}
.alert{padding:12px;border-radius:6px;margin-bottom:15px;background:#dceeff;color:#174b78}
footer{text-align:center;color:#8793a4;padding:35px;font-size:13px}
.status{padding:5px 9px;border-radius:15px;background:#e6f1ff;color:#20558c}
.auth{max-width:430px;margin:70px auto}
.auth .panel{padding:30px}
@media(max-width:750px){.columns{grid-template-columns:1fr}nav{display:block}
nav a{display:inline-block;margin:10px 8px 0 0}.container{margin-top:20px}}
</style>
</head>
<body>
{% if session.get('user_id') %}
<nav>
<div class="brand">RDM · {{session.get('role','').capitalize()}}</div>
<div>
<a href="{{url_for('dashboard')}}">My Dashboard</a>
{% if session.get('role') == 'admin' %}
<a href="{{url_for('retailers')}}">Retailers</a>
<a href="{{url_for('distributors')}}">Distributors</a>
<a href="{{url_for('products')}}">All Products</a>
<a href="{{url_for('orders')}}">All Orders</a>
<a href="{{url_for('mining')}}">Data Mining</a>
{% elif session.get('role') == 'retailer' %}
<a href="{{url_for('products')}}">Shop Products</a>
<a href="{{url_for('orders')}}">My Orders</a>
{% elif session.get('role') == 'distributor' %}
<a href="{{url_for('products')}}">My Products</a>
<a href="{{url_for('orders')}}">Incoming Orders</a>
{% endif %}
<a href="{{url_for('logout')}}">Logout</a>
</div>
</nav>
{% endif %}
{% with messages=get_flashed_messages() %}
{% if messages %}
<div class="container">
{% for message in messages %}<div class="alert">{{message}}</div>{% endfor %}
</div>
{% endif %}
{% endwith %}
<div class="{{'container' if session.get('user_id') else 'auth'}}">
{{content|safe}}
</div>
<footer>Retailer–Distributor Management & Data Mining • Academic Project</footer>
</body>
</html>
"""


def page(content, **data):
    inner = render_template_string(content, **data)
    return render_template_string(BASE, content=inner)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("You do not have permission to open that page.")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------- LOGIN / REGISTER ----------------

@app.route("/")
def home():
    return redirect(url_for("dashboard") if session.get("user_id") else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        selected_role = request.form.get("role", "").strip().lower()
        con = connect()
        user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        con.close()
        if user and check_password_hash(user["password"], password) and user["role"] == selected_role:
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["role"] = user["role"]
            session["retailer_id"] = user["retailer_id"]
            session["distributor_id"] = user["distributor_id"]
            return redirect(url_for("dashboard"))
        flash("Invalid email, password or account type.")

    return page("""
    <div class="panel">
    <h1>RDM Login</h1><p class="subtitle">Choose your account type and sign in</p>
    <form method="post">
    <label>Login as</label><select name="role" required>
      <option value="">Select account type</option>
      <option value="admin">Admin</option><option value="retailer">Retailer</option>
      <option value="distributor">Distributor</option>
    </select>
    <label>Email</label><input type="email" name="email" required>
    <label>Password</label><input type="password" name="password" required>
    <button class="btn">Login</button></form>
    <p>New retailer or distributor? <a href="{{url_for('register')}}">Create account</a></p>
    <p><b>Admin demo:</b> admin@rdm.com / admin123</p>
    </div>
    """)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        role = request.form.get("role", "").strip().lower()
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if role not in ("retailer", "distributor"):
            flash("Choose Retailer or Distributor. Admin accounts are created separately.")
        elif len(password) < 6:
            flash("Password must contain at least 6 characters.")
        else:
            con = connect()
            try:
                cur = con.execute("INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                                  (name, email, generate_password_hash(password), role))
                user_id = cur.lastrowid
                if role == "retailer":
                    cur = con.execute("""INSERT INTO retailers(shop_name,owner_name,location,phone,email,user_id)
                        VALUES(?,?,?,?,?,?)""", (request.form["business_name"], name,
                        request.form.get("location", ""), request.form.get("phone", ""), email, user_id))
                    con.execute("UPDATE users SET retailer_id=? WHERE id=?", (cur.lastrowid, user_id))
                else:
                    cur = con.execute("""INSERT INTO distributors(company_name,name,location,phone,email,user_id)
                        VALUES(?,?,?,?,?,?)""", (request.form["business_name"], name,
                        request.form.get("location", ""), request.form.get("phone", ""), email, user_id))
                    con.execute("UPDATE users SET distributor_id=? WHERE id=?", (cur.lastrowid, user_id))
                con.commit()
                flash("Account created. Please log in using your selected account type.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                con.rollback()
                flash("This email is already registered.")
            finally:
                con.close()

    return page("""
    <div class="panel"><h1>Create Account</h1>
    <form method="post">
    <label>Account Type</label><select name="role" id="role" required onchange="toggleBusinessLabel()">
      <option value="retailer">Retailer</option><option value="distributor">Distributor</option>
    </select>
    <label>Your Name / Contact Person</label><input name="name" required>
    <label id="business-label">Shop Name</label><input name="business_name" required>
    <label>Location</label><input name="location">
    <label>Phone</label><input name="phone">
    <label>Email</label><input type="email" name="email" required>
    <label>Password (minimum 6 characters)</label><input type="password" name="password" minlength="6" required>
    <button class="btn">Create Account</button></form>
    <a href="{{url_for('login')}}">Back to login</a></div>
    <script>function toggleBusinessLabel(){document.getElementById('business-label').textContent=document.getElementById('role').value==='retailer'?'Shop Name':'Company Name';}</script>
    """)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------- ROLE-SPECIFIC DASHBOARDS ----------------

@app.route("/dashboard")
@login_required
def dashboard():
    role = session.get("role")
    con = connect()
    if role == "admin":
        stats = {
            "retailers": con.execute("SELECT COUNT(*) FROM retailers").fetchone()[0],
            "distributors": con.execute("SELECT COUNT(*) FROM distributors").fetchone()[0],
            "products": con.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            "orders": con.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            "value": con.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE status!='Cancelled'").fetchone()[0]
        }
        recent = con.execute("""SELECT o.*,r.shop_name,d.company_name FROM orders o
            JOIN retailers r ON r.id=o.retailer_id JOIN distributors d ON d.id=o.distributor_id
            ORDER BY o.id DESC LIMIT 10""").fetchall()
        con.close()
        return page("""<div class="hero"><h1>Administrator Dashboard</h1>
          <p>Welcome, {{name}}. Monitor the complete retailer–distributor system.</p></div>
          <div class="cards">{% for k,v in stats.items() %}<div class="card"><h3>{{k|capitalize}}</h3>
          <strong>{% if k=='value' %}₹{{'%.2f'|format(v)}}{% else %}{{v}}{% endif %}</strong></div>{% endfor %}</div>
          <div class="panel"><h2>All Recent Orders</h2><div class="table-wrap"><table>
          <tr><th>ID</th><th>Retailer</th><th>Distributor</th><th>Total</th><th>Status</th><th>Date</th></tr>
          {% for o in recent %}<tr><td>{{o.id}}</td><td>{{o.shop_name}}</td><td>{{o.company_name}}</td>
          <td>₹{{'%.2f'|format(o.total)}}</td><td>{{o.status}}</td><td>{{o.created_at}}</td></tr>
          {% else %}<tr><td colspan="6">No orders yet.</td></tr>{% endfor %}</table></div></div>""",
          name=session.get("user_name"),stats=stats,recent=recent)

    if role == "retailer":
        rid = session.get("retailer_id")
        profile = con.execute("SELECT * FROM retailers WHERE id=? AND user_id=?", (rid,session["user_id"])).fetchone()
        orders_count = con.execute("SELECT COUNT(*) FROM orders WHERE retailer_id=?", (rid,)).fetchone()[0] if rid else 0
        total = con.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE retailer_id=? AND status!='Cancelled'", (rid,)).fetchone()[0] if rid else 0
        recent = con.execute("""SELECT o.*,d.company_name FROM orders o JOIN distributors d ON d.id=o.distributor_id
            WHERE o.retailer_id=? ORDER BY o.id DESC LIMIT 10""", (rid,)).fetchall() if rid else []
        con.close()
        return page("""<div class="hero"><h1>Retailer Dashboard</h1><p>Welcome, {{name}}. This is your private shop workspace.</p></div>
          <div class="cards"><div class="card"><h3>My Orders</h3><strong>{{count}}</strong></div>
          <div class="card"><h3>My Purchase Value</h3><strong>₹{{'%.2f'|format(total)}}</strong></div></div>
          <div class="panel"><h2>My Business Information</h2>{% if profile %}<p><b>Shop:</b> {{profile.shop_name}}</p>
          <p><b>Owner:</b> {{profile.owner_name}}</p><p><b>Location:</b> {{profile.location}}</p><p><b>Phone:</b> {{profile.phone}}</p>
          {% endif %}</div><br><div class="panel"><h2>My Recent Orders</h2><div class="table-wrap"><table>
          <tr><th>Order</th><th>Distributor</th><th>Total</th><th>Status</th><th>Date</th></tr>
          {% for o in recent %}<tr><td>#{{o.id}}</td><td>{{o.company_name}}</td><td>₹{{'%.2f'|format(o.total)}}</td><td>{{o.status}}</td><td>{{o.created_at}}</td></tr>
          {% else %}<tr><td colspan="5">You have not placed any orders.</td></tr>{% endfor %}</table></div></div>""",
          name=session.get("user_name"),profile=profile,count=orders_count,total=total,recent=recent)

    did = session.get("distributor_id")
    profile = con.execute("SELECT * FROM distributors WHERE id=? AND user_id=?", (did,session["user_id"])).fetchone()
    product_count = con.execute("SELECT COUNT(*) FROM products WHERE distributor_id=?", (did,)).fetchone()[0] if did else 0
    pending = con.execute("SELECT COUNT(*) FROM orders WHERE distributor_id=? AND status='Pending'", (did,)).fetchone()[0] if did else 0
    recent = con.execute("""SELECT o.*,r.shop_name FROM orders o JOIN retailers r ON r.id=o.retailer_id
        WHERE o.distributor_id=? ORDER BY o.id DESC LIMIT 10""", (did,)).fetchall() if did else []
    con.close()
    return page("""<div class="hero"><h1>Distributor Dashboard</h1><p>Welcome, {{name}}. Manage your products and incoming retailer orders.</p></div>
      <div class="cards"><div class="card"><h3>My Products</h3><strong>{{product_count}}</strong></div>
      <div class="card"><h3>Pending Orders</h3><strong>{{pending}}</strong></div></div>
      <div class="panel"><h2>My Company Information</h2>{% if profile %}<p><b>Company:</b> {{profile.company_name}}</p>
      <p><b>Contact:</b> {{profile.name}}</p><p><b>Location:</b> {{profile.location}}</p><p><b>Phone:</b> {{profile.phone}}</p>{% endif %}</div>
      <br><div class="panel"><h2>Orders Assigned to Me</h2><div class="table-wrap"><table>
      <tr><th>Order</th><th>Retailer</th><th>Total</th><th>Status</th><th>Date</th></tr>
      {% for o in recent %}<tr><td>#{{o.id}}</td><td>{{o.shop_name}}</td><td>₹{{'%.2f'|format(o.total)}}</td><td>{{o.status}}</td><td>{{o.created_at}}</td></tr>
      {% else %}<tr><td colspan="5">No incoming orders.</td></tr>{% endfor %}</table></div></div>""",
      name=session.get("user_name"),profile=profile,product_count=product_count,pending=pending,recent=recent)


# ---------------- ADMIN: RETAILER AND DISTRIBUTOR DIRECTORY ----------------

@app.route("/retailers", methods=["GET", "POST"])
@role_required("admin")
def retailers():
    con=connect()
    if request.method=="POST":
        con.execute("INSERT INTO retailers(shop_name,owner_name,location,phone,email) VALUES(?,?,?,?,?)",
                    tuple(request.form[k] for k in ["shop_name","owner_name","location","phone","email"]))
        con.commit(); con.close(); flash("Retailer profile added."); return redirect(url_for("retailers"))
    rows=con.execute("SELECT * FROM retailers ORDER BY id DESC").fetchall(); con.close()
    return page("""<h1>Retailers</h1><p class="subtitle">Admin view: all retailer profiles</p>
      <div class="columns"><div class="panel"><h2>Add Retailer Record</h2><form method="post">
      <label>Shop Name</label><input name="shop_name" required><label>Owner</label><input name="owner_name" required>
      <label>Location</label><input name="location"><label>Phone</label><input name="phone"><label>Email</label><input name="email" type="email"><button class="btn">Add</button></form></div>
      <div class="panel"><h2>All Retailers</h2><div class="table-wrap"><table><tr><th>Shop</th><th>Owner</th><th>Location</th><th>Phone</th></tr>
      {% for r in rows %}<tr><td>{{r.shop_name}}</td><td>{{r.owner_name}}</td><td>{{r.location}}</td><td>{{r.phone}}</td></tr>{% else %}<tr><td colspan="4">No retailers.</td></tr>{% endfor %}</table></div></div></div>""",rows=rows)


@app.route("/distributors", methods=["GET", "POST"])
@role_required("admin")
def distributors():
    con=connect()
    if request.method=="POST":
        con.execute("INSERT INTO distributors(company_name,name,location,phone,email) VALUES(?,?,?,?,?)",
                    tuple(request.form[k] for k in ["company_name","name","location","phone","email"]))
        con.commit(); con.close(); flash("Distributor profile added."); return redirect(url_for("distributors"))
    rows=con.execute("SELECT * FROM distributors ORDER BY id DESC").fetchall(); con.close()
    return page("""<h1>Distributors</h1><p class="subtitle">Admin view: all distributor profiles</p>
      <div class="columns"><div class="panel"><h2>Add Distributor Record</h2><form method="post">
      <label>Company</label><input name="company_name" required><label>Contact Person</label><input name="name" required>
      <label>Location</label><input name="location"><label>Phone</label><input name="phone"><label>Email</label><input name="email" type="email"><button class="btn">Add</button></form></div>
      <div class="panel"><h2>All Distributors</h2><div class="table-wrap"><table><tr><th>Company</th><th>Contact</th><th>Location</th><th>Phone</th></tr>
      {% for d in rows %}<tr><td>{{d.company_name}}</td><td>{{d.name}}</td><td>{{d.location}}</td><td>{{d.phone}}</td></tr>{% else %}<tr><td colspan="4">No distributors.</td></tr>{% endfor %}</table></div></div></div>""",rows=rows)


# ---------------- PRODUCTS ----------------

@app.route("/products", methods=["GET", "POST"])
@login_required
def products():
    role=session.get("role"); did=session.get("distributor_id")
    con=connect()
    if request.method=="POST":
        if role not in ("admin","distributor"):
            con.close(); flash("Retailers cannot add products."); return redirect(url_for("products"))
        owner_id = did if role=="distributor" else request.form.get("distributor_id", type=int)
        if not owner_id or not con.execute("SELECT id FROM distributors WHERE id=?",(owner_id,)).fetchone():
            con.close(); flash("Select a valid distributor."); return redirect(url_for("products"))
        con.execute("INSERT INTO products(name,category,price,stock,distributor_id) VALUES(?,?,?,?,?)",
                    (request.form["name"],request.form.get("category",""),float(request.form["price"]),int(request.form["stock"]),owner_id))
        con.commit(); con.close(); flash("Product saved."); return redirect(url_for("products"))
    search=request.args.get("search","")
    if role=="distributor":
        rows=con.execute("SELECT p.*,d.company_name FROM products p LEFT JOIN distributors d ON d.id=p.distributor_id WHERE p.distributor_id=? AND (p.name LIKE ? OR p.category LIKE ?) ORDER BY p.id DESC",(did,f"%{search}%",f"%{search}%")).fetchall()
    else:
        rows=con.execute("SELECT p.*,d.company_name FROM products p LEFT JOIN distributors d ON d.id=p.distributor_id WHERE p.name LIKE ? OR p.category LIKE ? ORDER BY p.id DESC",(f"%{search}%",f"%{search}%")).fetchall()
    dist_list=con.execute("SELECT id,company_name FROM distributors ORDER BY company_name").fetchall() if role=="admin" else []
    con.close()
    return page("""<h1>{% if role=='retailer' %}Shop Products{% elif role=='distributor' %}My Products{% else %}All Products{% endif %}</h1>
      <p class="subtitle">{% if role=='retailer' %}Browse products available from distributors{% elif role=='distributor' %}Manage only your own catalogue{% else %}Administrator product overview{% endif %}</p>
      {% if role in ['admin','distributor'] %}<div class="panel"><h2>Add Product</h2><form method="post">
      <label>Product Name</label><input name="name" required><label>Category</label><input name="category">
      <label>Price (₹)</label><input type="number" name="price" step="0.01" min="0.01" required>
      <label>Stock</label><input type="number" name="stock" min="0" required>
      {% if role=='admin' %}<label>Distributor</label><select name="distributor_id" required>{% for d in dist_list %}<option value="{{d.id}}">{{d.company_name}}</option>{% endfor %}</select>{% endif %}
      <button class="btn">Save Product</button></form></div><br>{% endif %}
      <div class="panel"><h2>Product Catalogue</h2><form method="get"><input name="search" value="{{search}}" placeholder="Search products"><button class="btn">Search</button></form>
      <div class="table-wrap"><table><tr><th>Product</th><th>Category</th><th>Distributor</th><th>Price</th><th>Stock</th></tr>
      {% for p in rows %}<tr><td>{{p.name}}</td><td>{{p.category}}</td><td>{{p.company_name or 'Unassigned'}}</td><td>₹{{'%.2f'|format(p.price)}}</td><td>{{p.stock}}</td></tr>
      {% else %}<tr><td colspan="5">No products found.</td></tr>{% endfor %}</table></div></div>""",rows=rows,search=search,role=role,dist_list=dist_list)


# ---------------- ORDERS ----------------

@app.route("/orders", methods=["GET", "POST"])
@login_required
def orders():
    role = session.get("role")
    con = connect()

    if request.method == "POST":
        if role != "retailer":
            con.close()
            flash("Only retailers can place orders.")
            return redirect(url_for("orders"))

        rid = session.get("retailer_id")
        distributor_id = request.form.get("distributor_id", type=int)
        selected_ids = request.form.getlist("product_ids")

        # Remove duplicate/invalid product IDs and read a quantity for each item.
        try:
            product_ids = list(dict.fromkeys(int(pid) for pid in selected_ids))
            quantities = {
                pid: int(request.form.get(f"quantity_{pid}", "0"))
                for pid in product_ids
            }
        except (TypeError, ValueError):
            product_ids, quantities = [], {}

        if not rid or not distributor_id or not product_ids:
            flash("Choose a distributor and select at least one product.")
        elif any(qty < 1 for qty in quantities.values()):
            flash("Enter a quantity of at least 1 for every selected product.")
        else:
            placeholders = ",".join("?" for _ in product_ids)
            products = con.execute(
                f"""SELECT * FROM products
                    WHERE distributor_id=? AND id IN ({placeholders})""",
                [distributor_id, *product_ids]
            ).fetchall()
            product_map = {row["id"]: row for row in products}

            if len(product_map) != len(product_ids):
                flash("One or more selected products are invalid for this distributor.")
            elif any(quantities[pid] > product_map[pid]["stock"] for pid in product_ids):
                flash("One or more products do not have enough stock.")
            else:
                total = sum(product_map[pid]["price"] * quantities[pid]
                            for pid in product_ids)
                cur = con.execute(
                    """INSERT INTO orders(retailer_id,distributor_id,total,status)
                       VALUES(?,?,?,'Pending')""",
                    (rid, distributor_id, total)
                )
                oid = cur.lastrowid

                for pid in product_ids:
                    product = product_map[pid]
                    qty = quantities[pid]
                    con.execute(
                        """INSERT INTO order_items(order_id,product_id,quantity,price)
                           VALUES(?,?,?,?)""",
                        (oid, pid, qty, product["price"])
                    )
                    con.execute(
                        "UPDATE products SET stock=stock-? WHERE id=?",
                        (qty, pid)
                    )
                    con.execute(
                        """INSERT INTO inventory_history
                           (product_id,change_type,quantity,notes)
                           VALUES(?,?,?,?)""",
                        (pid, "Sale", qty, f"Order #{oid}")
                    )

                con.commit()
                flash(f"Order #{oid} placed with {len(product_ids)} product(s). "
                      "It is waiting for distributor acceptance.")

        con.close()
        return redirect(url_for("orders"))

    if role == "retailer":
        products_list = con.execute("""
            SELECT p.*,d.company_name
            FROM products p JOIN distributors d ON d.id=p.distributor_id
            WHERE p.stock>0
            ORDER BY d.company_name,p.name
        """).fetchall()
        distributor_list = con.execute("""
            SELECT DISTINCT d.id,d.company_name
            FROM distributors d JOIN products p ON p.distributor_id=d.id
            WHERE p.stock>0 ORDER BY d.company_name
        """).fetchall()
        history = con.execute("""
            SELECT o.*,d.company_name FROM orders o
            JOIN distributors d ON d.id=o.distributor_id
            WHERE o.retailer_id=? ORDER BY o.id DESC
        """, (session.get("retailer_id"),)).fetchall()
    elif role == "distributor":
        products_list = []
        distributor_list = []
        history = con.execute("""
            SELECT o.*,r.shop_name FROM orders o
            JOIN retailers r ON r.id=o.retailer_id
            WHERE o.distributor_id=? ORDER BY o.id DESC
        """, (session.get("distributor_id"),)).fetchall()
    else:
        products_list = []
        distributor_list = []
        history = con.execute("""
            SELECT o.*,r.shop_name,d.company_name FROM orders o
            JOIN retailers r ON r.id=o.retailer_id
            JOIN distributors d ON d.id=o.distributor_id
            ORDER BY o.id DESC
        """).fetchall()

    # Attach each order's item summary for the order-history table.
    order_summaries = {}
    for order in history:
        item_rows = con.execute("""
            SELECT p.name,oi.quantity
            FROM order_items oi JOIN products p ON p.id=oi.product_id
            WHERE oi.order_id=? ORDER BY p.name
        """, (order["id"],)).fetchall()
        order_items_text = ", ".join(
            f'{item["name"]} × {item["quantity"]}' for item in item_rows
        )
        # sqlite3.Row is immutable; store summaries separately below.
        order_summaries[order["id"]] = order_items_text

    con.close()

    return page("""<h1>{% if role=='retailer' %}My Orders{% elif role=='distributor' %}Incoming Orders{% else %}All System Orders{% endif %}</h1>
      <p class="subtitle">{% if role=='retailer' %}Place orders containing one or more products and track your purchases{% elif role=='distributor' %}Accept and process orders assigned to your company{% else %}Administrator can monitor every order{% endif %}</p>
      {% if role=='retailer' %}
      <div class="panel"><h2>Place New Order</h2>
      <form method="post" id="retailer-order-form">
      <label>Select Distributor</label>
      <select name="distributor_id" id="order-distributor" required>
        <option value="">Choose a distributor</option>
        {% for d in distributor_list %}<option value="{{d.id}}">{{d.company_name}}</option>{% endfor %}
      </select>
      <p class="subtitle">Select multiple products from the same distributor and enter each quantity.</p>
      <div class="table-wrap"><table>
        <tr><th>Select</th><th>Product</th><th>Price</th><th>Available Stock</th><th>Quantity</th></tr>
        {% for p in products_list %}
        <tr class="product-row" data-distributor="{{p.distributor_id}}">
          <td><input class="product-check" type="checkbox" name="product_ids" value="{{p.id}}" style="width:auto"></td>
          <td>{{p.name}}</td><td>₹{{'%.2f'|format(p.price)}}</td><td>{{p.stock}}</td>
          <td><input class="quantity-input" type="number" name="quantity_{{p.id}}" min="1" max="{{p.stock}}" value="1" disabled style="max-width:100px"></td>
        </tr>
        {% endfor %}
      </table></div>
      <p id="selection-help" class="subtitle">Choose a distributor to view its products.</p>
      <button class="btn" type="submit">Place Order</button></form></div>
      <script>
      (function(){
        const distributor=document.getElementById('order-distributor');
        const rows=Array.from(document.querySelectorAll('.product-row'));
        const help=document.getElementById('selection-help');
        function updateProducts(){
          const selected=distributor.value;
          rows.forEach(row=>{
            const visible=!!selected && row.dataset.distributor===selected;
            row.hidden=!visible;
            const checkbox=row.querySelector('.product-check');
            const quantity=row.querySelector('.quantity-input');
            if(!visible){checkbox.checked=false; quantity.disabled=true;}
            else {quantity.disabled=!checkbox.checked;}
          });
          help.textContent=selected
            ? 'Tick every product you want in this order, then enter its quantity.'
            : 'Choose a distributor to view its products.';
        }
        rows.forEach(row=>{
          row.querySelector('.product-check').addEventListener('change',event=>{
            row.querySelector('.quantity-input').disabled=!event.target.checked;
          });
        });
        distributor.addEventListener('change',updateProducts);
        updateProducts();
      })();
      </script><br>
      {% endif %}
      <div class="panel"><h2>{% if role=='retailer' %}My Purchase History{% elif role=='distributor' %}Orders for My Company{% else %}All Orders{% endif %}</h2><div class="table-wrap"><table>
      <tr><th>ID</th>{% if role!='retailer' %}<th>Retailer</th>{% endif %}{% if role!='distributor' %}<th>Distributor</th>{% endif %}<th>Products</th><th>Total</th><th>Status</th><th>Date</th>{% if role=='distributor' %}<th>Action</th>{% endif %}</tr>
      {% for o in history %}<tr><td>#{{o.id}}</td>{% if role!='retailer' %}<td>{{o.shop_name}}</td>{% endif %}{% if role!='distributor' %}<td>{{o.company_name}}</td>{% endif %}
      <td>{{order_summaries.get(o.id,'—')}}</td><td>₹{{'%.2f'|format(o.total)}}</td><td><span class="status">{{o.status}}</span></td><td>{{o.created_at}}</td>
      {% if role=='distributor' %}<td>{% if o.status=='Pending' %}<form method="post" action="{{url_for('update_order',order_id=o.id)}}"><button class="btn btn-small" name="status" value="Accepted">Accept</button> <button class="btn btn-danger btn-small" name="status" value="Cancelled">Reject</button></form>
      {% elif o.status=='Accepted' %}<form method="post" action="{{url_for('update_order',order_id=o.id)}}"><button class="btn btn-small" name="status" value="Processing">Start Processing</button></form>
      {% elif o.status=='Processing' %}<form method="post" action="{{url_for('update_order',order_id=o.id)}}"><button class="btn btn-small" name="status" value="Shipped">Mark Shipped</button></form>
      {% elif o.status=='Shipped' %}<form method="post" action="{{url_for('update_order',order_id=o.id)}}"><button class="btn btn-small" name="status" value="Delivered">Mark Delivered</button></form>{% else %}—{% endif %}</td>{% endif %}</tr>
      {% else %}<tr><td colspan="8">No orders found for your account.</td></tr>{% endfor %}</table></div></div>""",
       history=history, products_list=products_list, distributor_list=distributor_list,
       order_summaries=order_summaries, role=role)


@app.route("/orders/update/<int:order_id>", methods=["POST"])
@role_required("distributor")
def update_order(order_id):
    status=request.form.get("status","")
    allowed={"Pending":["Accepted","Cancelled"],"Accepted":["Processing"],"Processing":["Shipped"],"Shipped":["Delivered"]}
    con=connect()
    order=con.execute("SELECT * FROM orders WHERE id=? AND distributor_id=?",(order_id,session.get("distributor_id"))).fetchone()
    if not order:
        flash("Order not found or it does not belong to your distributor account.")
    elif status not in allowed.get(order["status"],[]):
        flash("That order status change is not allowed.")
    else:
        if status=="Cancelled":
            items=con.execute("SELECT * FROM order_items WHERE order_id=?",(order_id,)).fetchall()
            for item in items:
                con.execute("UPDATE products SET stock=stock+? WHERE id=?",(item["quantity"],item["product_id"]))
                con.execute("INSERT INTO inventory_history(product_id,change_type,quantity,notes) VALUES(?,?,?,?)",(item["product_id"],"Return",item["quantity"],f"Rejected order #{order_id}"))
        con.execute("UPDATE orders SET status=? WHERE id=?",(status,order_id)); con.commit()
        flash(f"Order #{order_id} updated to {status}.")
    con.close(); return redirect(url_for("orders"))


# ---------------- DATA MINING ----------------

@app.route("/mining")
@role_required("admin")
def mining():
    return page("""
    <h1>Data Mining</h1>
    <p class="subtitle">Discover patterns and insights from retailer transactions</p>
    <div class="cards">
    <div class="card"><h3>Association Rule Mining</h3>
    <p>Discover products frequently purchased together using Apriori.</p>
    <a class="btn" href="{{url_for('association')}}">Run Apriori</a></div>
    <div class="card"><h3>Retailer Segmentation</h3>
    <p>Group retailers according to purchase behaviour using K-Means.</p>
    <a class="btn" href="{{url_for('clustering')}}">Run Clustering</a></div>
    <div class="card"><h3>Demand Prediction</h3>
    <p>Estimate product demand using a Random Forest model.</p>
    <a class="btn" href="{{url_for('prediction')}}">Predict Demand</a></div>
    </div>
    """)


@app.route("/mining/association", methods=["GET", "POST"])
@role_required("admin")
def association():
    # Read thresholds from the page so the administrator can adjust the analysis.
    try:
        min_support = float(request.values.get("support", "0.20"))
        min_confidence = float(request.values.get("confidence", "0.50"))
    except ValueError:
        min_support, min_confidence = 0.20, 0.50
    min_support = min(1.0, max(0.01, min_support))
    min_confidence = min(1.0, max(0.01, min_confidence))

    con = connect()
    records = con.execute("""
        SELECT oi.order_id, p.name
        FROM order_items oi
        JOIN products p ON p.id=oi.product_id
        JOIN orders o ON o.id=oi.order_id
        WHERE o.status!='Cancelled'
        ORDER BY oi.order_id, p.name
    """).fetchall()
    con.close()

    baskets = {}
    for row in records:
        baskets.setdefault(row["order_id"], set()).add(row["name"])
    transactions = list(baskets.values())
    transaction_count = len(transactions)

    # Generate frequent itemsets and rules directly from the order baskets.
    # This keeps the Apriori page independent of optional ML packages.
    from itertools import combinations

    item_support = {}
    if transaction_count:
        unique_items = sorted(set().union(*transactions))
        current_itemsets = [(item,) for item in unique_items]
        frequent_itemsets = {}

        while current_itemsets:
            next_level = []
            for itemset in current_itemsets:
                count = sum(set(itemset).issubset(basket) for basket in transactions)
                support_value = count / transaction_count
                if support_value + 1e-12 >= min_support:
                    frequent_itemsets[itemset] = support_value
                    item_support[frozenset(itemset)] = support_value
                    next_level.append(itemset)

            if not next_level:
                break

            next_size = len(next_level[0]) + 1
            candidates = set()
            for left, right in combinations(next_level, 2):
                candidate = tuple(sorted(set(left) | set(right)))
                if len(candidate) == next_size and all(
                    tuple(sorted(subset)) in frequent_itemsets
                    for subset in combinations(candidate, next_size - 1)
                ):
                    candidates.add(candidate)
            current_itemsets = sorted(candidates)

    rules = []
    for itemset, support_value in item_support.items():
        if len(itemset) < 2:
            continue
        items = sorted(itemset)
        for size in range(1, len(items)):
            for antecedent_tuple in combinations(items, size):
                antecedent = frozenset(antecedent_tuple)
                consequent = itemset - antecedent
                antecedent_support = item_support.get(antecedent)
                consequent_support = item_support.get(consequent)
                if not antecedent_support or not consequent_support:
                    continue
                confidence_value = support_value / antecedent_support
                lift_value = confidence_value / consequent_support
                if confidence_value + 1e-12 >= min_confidence:
                    rules.append({
                        "a": ", ".join(sorted(antecedent)),
                        "b": ", ".join(sorted(consequent)),
                        "support": round(support_value, 3),
                        "confidence": round(confidence_value, 3),
                        "lift": round(lift_value, 3)
                    })

    rules.sort(key=lambda rule: (rule["lift"], rule["confidence"], rule["support"]), reverse=True)
    rules = rules[:30]

    multi_product_orders = sum(1 for basket in transactions if len(basket) >= 2)
    if not transaction_count:
        message = "No completed order data is available for Apriori analysis."
    elif not multi_product_orders:
        message = ("Your database currently has orders, but every order contains only one product. "
                   "Place multi-product orders to generate association rules.")
    elif not rules:
        message = ("Multi-product orders were found, but no rules meet the selected thresholds. "
                   "Try lowering minimum support or confidence.")
    else:
        message = "Apriori association rules generated from your database orders."

    return page("""
    <h1>Apriori — Market Basket Analysis</h1>
    <p class="subtitle">{{message}}</p>
    <div class="cards">
      <div class="card"><h3>Total Transactions</h3><strong>{{transaction_count}}</strong></div>
      <div class="card"><h3>Multi-product Orders</h3><strong>{{multi_product_orders}}</strong></div>
      <div class="card"><h3>Association Rules</h3><strong>{{rules|length}}</strong></div>
    </div>
    <div class="panel">
      <h2>Analysis Settings</h2>
      <form action="{{url_for('association')}}" method="post">
        <label>Minimum Support (0.01 to 1.00)</label>
        <input type="number" name="support" min="0.01" max="1" step="0.01" value="{{support}}" required>
        <label>Minimum Confidence (0.01 to 1.00)</label>
        <input type="number" name="confidence" min="0.01" max="1" step="0.01" value="{{confidence}}" required>
        <button class="btn" type="submit">Run Apriori</button>
      </form>
      <p class="subtitle">Support is the proportion of orders containing both sides of a rule. Confidence is the likelihood of the second item group appearing when the first group appears. Lift compares that likelihood with the second group’s overall frequency.</p>
    </div><br>
    <div class="panel"><h2>Association Rules</h2><div class="table-wrap"><table>
      <tr><th>If customer buys</th><th>May also buy</th><th>Support</th><th>Confidence</th><th>Lift</th></tr>
      {% for r in rules %}
      <tr><td>{{r.a}}</td><td>{{r.b}}</td><td>{{'%.1f'|format(r.support*100)}}%</td>
      <td>{{'%.1f'|format(r.confidence*100)}}%</td><td>{{r.lift}}</td></tr>
      {% else %}<tr><td colspan="5">No association rules meet these settings yet.</td></tr>{% endfor %}
    </table></div></div>
    <p><a class="btn" href="{{url_for('mining')}}">Back to Data Mining</a></p>
    """, rules=rules, message=message, transaction_count=transaction_count,
       multi_product_orders=multi_product_orders, support=min_support,
       confidence=min_confidence)


@app.route("/mining/clustering")
@role_required("admin")
def clustering():
    import pandas as pd
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler

    con = connect()
    data = pd.read_sql_query("""
        SELECT r.id,r.shop_name,
        COUNT(DISTINCT o.id) AS orders,
        COALESCE(SUM(CASE WHEN o.status!='Cancelled'
        THEN o.total ELSE 0 END),0) AS purchase_value
        FROM retailers r LEFT JOIN orders o ON o.retailer_id=r.id
        GROUP BY r.id,r.shop_name
    """, con)
    con.close()

    rows = []
    message = "At least two retailers are needed."
    if len(data) >= 2:
        features = data[["orders", "purchase_value"]]
        scaled = StandardScaler().fit_transform(features)
        data["cluster"] = KMeans(
            n_clusters=min(3, len(data)), random_state=42, n_init=10
        ).fit_predict(scaled)
        rows = data.to_dict("records")
        message = "Retailers grouped using K-Means clustering."

    return page("""
    <h1>Retailer Segmentation — K-Means</h1>
    <p class="subtitle">{{message}}</p>
    <div class="panel"><div class="table-wrap"><table>
    <tr><th>Retailer</th><th>Number of Orders</th>
    <th>Purchase Value</th><th>Cluster</th></tr>
    {% for r in rows %}
    <tr><td>{{r.shop_name}}</td><td>{{r.orders}}</td>
    <td>₹{{'%.2f'|format(r.purchase_value)}}</td><td>{{r.cluster}}</td></tr>
    {% else %}<tr><td colspan="4">No clustering results available.</td></tr>{% endfor %}
    </table></div></div>
    <p><a class="btn" href="{{url_for('mining')}}">Back to Data Mining</a></p>
    """, rows=rows, message=message)


@app.route("/mining/prediction")
@role_required("admin")
def prediction():
    import pandas as pd
    from sklearn.ensemble import RandomForestRegressor

    con = connect()
    data = pd.read_sql_query("""
        SELECT p.name AS product,date(o.created_at) AS day,
        SUM(oi.quantity) AS quantity
        FROM order_items oi JOIN products p ON p.id=oi.product_id
        JOIN orders o ON o.id=oi.order_id
        WHERE o.status!='Cancelled'
        GROUP BY p.id,date(o.created_at)
        ORDER BY day
    """, con)
    con.close()

    rows = []
    message = "More sales history is required for demand prediction."

    for product, group in data.groupby("product"):
        series = group.groupby("day")["quantity"].sum().sort_index()
        if len(series) < 5:
            continue

        frame = pd.DataFrame({"quantity": series})
        frame["lag1"] = frame["quantity"].shift(1)
        frame["lag2"] = frame["quantity"].shift(2)
        frame["avg3"] = frame["quantity"].shift(1).rolling(3).mean()
        train = frame.dropna()

        if len(train) < 2:
            continue

        model = RandomForestRegressor(n_estimators=100, random_state=42)
        model.fit(train[["lag1", "lag2", "avg3"]], train["quantity"])
        last = frame.dropna().iloc[-1]
        prediction_value = model.predict([[
            last["quantity"], last["lag1"], last["avg3"]
        ]])[0]

        rows.append({
            "product": product,
            "quantity": max(0, round(float(prediction_value), 1))
        })

    if rows:
        message = "Random Forest demand estimates generated from available sales history."

    return page("""
    <h1>Demand Prediction — Random Forest</h1>
    <p class="subtitle">{{message}}</p>
    <div class="panel"><div class="table-wrap"><table>
    <tr><th>Product</th><th>Estimated Next-period Quantity</th></tr>
    {% for r in rows %}
    <tr><td>{{r.product}}</td><td>{{r.quantity}}</td></tr>
    {% else %}<tr><td colspan="2">Not enough historical sales data. Create orders on multiple dates.</td></tr>{% endfor %}
    </table></div></div>
    <p><a class="btn" href="{{url_for('mining')}}">Back to Data Mining</a></p>
    """, rows=rows, message=message)


# ---------------- START APPLICATION ----------------

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
