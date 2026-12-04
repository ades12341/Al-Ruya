import sqlite3
from datetime import datetime, date
import os
from werkzeug.security import generate_password_hash, check_password_hash
import config

def get_db():
    conn = sqlite3.connect(config.DATABASE_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    # Enable foreign key support and better concurrency handling
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn

def calculate_age(dob_str):
    if not dob_str:
        return 0
    try:
        birth = datetime.strptime(dob_str, "%Y-%m-%d").date()
        today = date.today()
        age = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
        return max(0, age)
    except Exception:
        return 0

def get_department_by_age(age, manual_override=""):
    if manual_override and manual_override in ("scouts", "friends"):
        return manual_override
    if age < 15:
        return "scouts"
    return "friends"

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Users table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'admin',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_login TIMESTAMP
    );
    """)

    # Departments table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS departments (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        age_rule TEXT NOT NULL,
        logo TEXT NOT NULL,
        description TEXT
    );
    """)

    # Registrations table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS registrations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        reg_number TEXT UNIQUE,
        name TEXT NOT NULL,
        lname TEXT,
        dob TEXT NOT NULL,
        age INTEGER NOT NULL,
        family INTEGER,
        school TEXT,
        home TEXT,
        phone TEXT NOT NULL,
        natid TEXT,
        joined TEXT,
        program TEXT,
        height REAL,
        weight REAL,
        health TEXT,
        skills TEXT,
        books INTEGER,
        goal TEXT,
        barriers TEXT,
        notes TEXT,
        photo_path TEXT,
        id_card_path TEXT,
        department_id TEXT NOT NULL,
        manual_override TEXT DEFAULT '',
        is_favorite INTEGER DEFAULT 0,
        created_by TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (department_id) REFERENCES departments(id)
    );
    """)

    # Activity logs table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL,
        action TEXT NOT NULL,
        details TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Site settings table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS site_settings (
        key TEXT PRIMARY KEY,
        value TEXT,
        category TEXT DEFAULT 'general',
        description TEXT,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Seed departments
    departments = [
        ("scouts", "كشافة الرحمة", "أقل من 15 سنة", "scout_logo.jpg", "مخصص للفتيان والأشبال الأقل من 15 سنة لتنمية المهارات الكشفية والتربوية والبدنية"),
        ("friends", "رابطة الصديق المؤمن", "15 سنة فما فوق", "sadiq_logo.png", "مخصص للشباب من عمر 15 سنة فما فوق للبرامج الإيمانية والتطويرية والريادية والأنشطة الشبابية")
    ]
    cursor.executemany("""
    INSERT OR IGNORE INTO departments (id, name, age_rule, logo, description)
    VALUES (?, ?, ?, ?, ?)
    """, departments)

    # Seed initial Admin user: Markan
    admin = cursor.execute("SELECT * FROM users WHERE username = ?", (config.DEFAULT_ADMIN_USER,)).fetchone()
    if not admin:
        hashed = generate_password_hash(config.DEFAULT_ADMIN_PASS)
        cursor.execute("""
        INSERT INTO users (username, password_hash, full_name, role)
        VALUES (?, ?, ?, 'superadmin')
        """, (config.DEFAULT_ADMIN_USER, hashed, config.DEFAULT_ADMIN_NAME))
    else:
        # Ensure Markan has superadmin role
        cursor.execute("UPDATE users SET role = 'superadmin' WHERE username = ?", (config.DEFAULT_ADMIN_USER,))

    # Seed default settings
    default_settings = [
        ('site_name', 'الرؤية للتسجيل', 'general', 'الاسم الرسمي للمنصة'),
        ('org_name', 'إدارة التسجيل المركزي والأنشطة', 'general', 'اسم الجهة المشرفة'),
        ('session_timeout', '120', 'security', 'مدة انتهاء الجلسة بالدقائق'),
        ('allow_duplicates', '0', 'security', 'منع تكرار التسجيل لنفس الشخص برقم الهاتف'),
        ('default_theme', 'light', 'appearance', 'المظهر الافتراضي للموقع'),
        ('system_status', 'open', 'general', 'حالة بوابة التسجيل (open/closed)'),
        ('contact_support', 'support@al-ruya.org', 'general', 'البريد الإلكتروني للدعم الفني')
    ]
    cursor.executemany("""
    INSERT OR IGNORE INTO site_settings (key, value, category, description)
    VALUES (?, ?, ?, ?)
    """, default_settings)

    conn.commit()
    conn.close()

def log_activity(username, action, details=""):
    try:
        conn = get_db()
        conn.execute("INSERT INTO activity_logs (username, action, details) VALUES (?, ?, ?)",
                     (username, action, details))
        conn.commit()
        conn.close()
    except Exception:
        pass

def get_stats():
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
    scouts_count = conn.execute("SELECT COUNT(*) FROM registrations WHERE department_id = 'scouts'").fetchone()[0]
    friends_count = conn.execute("SELECT COUNT(*) FROM registrations WHERE department_id = 'friends'").fetchone()[0]
    favorites_count = conn.execute("SELECT COUNT(*) FROM registrations WHERE is_favorite = 1").fetchone()[0]
    admins_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    conn.close()
    return {
        "total": total,
        "scouts": scouts_count,
        "friends": friends_count,
        "favorites": favorites_count,
        "admins": admins_count
    }

def get_setting(key, default=None):
    try:
        conn = get_db()
        row = conn.execute("SELECT value FROM site_settings WHERE key = ?", (key,)).fetchone()
        conn.close()
        return row['value'] if row else default
    except Exception:
        return default

def set_setting(key, value):
    try:
        conn = get_db()
        conn.execute("""
        INSERT INTO site_settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP
        """, (key, value))
        conn.commit()
        conn.close()
        return True
    except Exception:
        return False

def get_all_settings():
    conn = get_db()
    rows = conn.execute("SELECT * FROM site_settings").fetchall()
    conn.close()
    settings = {}
    for r in rows:
        settings[r['key']] = r['value']
    return settings

def check_duplicate(name, phone, natid=None, exclude_id=None):
    conn = get_db()
    query = """
    SELECT id, name, phone, natid FROM registrations
    WHERE (phone = ? OR (natid IS NOT NULL AND natid != '' AND natid = ?) OR name = ?)
    """
    params = [phone, natid or "___NON_EXISTENT___", name]
    if exclude_id:
        query += " AND id != ?"
        params.append(exclude_id)
    
    match = conn.execute(query, params).fetchone()
    conn.close()
    return match

def generate_reg_number(conn):
    # Use timestamp to ensure uniqueness across parallel registrations
    year = datetime.now().year
    # Include microseconds to avoid collisions even if count duplicates
    timestamp = datetime.now().strftime('%m%d%H%M%S%f')
    return f"RY-{year}-{timestamp}"
