import os
import uuid
import csv
import io
import json
import base64
from functools import wraps
from datetime import datetime

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, jsonify, Response, send_file
)
from werkzeug.security import generate_password_hash, check_password_hash

import config
import database
import gemini_service

app = Flask(__name__)
app.config['SECRET_KEY'] = config.SECRET_KEY
app.config['UPLOAD_FOLDER'] = config.UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = config.MAX_CONTENT_LENGTH

# Initialize database
database.init_db()

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in config.ALLOWED_EXTENSIONS

def save_uploaded_file(file_storage, prefix="img"):
    if not file_storage or file_storage.filename == '':
        return None
    if allowed_file(file_storage.filename):
        ext = file_storage.filename.rsplit('.', 1)[1].lower()
        unique_name = f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
        file_storage.save(filepath)
        return f"/static/uploads/{unique_name}"
    return None

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('يرجى تسجيل الدخول للوصول إلى النظام.', 'warning')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

@app.context_processor
def inject_global_data():
    current_user = None
    is_owner = False
    if 'user_id' in session:
        conn = database.get_db()
        current_user = conn.execute(
            "SELECT id, username, full_name, role FROM users WHERE id = ?",
            (session['user_id'],)
        ).fetchone()
        conn.close()
        if current_user:
            is_owner = (current_user['role'] == 'superadmin' or current_user['username'] == 'Markan')
    return {
        'current_user': current_user,
        'is_owner': is_owner,
        'stats': database.get_stats() if 'user_id' in session else None,
        'now_year': datetime.now().year,
        'site_settings': database.get_all_settings() if 'user_id' in session else {}
    }

# ----------------- Authentication Routes -----------------

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('يرجى إدخال اسم المستخدم وكلمة المرور.', 'danger')
            return render_template('login.html')

        conn = database.get_db()
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['full_name'] = user['full_name']
            session['role'] = user['role']

            conn.execute("UPDATE users SET last_login = ? WHERE id = ?", 
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user['id']))
            conn.commit()
            conn.close()

            database.log_activity(username, "تسجيل دخول", "تم تسجيل الدخول بنجاح")
            flash(f'مرحباً بك يا {user["full_name"]} في منصة الرؤية للتسجيل.', 'success')

            next_page = request.args.get('next')
            if next_page and not next_page.startswith('http'):
                return redirect(next_page)
            return redirect(url_for('index'))
        else:
            conn.close()
            flash('اسم المستخدم أو كلمة المرور غير صحيحة.', 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    username = session.get('username', 'مشرف')
    database.log_activity(username, "تسجيل خروج", "تم تسجيل الخروج")
    session.clear()
    flash('تم تسجيل الخروج بنجاح.', 'info')
    return redirect(url_for('login'))

# ----------------- Main Pages -----------------

@app.route('/index.html')
def serve_index_html():
    return send_file('index.html')

@app.route('/')
@login_required
def index():
    dept_filter = request.args.get('dept', 'all')
    search_query = request.args.get('q', '').strip()
    sort_by = request.args.get('sort', 'newest')

    conn = database.get_db()
    query = "SELECT * FROM registrations WHERE 1=1"
    params = []

    if dept_filter in ('scouts', 'friends'):
        query += " AND department_id = ?"
        params.append(dept_filter)

    if search_query:
        query += " AND (name LIKE ? OR lname LIKE ? OR phone LIKE ? OR school LIKE ? OR home LIKE ?)"
        wildcard = f"%{search_query}%"
        params.extend([wildcard, wildcard, wildcard, wildcard, wildcard])

    if sort_by == 'name_asc':
        query += " ORDER BY name ASC"
    elif sort_by == 'name_desc':
        query += " ORDER BY name DESC"
    elif sort_by == 'age_asc':
        query += " ORDER BY age ASC"
    elif sort_by == 'age_desc':
        query += " ORDER BY age DESC"
    else:
        query += " ORDER BY created_at DESC"

    people = conn.execute(query, params).fetchall()
    conn.close()

    return render_template(
        'index.html',
        people=people,
        dept_filter=dept_filter,
        search_query=search_query,
        sort_by=sort_by
    )

@app.route('/departments')
@login_required
def departments():
    conn = database.get_db()
    scouts_count = conn.execute("SELECT COUNT(*) FROM registrations WHERE department_id = 'scouts'").fetchone()[0]
    friends_count = conn.execute("SELECT COUNT(*) FROM registrations WHERE department_id = 'friends'").fetchone()[0]
    scouts_dept = conn.execute("SELECT * FROM departments WHERE id = 'scouts'").fetchone()
    friends_dept = conn.execute("SELECT * FROM departments WHERE id = 'friends'").fetchone()
    conn.close()

    return render_template(
        'departments.html',
        scouts_count=scouts_count,
        friends_count=friends_count,
        scouts_dept=scouts_dept,
        friends_dept=friends_dept
    )

@app.route('/department/<dept_id>')
@login_required
def department_detail(dept_id):
    if dept_id not in ('scouts', 'friends'):
        flash('القسم المطلوب غير موجود في النظام.', 'danger')
        return redirect(url_for('departments'))

    search_query = request.args.get('q', '').strip()
    sort_by = request.args.get('sort', 'newest')

    conn = database.get_db()
    dept = conn.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()

    query = "SELECT * FROM registrations WHERE department_id = ?"
    params = [dept_id]

    if search_query:
        query += " AND (name LIKE ? OR lname LIKE ? OR phone LIKE ? OR school LIKE ? OR home LIKE ?)"
        wildcard = f"%{search_query}%"
        params.extend([wildcard, wildcard, wildcard, wildcard, wildcard])

    if sort_by == 'name_asc':
        query += " ORDER BY name ASC"
    elif sort_by == 'name_desc':
        query += " ORDER BY name DESC"
    elif sort_by == 'age_asc':
        query += " ORDER BY age ASC"
    elif sort_by == 'age_desc':
        query += " ORDER BY age DESC"
    else:
        query += " ORDER BY created_at DESC"

    people = conn.execute(query, params).fetchall()
    conn.close()

    return render_template(
        'department_detail.html',
        dept=dept,
        people=people,
        search_query=search_query,
        sort_by=sort_by
    )

@app.route('/favorites')
@login_required
def favorites():
    search_query = request.args.get('q', '').strip()
    conn = database.get_db()

    query = "SELECT * FROM registrations WHERE is_favorite = 1"
    params = []

    if search_query:
        query += " AND (name LIKE ? OR lname LIKE ? OR phone LIKE ?)"
        wildcard = f"%{search_query}%"
        params.extend([wildcard, wildcard, wildcard])

    query += " ORDER BY updated_at DESC"
    favorites = conn.execute(query, params).fetchall()
    conn.close()

    return render_template('favorites.html', favorites=favorites, search_query=search_query)

# ----------------- Registration CRUD -----------------

@app.route('/register', methods=['GET', 'POST'])
@login_required
def register():
    preselect_dept = request.args.get('dept', '')

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        lname = request.form.get('lname', '').strip()
        dob = request.form.get('dob', '').strip()
        family = request.form.get('family', '')
        school = request.form.get('school', '').strip()
        home = request.form.get('home', '').strip()
        phone = request.form.get('phone', '').strip()
        natid = request.form.get('natid', '').strip()
        joined = request.form.get('joined', '').strip()
        program = request.form.get('program', '').strip()
        height = request.form.get('height', '')
        weight = request.form.get('weight', '')
        health = request.form.get('health', '').strip()
        skills = request.form.get('skills', '').strip()
        books = request.form.get('books', '')
        goal = request.form.get('goal', '').strip()
        barriers = request.form.get('barriers', '').strip()
        notes = request.form.get('notes', '').strip()
        manual_override = request.form.get('manual_override', '').strip()

        # Validation
        if not name:
            flash('حقل الاسم الكامل مطلوب.', 'danger')
            return render_template('register.html', form_data=request.form, preselect_dept=preselect_dept)
        if not dob:
            flash('حقل تاريخ الميلاد (المواليد) مطلوب لحساب القسم المناسب.', 'danger')
            return render_template('register.html', form_data=request.form, preselect_dept=preselect_dept)
        if not phone:
            flash('حقل رقم الهاتف مطلوب.', 'danger')
            return render_template('register.html', form_data=request.form, preselect_dept=preselect_dept)

        # Check duplicate
        dup = database.check_duplicate(name, phone, natid)
        if dup:
            flash(f'تنبيه: مسجل مسبقاً بنفس الاسم أو رقم الهاتف (رقم القيد: {dup["id"]}). يرجى التأكد لتجنب تكرار التسجيل.', 'warning')

        # Calculate Age and Determine Department Automatically
        age = database.calculate_age(dob)
        dept_id = database.get_department_by_age(age, manual_override)

        # Handle image uploads
        photo_file = request.files.get('photo')
        id_card_file = request.files.get('id_card')
        ai_photo_path = request.form.get('ai_photo_path', '').strip()

        photo_path = ai_photo_path if ai_photo_path else save_uploaded_file(photo_file, prefix="photo")
        id_card_path = save_uploaded_file(id_card_file, prefix="idcard")

        conn = database.get_db()
        reg_number = database.generate_reg_number(conn)

        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO registrations (
            reg_number, name, lname, dob, age, family, school, home, phone,
            natid, joined, program, height, weight, health, skills, books,
            goal, barriers, notes, photo_path, id_card_path, department_id,
            manual_override, created_by
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        """, (
            reg_number, name, lname, dob, age,
            int(family) if family else None,
            school, home, phone, natid, joined, program,
            float(height) if height else None,
            float(weight) if weight else None,
            health, skills,
            int(books) if books else None,
            goal, barriers, notes, photo_path, id_card_path,
            dept_id, manual_override, session.get('username')
        ))
        new_id = cursor.lastrowid
        conn.commit()
        conn.close()

        dept_name = "كشافة الرحمة" if dept_id == 'scouts' else "رابطة الصديق المؤمن"
        database.log_activity(
            session.get('username'),
            "تسجيل شخص جديد",
            f"تم تسجيل {name} {lname} في قسم {dept_name} (العمر: {age} سنة)"
        )

        flash(f'تم تسجيل {name} بنجاح وتوزيعه تلقائياً على قسم «{dept_name}» بناءً على العمر ({age} سنة).', 'success')
        return redirect(url_for('person_detail', person_id=new_id))

    return render_template('register.html', preselect_dept=preselect_dept, form_data={})

@app.route('/person/<int:person_id>')
@login_required
def person_detail(person_id):
    conn = database.get_db()
    person = conn.execute("SELECT * FROM registrations WHERE id = ?", (person_id,)).fetchone()
    if not person:
        conn.close()
        flash('الشخص غير موجود.', 'danger')
        return redirect(url_for('index'))

    department = conn.execute("SELECT * FROM departments WHERE id = ?", (person['department_id'],)).fetchone()
    conn.close()
    return render_template('person_detail.html', person=person, department=department)

@app.route('/edit/<int:person_id>', methods=['GET', 'POST'])
@login_required
def edit_person(person_id):
    conn = database.get_db()
    person = conn.execute("SELECT * FROM registrations WHERE id = ?", (person_id,)).fetchone()
    if not person:
        conn.close()
        flash('الشخص غير موجود.', 'danger')
        return redirect(url_for('index'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        lname = request.form.get('lname', '').strip()
        dob = request.form.get('dob', '').strip()
        family = request.form.get('family', '')
        school = request.form.get('school', '').strip()
        home = request.form.get('home', '').strip()
        phone = request.form.get('phone', '').strip()
        natid = request.form.get('natid', '').strip()
        joined = request.form.get('joined', '').strip()
        program = request.form.get('program', '').strip()
        height = request.form.get('height', '')
        weight = request.form.get('weight', '')
        health = request.form.get('health', '').strip()
        skills = request.form.get('skills', '').strip()
        books = request.form.get('books', '')
        goal = request.form.get('goal', '').strip()
        barriers = request.form.get('barriers', '').strip()
        notes = request.form.get('notes', '').strip()
        manual_override = request.form.get('manual_override', '').strip()

        # Recalculate age and department automatically
        age = database.calculate_age(dob)
        dept_id = database.get_department_by_age(age, manual_override)

        # Uploads if changed
        photo_file = request.files.get('photo')
        id_card_file = request.files.get('id_card')
        ai_photo_path = request.form.get('ai_photo_path', '').strip()

        photo_path = person['photo_path']
        id_card_path = person['id_card_path']

        if ai_photo_path:
            photo_path = ai_photo_path
        else:
            new_photo = save_uploaded_file(photo_file, prefix="photo")
            if new_photo:
                photo_path = new_photo

        new_id_card = save_uploaded_file(id_card_file, prefix="idcard")
        if new_id_card:
            id_card_path = new_id_card

        conn.execute("""
        UPDATE registrations SET
            name = ?, lname = ?, dob = ?, age = ?, family = ?, school = ?,
            home = ?, phone = ?, natid = ?, joined = ?, program = ?,
            height = ?, weight = ?, health = ?, skills = ?, books = ?,
            goal = ?, barriers = ?, notes = ?, photo_path = ?, id_card_path = ?,
            department_id = ?, manual_override = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """, (
            name, lname, dob, age,
            int(family) if family else None,
            school, home, phone, natid, joined, program,
            float(height) if height else None,
            float(weight) if weight else None,
            health, skills,
            int(books) if books else None,
            goal, barriers, notes, photo_path, id_card_path,
            dept_id, manual_override, person_id
        ))
        conn.commit()
        conn.close()

        database.log_activity(
            session.get('username'),
            "تعديل بيانات",
            f"تم تعديل بيانات {name} {lname} (القسم: {dept_id})"
        )
        flash('تم حفظ التعديلات وتحديث القسم تلقائياً بنجاح.', 'success')
        return redirect(url_for('person_detail', person_id=person_id))

    conn.close()
    return render_template('edit.html', person=person)

@app.route('/delete/<int:person_id>', methods=['POST'])
@login_required
def delete_person(person_id):
    conn = database.get_db()
    person = conn.execute("SELECT * FROM registrations WHERE id = ?", (person_id,)).fetchone()
    if person:
        name = person['name']
        conn.execute("DELETE FROM registrations WHERE id = ?", (person_id,))
        conn.commit()
        database.log_activity(
            session.get('username'),
            "حذف مسجل",
            f"تم حذف تسجيل {name} (المعرف: {person_id})"
        )
        flash(f'تم حذف بيانات {name} بنجاح.', 'success')
    conn.close()
    return redirect(request.referrer or url_for('index'))

@app.route('/toggle-favorite/<int:person_id>', methods=['POST'])
@login_required
def toggle_favorite(person_id):
    conn = database.get_db()
    person = conn.execute("SELECT is_favorite, name FROM registrations WHERE id = ?", (person_id,)).fetchone()
    if not person:
        conn.close()
        return jsonify({'success': False, 'message': 'الشخص غير موجود'}), 404

    new_fav = 0 if person['is_favorite'] == 1 else 1
    conn.execute("UPDATE registrations SET is_favorite = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                 (new_fav, person_id))
    conn.commit()
    conn.close()

    if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'success': True,
            'is_favorite': new_fav,
            'message': 'تمت الإضافة إلى المفضلة' if new_fav == 1 else 'تمت الإزالة من المفضلة'
        })

    flash('تمت الإضافة للمفضلة' if new_fav == 1 else 'تمت الإزالة من المفضلة', 'info')
    return redirect(request.referrer or url_for('index'))

# ----------------- AI Photo Processing Routes (Gemini API) -----------------

@app.route('/api/ai/process-photo', methods=['POST'])
@login_required
def api_ai_process_photo():
    """
    Backend route for AI photo enhancement with Gemini.
    Protected: Only platform owner (Markan / superadmin) has access during maintenance.
    """
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    mode = request.form.get('mode', 'ai')  # 'manual_only' or 'ai'

    if mode == 'ai' and not is_owner:
        return jsonify({
            'success': False,
            'error': 'ميزة تحسين الذكاء الاصطناعي قيد الصيانة ومتاحة حالياً لمالك المنصة فقط.'
        }), 403
    image_bytes = None

    # Check multipart file
    if 'image' in request.files:
        file = request.files['image']
        if file and file.filename != '':
            if not allowed_file(file.filename):
                return jsonify({
                    'success': False,
                    'error': 'صيغة الملف غير مدعومة. الصيغ المسموح بها: JPG, PNG, WEBP.'
                }), 400
            image_bytes = file.read()

    # Check base64 string
    if not image_bytes:
        b64_data = request.form.get('image_base64') or (request.json.get('image_base64') if request.is_json else None)
        if b64_data:
            try:
                if ',' in b64_data:
                    b64_data = b64_data.split(',', 1)[1]
                image_bytes = io.BytesIO(base64.b64decode(b64_data)).getvalue()
            except Exception:
                return jsonify({'success': False, 'error': 'فشل قراءة بيانات الصورة بصيغة Base64.'}), 400

    if not image_bytes:
        return jsonify({'success': False, 'error': 'يرجى اختيار أو رفع صورة أولاً.'}), 400

    # Max size check (16MB)
    if len(image_bytes) > config.MAX_CONTENT_LENGTH:
        return jsonify({'success': False, 'error': 'حجم الصورة كبير جداً. الحد الأقصى 16 ميغابايت.'}), 400

    # Get adjustments
    import json
    crop_data = None
    crop_raw = request.form.get('crop') or (request.json.get('crop') if request.is_json else None)
    if crop_raw:
        try:
            crop_data = json.loads(crop_raw) if isinstance(crop_raw, str) else crop_raw
        except Exception:
            crop_data = None

    try:
        brightness = float(request.form.get('brightness') or (request.json.get('brightness') if request.is_json else 1.0))
    except (ValueError, TypeError):
        brightness = 1.0

    try:
        contrast = float(request.form.get('contrast') or (request.json.get('contrast') if request.is_json else 1.0))
    except (ValueError, TypeError):
        contrast = 1.0

    # Step 1: Pre-process with PIL (crop, brightness, contrast, 3.5x4.5 standard proportions)
    try:
        adjusted_bytes = gemini_service.apply_image_adjustments(
            image_bytes,
            crop_data=crop_data,
            brightness=brightness,
            contrast=contrast
        )
    except Exception as e:
        return jsonify({'success': False, 'error': f'فشل تطبيق التعديلات المسبقة على الصورة: {str(e)}'}), 500

    # If manual only mode requested (Button "تطبيق")
    if mode == 'manual_only':
        unique_name = f"photo_manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.jpg"
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
        with open(save_path, 'wb') as f:
            f.write(adjusted_bytes)
        manual_url = f"/static/uploads/{unique_name}"
        database.log_activity(session.get('username', 'مشرف'), "تطبيق تعديل يدوي للصورة", "تم تطبيق وتثبيت التعديلات اليدوية بنجاح (3.5×4.5)")
        return jsonify({
            'success': True,
            'image_url': manual_url,
            'aspect_ratio': '3.5:4.5',
            'width': 700,
            'height': 900,
            'message': 'تم تطبيق وتثبيت التعديلات اليدوية بنجاح على الصورة (3.5 × 4.5 سم).'
        })

    # Step 2: Send to Gemini API (Only executed when "تحسين الذكاء الاصطناعي" is clicked)
    api_key = gemini_service.get_gemini_api_key()
    if not api_key:
        # Save adjusted image as high quality preview and notify user about key
        unique_name = f"photo_pre_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.jpg"
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
        with open(save_path, 'wb') as f:
            f.write(adjusted_bytes)
        relative_url = f"/static/uploads/{unique_name}"

        return jsonify({
            'success': False,
            'needs_key': True,
            'fallback_url': relative_url,
            'error': 'مفتاح GEMINI_API_KEY غير مضبوط حالياً. يمكنك إدخاله من صفحة الإعدادات أو كمتغير بيئة لتشغيل معالجة الذكاء الاصطناعي.'
        }), 400

    success, result_bytes_or_msg, mime = gemini_service.process_with_gemini(adjusted_bytes, api_key=api_key)

    if not success:
        # Provide fallback with pre-processed image
        unique_name = f"photo_pre_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.jpg"
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
        with open(save_path, 'wb') as f:
            f.write(adjusted_bytes)
        relative_url = f"/static/uploads/{unique_name}"

        return jsonify({
            'success': False,
            'error': result_bytes_or_msg,
            'fallback_url': relative_url
        }), 502

    # Save final AI-enhanced official photo
    unique_name = f"photo_ai_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.jpg"
    final_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
    with open(final_path, 'wb') as f:
        f.write(result_bytes_or_msg)

    final_url = f"/static/uploads/{unique_name}"

    database.log_activity(session.get('username', 'مشرف'), "معالجة صورة بالذكاء الاصطناعي", "تم توليد صورة رسمية بنجاح عبر Gemini API")

    return jsonify({
        'success': True,
        'image_url': final_url,
        'aspect_ratio': '3.5:4.5',
        'width': 700,
        'height': 900,
        'message': 'تمت معالجة وتوليد صورة المعاملات الرسمية بنجاح!'
    })

@app.route('/api/person/<int:person_id>/update-photo', methods=['POST'])
@login_required
def api_update_person_photo(person_id):
    """Update a person's photo directly from the detail page."""
    photo_url = request.form.get('photo_url') or (request.json.get('photo_url') if request.is_json else None)
    if not photo_url:
        return jsonify({'success': False, 'error': 'رابط الصورة مطلوب'}), 400

    conn = database.get_db()
    person = conn.execute("SELECT id, name FROM registrations WHERE id = ?", (person_id,)).fetchone()
    if not person:
        conn.close()
        return jsonify({'success': False, 'error': 'الشخص غير موجود'}), 404

    conn.execute("UPDATE registrations SET photo_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                 (photo_url, person_id))
    conn.commit()
    conn.close()

    database.log_activity(session.get('username'), "تحديث صورة شخصية", f"تم تحديث الصورة الرسمية لـ {person['name']}")
    return jsonify({'success': True, 'message': 'تم تحديث الصورة الشخصية في ملف الشخص واستمارته الرسمية بنجاح!'})

# ----------------- Settings & Supervisor Management -----------------

@app.route('/settings')
@login_required
def settings():
    conn = database.get_db()
    users = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    logs = conn.execute("SELECT * FROM activity_logs ORDER BY created_at DESC LIMIT 60").fetchall()
    conn.close()

    site_settings = database.get_all_settings()
    return render_template(
        'settings.html',
        users=users,
        logs=logs,
        site_settings=site_settings
    )

@app.route('/admins')
@login_required
def admins():
    return redirect(url_for('settings') + '#admins')

@app.route('/admins/add', methods=['POST'])
@login_required
def add_admin():
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    if not is_owner:
        flash('فقط مالك المنصة يمتلك صلاحية إنشاء حسابات مشرفين جديدة.', 'danger')
        return redirect(url_for('settings') + '#admins')

    username = request.form.get('username', '').strip()
    full_name = request.form.get('full_name', '').strip()
    password = request.form.get('password', '')
    role = request.form.get('role', 'admin')

    if not username or not full_name or not password:
        flash('جميع الحقول مطلوبة لإضافة مشرف جديد.', 'danger')
        return redirect(url_for('settings') + '#admins')

    conn = database.get_db()
    existing = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if existing:
        conn.close()
        flash('اسم المستخدم مسجل مسبقاً، اختر اسماً آخر.', 'danger')
        return redirect(url_for('settings') + '#admins')

    hashed = generate_password_hash(password)
    conn.execute(
        "INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
        (username, hashed, full_name, role)
    )
    conn.commit()
    conn.close()

    database.log_activity(session.get('username'), "إضافة مشرف", f"تم إنشاء حساب مشرف جديد: {username} ({full_name}) - الدور: {role}")
    flash(f'تم إضافة المشرف {full_name} بنجاح.', 'success')
    return redirect(url_for('settings') + '#admins')

@app.route('/settings/admin/edit/<int:user_id>', methods=['POST'])
@login_required
def edit_admin(user_id):
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    if not is_owner and user_id != session.get('user_id'):
        flash('ليس لديك صلاحية لتعديل حسابات المشرفين الآخرين.', 'danger')
        return redirect(url_for('settings') + '#admins')

    username = request.form.get('username', '').strip()
    full_name = request.form.get('full_name', '').strip()
    role = request.form.get('role', 'admin')

    if not username or not full_name:
        flash('اسم المستخدم والاسم الكامل مطلوبان.', 'danger')
        return redirect(url_for('settings') + '#admins')

    conn = database.get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        conn.close()
        flash('حساب المشرف غير موجود.', 'danger')
        return redirect(url_for('settings') + '#admins')

    # The owner Markan cannot be demoted or renamed to anything invalid
    if user['username'] == 'Markan':
        role = 'superadmin'
        username = 'Markan'

    # Check username uniqueness if modified
    if username != user['username']:
        dup = conn.execute("SELECT id FROM users WHERE username = ? AND id != ?", (username, user_id)).fetchone()
        if dup:
            conn.close()
            flash('اسم المستخدم مسجل مسبقاً لمشرف آخر.', 'danger')
            return redirect(url_for('settings') + '#admins')

    conn.execute("UPDATE users SET username = ?, full_name = ?, role = ? WHERE id = ?",
                 (username, full_name, role, user_id))
    conn.commit()
    conn.close()

    database.log_activity(session.get('username'), "تعديل مشرف", f"تم تعديل بيانات المشرف: {username} ({full_name})")
    flash(f'تم تعديل بيانات المشرف ({full_name}) بنجاح.', 'success')
    return redirect(url_for('settings') + '#admins')

@app.route('/admins/delete/<int:user_id>', methods=['POST'])
@login_required
def delete_admin(user_id):
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    if not is_owner:
        flash('فقط مالك المنصة يمتلك صلاحية حذف حسابات المشرفين.', 'danger')
        return redirect(url_for('settings') + '#admins')

    if user_id == session.get('user_id'):
        flash('لا يمكنك حذف حسابك الحالي أثناء تسجيل الدخول به!', 'danger')
        return redirect(url_for('settings') + '#admins')

    conn = database.get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user:
        if user['username'] == 'Markan':
            flash('لا يمكن حذف حساب المالك الأساسي (Markan).', 'danger')
            conn.close()
            return redirect(url_for('settings') + '#admins')

        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        database.log_activity(session.get('username'), "حذف مشرف", f"تم حذف حساب المشرف: {user['username']}")
        flash(f'تم حذف حساب المشرف {user["full_name"]} بنجاح.', 'success')

    conn.close()
    return redirect(url_for('settings') + '#admins')

@app.route('/admins/change-password/<int:user_id>', methods=['POST'])
@login_required
def change_password(user_id):
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    if not is_owner and user_id != session.get('user_id'):
        flash('ليس لديك صلاحية لتغيير كلمة مرور المشرفين الآخرين.', 'danger')
        return redirect(url_for('settings') + '#admins')

    new_password = request.form.get('new_password', '')
    if len(new_password) < 6:
        flash('كلمة المرور يجب أن لا تقل عن 6 أحرف.', 'danger')
        return redirect(url_for('settings') + '#admins')

    conn = database.get_db()
    hashed = generate_password_hash(new_password)
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hashed, user_id))
    conn.commit()
    conn.close()

    database.log_activity(session.get('username'), "تغيير كلمة المرور", f"تم تغيير كلمة مرور المستخدم معرّف #{user_id}")
    flash('تم تحديث كلمة المرور بنجاح.', 'success')
    return redirect(url_for('settings') + '#admins')

@app.route('/settings/profile', methods=['POST'])
@login_required
def update_profile():
    username = request.form.get('username', '').strip()
    full_name = request.form.get('full_name', '').strip()
    current_pass = request.form.get('current_password', '')
    new_pass = request.form.get('new_password', '')

    if not username or not full_name:
        flash('اسم المستخدم والاسم الكامل مطلوبان.', 'danger')
        return redirect(url_for('settings') + '#profile')

    conn = database.get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],)).fetchone()

    # If username changed, check uniqueness
    if username != user['username']:
        dup = conn.execute("SELECT id FROM users WHERE username = ? AND id != ?", (username, user['id'])).fetchone()
        if dup:
            conn.close()
            flash('اسم المستخدم مسجل مسبقاً لمشرف آخر.', 'danger')
            return redirect(url_for('settings') + '#profile')

    # If updating password
    if new_pass:
        if not current_pass or not check_password_hash(user['password_hash'], current_pass):
            conn.close()
            flash('كلمة المرور الحالية غير صحيحة.', 'danger')
            return redirect(url_for('settings') + '#profile')
        if len(new_pass) < 6:
            conn.close()
            flash('كلمة المرور الجديدة يجب ألا تقل عن 6 أحرف.', 'danger')
            return redirect(url_for('settings') + '#profile')

        hashed = generate_password_hash(new_pass)
        conn.execute("UPDATE users SET username = ?, full_name = ?, password_hash = ? WHERE id = ?",
                     (username, full_name, hashed, user['id']))
    else:
        conn.execute("UPDATE users SET username = ?, full_name = ? WHERE id = ?",
                     (username, full_name, user['id']))

    conn.commit()
    conn.close()

    session['username'] = username
    session['full_name'] = full_name
    database.log_activity(username, "تحديث الملف الشخصي", "تم تحديث بيانات الحساب الشخصي")
    flash('تم تحديث بيانات حسابك الشخصي بنجاح.', 'success')
    return redirect(url_for('settings') + '#profile')

@app.route('/settings/save-general', methods=['POST'])
@login_required
def save_general_settings():
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    if not is_owner:
        flash('فقط مالك المنصة يمتلك صلاحية تعديل الإعدادات العامة والأمان.', 'danger')
        return redirect(url_for('settings') + '#general')

    for key, val in request.form.items():
        database.set_setting(key, val.strip())

    database.log_activity(session.get('username'), "تحديث الإعدادات", "تم تحديث إعدادات المنصة العامة")
    flash('تم حفظ الإعدادات بنجاح.', 'success')
    return redirect(url_for('settings') + '#general')

@app.route('/backup/download')
@login_required
def download_db_backup():
    current_user_role = session.get('role', 'admin')
    is_owner = (current_user_role == 'superadmin' or session.get('username') == 'Markan')

    if not is_owner:
        flash('صلاحية تنزيل النسخة الاحتياطية مخصصة لمالك المنصة فقط.', 'danger')
        return redirect(url_for('settings') + '#backup')

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"ruya_database_backup_{timestamp}.db"
    database.log_activity(session.get('username'), "نسخ احتياطي", "تم تنزيل نسخة احتياطية من قاعدة البيانات")
    return send_file(config.DATABASE_PATH, as_attachment=True, download_name=filename)

# ----------------- Export Data -----------------

@app.route('/export/<dept_id>')
@login_required
def export_csv(dept_id):
    conn = database.get_db()
    if dept_id in ('scouts', 'friends'):
        rows = conn.execute("SELECT * FROM registrations WHERE department_id = ? ORDER BY name ASC", (dept_id,)).fetchall()
        dept_name = "كشافة الرحمة" if dept_id == 'scouts' else "رابطة الصديق المؤمن"
    else:
        rows = conn.execute("SELECT * FROM registrations ORDER BY name ASC").fetchall()
        dept_name = "جميع المسجلين"
    conn.close()

    output = io.StringIO()
    output.write('\ufeff')
    writer = csv.writer(output)

    writer.writerow([
        'رقم القيد', 'الاسم الكامل', 'اللقب', 'المواليد', 'العمر', 'القسم',
        'رقم الهاتف', 'المدرسة', 'السكن', 'تاريخ الانضمام', 'البرنامج',
        'الحالة الصحية', 'المهارات', 'عدد الكتب', 'الهدف', 'العوائق', 'تاريخ التسجيل'
    ])

    for r in rows:
        dept_ar = "كشافة الرحمة" if r['department_id'] == 'scouts' else "رابطة الصديق المؤمن"
        writer.writerow([
            r['reg_number'] or r['id'],
            r['name'],
            r['lname'] or '',
            r['dob'],
            r['age'],
            dept_ar,
            r['phone'],
            r['school'] or '',
            r['home'] or '',
            r['joined'] or '',
            r['program'] or '',
            r['health'] or '',
            r['skills'] or '',
            r['books'] or '',
            r['goal'] or '',
            r['barriers'] or '',
            r['created_at']
        ])

    filename = f"سجل_{dept_name}_{datetime.now().strftime('%Y%m%d')}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"}
    )

if __name__ == '__main__':
    print("==================================================")
    print(" منصة الرؤية للتسجيل (Al-Ru'ya Registration) ")
    print(" الحساب الإداري الافتراضي: Markan")
    print(" كلمة المرور: Markan@Ruya2026")
    print(" الرابط المحلي: http://127.0.0.1:5000")
    print("==================================================")
    app.run(host='0.0.0.0', port=5000, debug=True)
