# -*- coding: utf-8 -*-
"""
سيرفر التخزين المنعزل المحلي - منصة الرؤية للتسجيل المركزي
Local Isolated Storage Backend
يعمل على المنفذ 3000 ويرتبط مع الواجهة الرسمية عبر نفق Cloudflare Tunnel أو محلياً.
يحفظ البيانات والصور والاستمارات الرسمية في مجلد منعزل C:\\Isolated_Registrations_Data
"""

import os
import sys
import json
import base64
import re
import subprocess
from datetime import datetime
from flask import Flask, request, jsonify, Response, render_template_string

app = Flask(__name__)

# إعداد المسارات التخزينية المنعزلة
BASE_ISOLATED_DIR = r"C:\Isolated_Registrations_Data"
if not os.path.exists(r"C:\ "):
    # Fallback if C: is somehow not the primary drive
    BASE_ISOLATED_DIR = os.path.join(os.path.expanduser("~"), "Isolated_Registrations_Data")

SCOUTS_DIR_NAME = "كشافة الرحمة"
FRIENDS_DIR_NAME = "رابطة الصديق المؤمن"

# كلمة المرور السرية المحددة للتحقق
SECRET_SYNC_KEY = "MK1_R5A*"

def sanitize_filename(name):
    """تنظيف اسم المجلد من الأحرف غير المسموحة في نظام ويندوز"""
    clean = re.sub(r'[\\/*?:"<>|]', '', str(name)).strip()
    return clean if clean else "مسجل"

def ensure_storage_structure():
    """التأكد من إنشاء المجلدات المنعزلة الرئيسية"""
    os.makedirs(BASE_ISOLATED_DIR, exist_ok=True)
    os.makedirs(os.path.join(BASE_ISOLATED_DIR, SCOUTS_DIR_NAME), exist_ok=True)
    os.makedirs(os.path.join(BASE_ISOLATED_DIR, FRIENDS_DIR_NAME), exist_ok=True)

ensure_storage_structure()

# ----------------- CORS Handling (Cross-Origin) -----------------
@app.after_request
def apply_cors_headers(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Sync-Key'
    return response

@app.before_request
def handle_preflight_options():
    if request.method == 'OPTIONS':
        res = Response()
        res.headers['Access-Control-Allow-Origin'] = '*'
        res.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        res.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Sync-Key'
        return res

def verify_authentication():
    """التحقق من كلمة المرور السرية في الهيدر أو البودي"""
    key_header = request.headers.get('X-Sync-Key', '').strip()
    if key_header == SECRET_SYNC_KEY:
        return True
    
    # Check JSON body if available
    if request.is_json:
        data = request.get_json(silent=True) or {}
        key_body = str(data.get('secret_key', '') or data.get('password', '')).strip()
        if key_body == SECRET_SYNC_KEY:
            return True
            
    return False

def save_base64_image(base64_str, target_path_without_ext):
    """استخراج الصورة من Base64 وحفظها بدقة عالية كملف مستقل"""
    if not base64_str or not isinstance(base64_str, str):
        return None
    
    if not (base64_str.startswith('data:image/') and ';base64,' in base64_str):
        return None

    try:
        header, encoded = base64_str.split(';base64,', 1)
        ext = 'jpg'
        if 'png' in header:
            ext = 'png'
        elif 'webp' in header:
            ext = 'webp'
            
        file_path = f"{target_path_without_ext}.{ext}"
        image_data = base64.b64decode(encoded)
        with open(file_path, 'wb') as img_file:
            img_file.write(image_data)
        return os.path.basename(file_path)
    except Exception as e:
        print(f"Error saving image: {e}")
        return None

def generate_individual_printable_html(p, person_dir, photo_rel, id_rel):
    """توليد ملف HTML رسمي جاهز للطباعة المباشرة لكل شخص"""
    is_scout = (p.get('department_id') == 'scouts')
    dept_title = "جمعية كشافة الرحمة" if is_scout else "رابطة الصديق المؤمن"
    dept_sub = "الفئة: كشافة الرحمة (< 15 سنة)" if is_scout else "الفئة: رابطة الصديق المؤمن (≥ 15 سنة)"
    
    photo_html = f'<img src="{photo_rel}" style="width: 100%; height: 100%; object-fit: cover;">' if photo_rel else '<div style="font-size:11px; color:#888; text-align:center;">الصورة الشخصية<br>(3.5 × 4.5 سم)</div>'
    
    id_html = f'<div style="width: 125px; height: 80px; border: 1.5px solid #94a3b8; display:flex; align-items:center; justify-content:center; border-radius:4px; overflow:hidden;"><img src="{id_rel}" style="width:100%; height:100%; object-fit:contain;"></div>' if id_rel else ''

    html_content = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
    <meta charset="UTF-8">
    <title>استمارة قيد: {p.get('name', '')} #{p.get('id', '')}</title>
    <style>
        @page {{ size: A4; margin: 10mm; }}
        * {{ box-sizing: border-box; font-family: 'Segoe UI', Tahoma, Arial, sans-serif; }}
        body {{ background: #f1f5f9; padding: 20px; margin: 0; color: #0f172a; direction: rtl; }}
        .paper {{ background: #fff; max-width: 210mm; margin: 0 auto; padding: 18mm; border: 2px solid #0b4f6c; border-radius: 8px; box-shadow: 0 4px 15px rgba(0,0,0,0.1); }}
        .header {{ display: flex; align-items: center; justify-content: space-between; border-bottom: 2px double #0b4f6c; padding-bottom: 12px; margin-bottom: 16px; gap: 12px; }}
        .title-center {{ text-align: center; flex: 1; }}
        .title-center h1 {{ font-size: 20px; margin: 4px 0; color: #0b4f6c; }}
        .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; font-size: 13px; }}
        .cell {{ border: 1px solid #cbd5e1; padding: 8px 10px; border-radius: 6px; background: #ffffff; }}
        .cell b {{ color: #0b4f6c; margin-left: 6px; }}
        .col-2 {{ grid-column: span 2; }}
        .col-3 {{ grid-column: span 3; }}
        .highlight {{ background: #f8fafc; border-color: #94a3b8; font-weight: bold; }}
        .footer {{ margin-top: 18px; padding-top: 10px; border-top: 1px dashed #94a3b8; display: flex; justify-content: space-between; font-size: 11px; color: #64748b; }}
        .btn-print {{ background: #0b4f6c; color: #fff; padding: 10px 20px; border: none; border-radius: 6px; font-size: 14px; font-weight: bold; cursor: pointer; margin-bottom: 15px; }}
        @media print {{
            body {{ background: none; padding: 0; }}
            .paper {{ border: none; box-shadow: none; padding: 0; }}
            .no-print {{ display: none !important; }}
        }}
    </style>
</head>
<body>
    <div style="text-align: center;" class="no-print">
        <button class="btn-print" onclick="window.print()">🖨️ طباعة الاستمارة الرسمية الفردية (A4)</button>
    </div>

    <div class="paper">
        <div class="header">
            <div style="display:flex; align-items:center; gap:8px;">
                <div style="width:55px; height:55px; border-radius:50%; border:2px solid #0b4f6c; display:flex; align-items:center; justify-content:center; font-weight:bold; color:#0b4f6c; font-size:12px; text-align:center; background:#e0f2fe;">
                    {dept_title[:10]}
                </div>
                <div>
                    <strong style="color:#0b4f6c; font-size:14px;">{dept_title}</strong><br>
                    <span style="font-size:11px; color:#64748b;">وثيقة قيد رسمية محفوظة</span>
                </div>
            </div>

            <div class="title-center">
                <div style="font-size: 11px; color: #0b4f6c; font-weight: bold;">نموذج رسمي معتمد</div>
                <h1>استمارة البيانات الشخصية العامة</h1>
                <div style="font-size: 12px; color: #b45309; font-weight: bold;">رقم القيد: #{p.get('id', '')}</div>
            </div>

            <div style="display:flex; align-items:center; gap:10px;">
                {id_html}
                <div style="width: 3.5cm; height: 4.5cm; border: 1.5px solid #0b4f6c; display:flex; align-items:center; justify-content:center; border-radius:4px; overflow:hidden; background:#fafafa;">
                    {photo_html}
                </div>
            </div>
        </div>

        <div class="grid">
            <div class="cell"><b>الاسم الكامل:</b> <span>{p.get('name', '—')}</span></div>
            <div class="cell"><b>اللقب / العشيرة:</b> <span>{p.get('lname', '—')}</span></div>
            <div class="cell"><b>المواليد والعمر:</b> <span>{p.get('dob', '—')} ({p.get('age', 0)} سنة)</span></div>
            <div class="cell"><b>رقم الهاتف:</b> <span dir="ltr">{p.get('phone', '—')}</span></div>
            <div class="cell"><b>المدرسة / الكلية:</b> <span>{p.get('school', '—')}</span></div>
            <div class="cell"><b>السكن / العنوان:</b> <span>{p.get('home', '—')}</span></div>
            <div class="cell"><b>رقم الهوية:</b> <span>{p.get('natid', '—')}</span></div>
            <div class="cell"><b>أفراد العائلة:</b> <span>{p.get('family', '—')}</span></div>
            <div class="cell"><b>القسم المعتمد:</b> <span style="font-weight:bold; color:{'#0284c7' if is_scout else '#d97706'};">{dept_title} {'(استثناء)' if p.get('manual_override') else ''}</span></div>

            {f'<div class="cell"><b>الطول / الوزن:</b> <span>{p.get("height", "")} سم / {p.get("weight", "")} كغم</span></div>' if p.get('height') or p.get('weight') else ''}
            {f'<div class="cell"><b>الكتب المقروءة:</b> <span>{p.get("books", "")} كتاب</span></div>' if p.get('books') else ''}

            <div class="cell col-3"><b>الحالة الصحية:</b> <span>{p.get('health', 'سليم تماماً')}</span></div>
            <div class="cell col-3"><b>الهدف والطموح:</b> <span>{p.get('goal', '—')}</span></div>

            {f'<div class="cell col-3"><b>المهارات والخبرات:</b> <span>{p.get("skills")}</span></div>' if p.get('skills') else ''}
            {f'<div class="cell col-3"><b>العوائق التي تمنعه:</b> <span>{p.get("barriers")}</span></div>' if p.get('barriers') else ''}
            {f'<div class="cell col-3"><b>ملاحظات المشرف:</b> <span>{p.get("notes")}</span></div>' if p.get('notes') else ''}

            <!-- Last Two Questions -->
            <div class="cell col-2 highlight">
                <b>اسم اول برنامج الذي شاركت به:</b>
                <span style="color:#0284c7;">{p.get('program', '—')}</span>
            </div>
            <div class="cell highlight">
                <b>تاريخ الانضمام للبرنامج:</b>
                <span style="color:#16a34a;">{p.get('joined', '—')}</span>
            </div>
        </div>

        <div class="footer">
            <span>تاريخ الإصدار / التسجيل: {p.get('created_at', datetime.now().strftime('%Y-%m-%d'))}</span>
            <span>الموقع التخزيني المنعزل: {os.path.basename(person_dir)}</span>
            <span>منصة الرؤية للتسجيل المركزي الخاص — وثيقة محفوظة محلياً</span>
        </div>
    </div>
</body>
</html>
"""
    form_file_path = os.path.join(person_dir, "form_printable.html")
    with open(form_file_path, "w", encoding="utf-8") as f:
        f.write(html_content)

def process_person_record(p):
    """معالجة شخص وحفظ ملفاته وصوره واستمارته في المجلد المنعزل المناسب"""
    ensure_storage_structure()
    
    is_scout = (p.get('department_id') == 'scouts')
    dept_folder = SCOUTS_DIR_NAME if is_scout else FRIENDS_DIR_NAME
    
    person_id = str(p.get('id', '0'))
    person_name = sanitize_filename(p.get('name', 'شخص_بدون_اسم'))
    folder_name = f"[{person_id}] {person_name}"
    
    person_dir = os.path.join(BASE_ISOLATED_DIR, dept_folder, folder_name)
    os.makedirs(person_dir, exist_ok=True)
    
    # 1. Save Photos from base64 if available
    photo_rel = None
    id_rel = None
    
    photo_val = p.get('photo_path', '')
    if photo_val and photo_val.startswith('data:image'):
        photo_rel = save_base64_image(photo_val, os.path.join(person_dir, "personal_photo"))
    elif photo_val and os.path.exists(photo_val):
        # Already a local file
        photo_rel = os.path.basename(photo_val)

    id_val = p.get('id_card_path', '')
    if id_val and id_val.startswith('data:image'):
        id_rel = save_base64_image(id_val, os.path.join(person_dir, "national_id"))
    elif id_val and os.path.exists(id_val):
        id_rel = os.path.basename(id_val)

    # 2. Save full data JSON
    data_to_save = dict(p)
    # If base64 was saved to disk, reference the filename in JSON
    if photo_rel:
        data_to_save['local_photo_filename'] = photo_rel
    if id_rel:
        data_to_save['local_id_card_filename'] = id_rel
        
    json_path = os.path.join(person_dir, "data.json")
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(data_to_save, jf, ensure_ascii=False, indent=2)

    # 3. Save readable profile.txt
    txt_path = os.path.join(person_dir, "profile.txt")
    with open(txt_path, "w", encoding="utf-8") as tf:
        tf.write("====================================================\n")
        tf.write(f"ملف المسجل: {p.get('name')} (رقم القيد: #{person_id})\n")
        tf.write(f"القسم: {dept_folder} {'(استثناء يدوي)' if p.get('manual_override') else ''}\n")
        tf.write(f"تاريخ التخزين المنعزل: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        tf.write("====================================================\n\n")
        for k, v in p.items():
            if k not in ('photo_path', 'id_card_path'):
                tf.write(f"• {k}: {v}\n")

    # 4. Generate individual printable HTML A4 form
    generate_individual_printable_html(p, person_dir, photo_rel, id_rel)
    
    return {
        "person_id": person_id,
        "name": person_name,
        "department": dept_folder,
        "dir": person_dir,
        "photo_saved": bool(photo_rel),
        "id_card_saved": bool(id_rel)
    }

# ----------------- API Endpoints -----------------

@app.route('/api/status', methods=['GET'])
def get_status():
    """فحص حالة السيرفر وإحصائيات المجلد المنعزل"""
    ensure_storage_structure()
    
    scouts_path = os.path.join(BASE_ISOLATED_DIR, SCOUTS_DIR_NAME)
    friends_path = os.path.join(BASE_ISOLATED_DIR, FRIENDS_DIR_NAME)
    
    scouts_count = len([d for d in os.listdir(scouts_path) if os.path.isdir(os.path.join(scouts_path, d))])
    friends_count = len([d for d in os.listdir(friends_path) if os.path.isdir(os.path.join(friends_path, d))])
    
    return jsonify({
        "status": "online",
        "service": "الرؤية للتسجيل المركزي - السيرفر المحلي المنعزل",
        "isolated_storage_path": BASE_ISOLATED_DIR,
        "departments": {
            "scouts": {
                "name": SCOUTS_DIR_NAME,
                "folder_path": scouts_path,
                "count": scouts_count
            },
            "friends": {
                "name": FRIENDS_DIR_NAME,
                "folder_path": friends_path,
                "count": friends_count
            }
        },
        "total_registrations_saved": scouts_count + friends_count,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })

@app.route('/api/sync', methods=['POST'])
def sync_registrations():
    """استقبال ومزامنة كافة المسجلين من الموقع إلى المجلد المنعزل على اللابتوب"""
    if not verify_authentication():
        return jsonify({
            "status": "error",
            "message": "غير مصرح بالدخول: كلمة المرور السرية غير صحيحة"
        }), 401

    payload = request.get_json(silent=True) or {}
    registrations = payload.get('registrations', [])
    
    if not isinstance(registrations, list) or len(registrations) == 0:
        return jsonify({
            "status": "error",
            "message": "لا توجد سجلات للمزامنة في الطلب المرسل"
        }), 400

    processed_results = []
    photos_count = 0
    scouts_added = 0
    friends_added = 0

    for p in registrations:
        try:
            res = process_person_record(p)
            processed_results.append(res)
            if res.get('photo_saved'): photos_count += 1
            if res.get('id_card_saved'): photos_count += 1
            if res.get('department') == SCOUTS_DIR_NAME:
                scouts_added += 1
            else:
                friends_added += 1
        except Exception as e:
            print(f"Error processing record {p.get('id')}: {e}")

    # تحديث ملف قاعدة البيانات الشاملة all_registrations.json
    all_db_file = os.path.join(BASE_ISOLATED_DIR, "all_registrations.json")
    try:
        # Strip large base64 strings from summary JSON to keep it compact and clean
        summary_records = []
        for p in registrations:
            item = dict(p)
            if 'photo_path' in item and str(item['photo_path']).startswith('data:'):
                item['photo_path'] = 'saved_to_disk'
            if 'id_card_path' in item and str(item['id_card_path']).startswith('data:'):
                item['id_card_path'] = 'saved_to_disk'
            summary_records.append(item)
            
        with open(all_db_file, "w", encoding="utf-8") as f:
            json.dump({
                "last_sync": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "total_records": len(summary_records),
                "scouts_count": scouts_added,
                "friends_count": friends_added,
                "records": summary_records
            }, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving all_registrations.json: {e}")

    return jsonify({
        "status": "success",
        "message": f"تمت المزامنة بنجاح وحفظ {len(processed_results)} مسجل في المجلد المنعزل على اللابتوب!",
        "synced_count": len(processed_results),
        "scouts_count": scouts_added,
        "friends_count": friends_added,
        "photos_saved": photos_count,
        "forms_generated": len(processed_results),
        "storage_path": BASE_ISOLATED_DIR,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })

@app.route('/api/open-folder', methods=['GET'])
def open_isolated_folder():
    """فتح المجلد المنعزل في مستكشف ملفات ويندوز (Windows Explorer)"""
    ensure_storage_structure()
    try:
        if sys.platform == 'win32':
            os.startfile(BASE_ISOLATED_DIR)
            return jsonify({"status": "success", "message": f"تم فتح المجلد: {BASE_ISOLATED_DIR}"})
        else:
            return jsonify({"status": "error", "message": "غير متاح إلا على نظام ويندوز"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/', methods=['GET'])
def home():
    """لوحة تحكم السيرفر المحلي المنعزل"""
    ensure_storage_structure()
    scouts_path = os.path.join(BASE_ISOLATED_DIR, SCOUTS_DIR_NAME)
    friends_path = os.path.join(BASE_ISOLATED_DIR, FRIENDS_DIR_NAME)
    scouts_count = len([d for d in os.listdir(scouts_path) if os.path.isdir(os.path.join(scouts_path, d))])
    friends_count = len([d for d in os.listdir(friends_path) if os.path.isdir(os.path.join(friends_path, d))])

    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
    <meta charset="UTF-8">
    <title>سيرفر التخزين المنعزل المحلي - منصة الرؤية</title>
    <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@600;700;800;900&display=swap" rel="stylesheet">
    <style>
        body {{
            font-family: 'Cairo', Tahoma, sans-serif;
            background: #0b1120;
            color: #f8fafc;
            margin: 0;
            padding: 30px 15px;
            direction: rtl;
        }}
        .container {{
            max-width: 850px;
            margin: 0 auto;
            background: rgba(30, 41, 59, 0.7);
            border: 1px solid rgba(56, 189, 248, 0.3);
            border-radius: 20px;
            padding: 2.2rem;
            box-shadow: 0 20px 50px rgba(0,0,0,0.5);
            backdrop-filter: blur(16px);
        }}
        h1 {{ color: #38bdf8; margin-top: 0; font-size: 1.6rem; }}
        .badge-live {{
            background: #10b981;
            color: #fff;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 0.8rem;
            font-weight: 800;
        }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 1rem;
            margin: 1.5rem 0;
        }}
        .stat-card {{
            background: rgba(15, 23, 42, 0.8);
            border: 1px solid rgba(255,255,255,0.1);
            border-radius: 14px;
            padding: 1.2rem;
            text-align: center;
        }}
        .stat-num {{ font-size: 2rem; font-weight: 900; color: #f59e0b; margin: 4px 0; }}
        .stat-label {{ font-size: 0.85rem; color: #94a3b8; }}
        .btn {{
            background: linear-gradient(135deg, #0284c7, #2563eb);
            color: #fff;
            border: none;
            padding: 10px 22px;
            border-radius: 10px;
            font-size: 0.95rem;
            font-weight: 700;
            cursor: pointer;
            text-decoration: none;
            display: inline-block;
            transition: all 0.2s ease;
        }}
        .btn:hover {{ transform: scale(1.04); }}
        .path-box {{
            background: #0f172a;
            border: 1px dashed #38bdf8;
            padding: 12px 16px;
            border-radius: 10px;
            font-family: Consolas, monospace;
            color: #38bdf8;
            direction: ltr;
            text-align: left;
            margin: 1rem 0;
        }}
        .guide-box {{
            background: rgba(56, 189, 248, 0.08);
            border: 1px solid rgba(56, 189, 248, 0.2);
            border-radius: 12px;
            padding: 1.2rem;
            margin-top: 1.5rem;
            font-size: 0.9rem;
            line-height: 1.7;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
            <h1>🛡️ سيرفر التخزين المنعزل المحلي (Local Backend)</h1>
            <span class="badge-live">● متصل وجاهز للاستقبال</span>
        </div>
        <p style="color:#94a3b8; font-size:0.92rem;">
            هذا السيرفر يعمل على جهازك (Windows) ويقوم باستقبال وحفظ الاستمارات والصور وتوليد نماذج الطباعة بشكل منعزل تماماً خارج مجلد المشروع.
        </p>

        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-num">{scouts_count}</div>
                <div class="stat-label">مسجل كشافة الرحمة</div>
            </div>
            <div class="stat-card">
                <div class="stat-num">{friends_count}</div>
                <div class="stat-label">مسجل رابطة الصديق المؤمن</div>
            </div>
            <div class="stat-card">
                <div class="stat-num">{scouts_count + friends_count}</div>
                <div class="stat-label">إجمالي السجلات المنعزلة</div>
            </div>
        </div>

        <div>
            <strong>مسار التخزين المنعزل على جهازك:</strong>
            <div class="path-box">{BASE_ISOLATED_DIR}</div>
            <button class="btn" onclick="fetch('/api/open-folder').then(r=>r.json()).then(d=>alert(d.message))">
                📁 فتح المجلد المنعزل على ويندوز
            </button>
        </div>

        <div class="guide-box">
            <strong style="color:#38bdf8; font-size:1rem;">🚀 ربط السيرفر مع موقعك عبر Cloudflare Tunnel:</strong><br>
            لتوصيل هذا السيرفر المحلي مع موقعك المرفوع على Netlify / GitHub، شغّل الأمر التالي في موجه الأوامر (CMD):
            <div class="path-box">cloudflared tunnel --url http://localhost:3000</div>
            ثم انسخ الرابط المولد (مثال: <code>https://xxxx.trycloudflare.com</code>) وأدخله في خانة المزامنة داخل لوحة تحكم موقعك مع كلمة المرور السرية <code>MK1_R5A*</code>.
        </div>
    </div>
</body>
</html>"""
    return render_template_string(html)

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 3000))
    print(f"=======================================================")
    print(f"🛡️ سيرفر التخزين المنعزل المحلي يعمل الآن على المنفذ {port}")
    print(f"📁 مسار التخزين المنعزل: {BASE_ISOLATED_DIR}")
    print(f"🔑 كلمة المرور السرية للمزامنة: {SECRET_SYNC_KEY}")
    print(f"🌐 الرابط المحلي: http://localhost:{port}")
    print(f"=======================================================")
    app.run(host='0.0.0.0', port=port, debug=False)
