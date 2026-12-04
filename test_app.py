import unittest
import database
import app as flask_app
import config
from werkzeug.security import check_password_hash

class TestRuyaRegistration(unittest.TestCase):
    def setUp(self):
        self.app = flask_app.app
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        database.init_db()

    def test_01_admin_user_seeded(self):
        conn = database.get_db()
        admin = conn.execute("SELECT * FROM users WHERE username = 'Markan'").fetchone()
        conn.close()
        self.assertIsNotNone(admin)
        self.assertTrue(check_password_hash(admin['password_hash'], config.DEFAULT_ADMIN_PASS))

    def test_02_age_calculation_and_department(self):
        today_year = 2026
        # Age under 15 -> scouts (كشافة الرحمة)
        dob_child = f"{today_year - 12}-05-10"
        age_child = database.calculate_age(dob_child)
        self.assertEqual(age_child, 12)
        dept_child = database.get_department_by_age(age_child)
        self.assertEqual(dept_child, 'scouts')

        # Age 15 or above -> friends (رابطة الصديق المؤمن)
        dob_teen = f"{today_year - 15}-01-01"
        age_teen = database.calculate_age(dob_teen)
        self.assertGreaterEqual(age_teen, 15)
        dept_teen = database.get_department_by_age(age_teen)
        self.assertEqual(dept_teen, 'friends')

        dob_adult = f"{today_year - 22}-01-01"
        age_adult = database.calculate_age(dob_adult)
        dept_adult = database.get_department_by_age(age_adult)
        self.assertEqual(dept_adult, 'friends')

    def test_03_login_protection_privacy(self):
        # Unauthenticated requests to private routes must redirect to /login
        for route in ['/', '/favorites', '/register', '/departments', '/settings']:
            res = self.client.get(route, follow_redirects=False)
            self.assertEqual(res.status_code, 302)
            self.assertTrue(res.headers['Location'].endswith('/login') or '/login' in res.headers['Location'])

    def test_04_successful_login_and_home_sections(self):
        res = self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn('الرؤية للتسجيل'.encode('utf-8'), res.data)
        # Verify both departments are present in the stats hero banner
        self.assertIn('كشافة الرحمة'.encode('utf-8'), res.data)
        self.assertIn('رابطة الصديق المؤمن'.encode('utf-8'), res.data)
        self.assertIn('themeToggleBtn'.encode('utf-8'), res.data)
        self.assertIn('settingsDropdownMenu'.encode('utf-8'), res.data)

    def test_05_register_auto_distribution_scouts_and_friends(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })

        # 1. Register child (< 15 years old) -> must be in 'scouts'
        phone_scout = '07701112233'
        conn = database.get_db()
        conn.execute("DELETE FROM registrations WHERE phone IN (?, ?)", (phone_scout, '07704445566'))
        conn.commit()
        conn.close()

        res1 = self.client.post('/register', data={
            'name': 'علي أحمد التميمي',
            'lname': 'التميمي',
            'dob': '2014-06-15',
            'phone': phone_scout,
            'school': 'ابتدائية الأمل',
            'home': 'بغداد - الكرخ',
        }, follow_redirects=True)
        self.assertEqual(res1.status_code, 200)

        conn = database.get_db()
        scout_person = conn.execute("SELECT * FROM registrations WHERE phone = ?", (phone_scout,)).fetchone()
        conn.close()
        self.assertIsNotNone(scout_person)
        self.assertLess(scout_person['age'], 15)
        self.assertEqual(scout_person['department_id'], 'scouts')

        # 2. Register youth (>= 15 years old) -> must be in 'friends'
        phone_friends = '07704445566'
        res2 = self.client.post('/register', data={
            'name': 'حسين صادق الموسوي',
            'lname': 'الموسوي',
            'dob': '2008-03-20',
            'phone': phone_friends,
            'school': 'جامعة بغداد',
            'home': 'بغداد - الرصافة',
        }, follow_redirects=True)
        self.assertEqual(res2.status_code, 200)

        conn = database.get_db()
        friends_person = conn.execute("SELECT * FROM registrations WHERE phone = ?", (phone_friends,)).fetchone()
        conn.close()
        self.assertIsNotNone(friends_person)
        self.assertGreaterEqual(friends_person['age'], 15)
        self.assertEqual(friends_person['department_id'], 'friends')

    def test_06_edit_person_and_department_recalculation(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })
        conn = database.get_db()
        person = conn.execute("SELECT * FROM registrations WHERE phone = '07701112233'").fetchone()
        conn.close()

        # Update DOB to turn them into >=15 years old -> department must change from scouts to friends
        res = self.client.post(f'/edit/{person["id"]}', data={
            'name': person['name'],
            'lname': person['lname'],
            'dob': '2006-01-01',  # 20 years old
            'phone': person['phone'],
            'school': 'كلية الهندسة',
            'home': person['home']
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)

        conn = database.get_db()
        updated = conn.execute("SELECT * FROM registrations WHERE id = ?", (person['id'],)).fetchone()
        conn.close()
        self.assertEqual(updated['age'], 20)
        self.assertEqual(updated['department_id'], 'friends')
        self.assertEqual(updated['school'], 'كلية الهندسة')

    def test_07_toggle_favorite(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })
        conn = database.get_db()
        person = conn.execute("SELECT id, is_favorite FROM registrations LIMIT 1").fetchone()
        conn.close()

        orig_fav = person['is_favorite']
        res = self.client.post(f'/toggle-favorite/{person["id"]}', headers={'X-Requested-With': 'XMLHttpRequest'})
        data = res.get_json()
        self.assertTrue(data['success'])
        self.assertNotEqual(data['is_favorite'], orig_fav)

    def test_08_departments_glass_cards_and_detail_views(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })

        # 1. Departments page (/departments) displays ONLY the 2 glassmorphism cards without person details
        res_depts = self.client.get('/departments')
        self.assertEqual(res_depts.status_code, 200)
        self.assertIn('glass-dept-scouts'.encode('utf-8'), res_depts.data)
        self.assertIn('glass-dept-friends'.encode('utf-8'), res_depts.data)
        self.assertIn('كشافة الرحمة'.encode('utf-8'), res_depts.data)
        self.assertIn('رابطة الصديق المؤمن'.encode('utf-8'), res_depts.data)
        # Person detail table must NOT be in the main departments overview
        self.assertNotIn('deptMembersTable'.encode('utf-8'), res_depts.data)

        # 2. Clicking a card opens dedicated department page (/department/scouts) with full member table
        res_scouts = self.client.get('/department/scouts')
        self.assertEqual(res_scouts.status_code, 200)
        self.assertIn('deptMembersTable'.encode('utf-8'), res_scouts.data)
        self.assertIn('dept-hero-scouts'.encode('utf-8'), res_scouts.data)

        # 3. Dedicated Friends department page (/department/friends)
        res_friends = self.client.get('/department/friends')
        self.assertEqual(res_friends.status_code, 200)
        self.assertIn('deptMembersTable'.encode('utf-8'), res_friends.data)
        self.assertIn('dept-hero-friends'.encode('utf-8'), res_friends.data)

    def test_09_settings_and_permissions(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })

        # Access settings page
        res = self.client.get('/settings')
        self.assertEqual(res.status_code, 200)
        self.assertIn('مركز إعدادات المنصة'.encode('utf-8'), res.data)
        self.assertIn('tab-admins'.encode('utf-8'), res.data)
        self.assertIn('tab-profile'.encode('utf-8'), res.data)
        self.assertIn('tab-appearance'.encode('utf-8'), res.data)
        self.assertIn('tab-backup'.encode('utf-8'), res.data)
        self.assertIn('/backup/download'.encode('utf-8'), res.data)

        # Download database backup
        res_backup = self.client.get('/backup/download')
        self.assertEqual(res_backup.status_code, 200)
        self.assertIn('attachment', res_backup.headers.get('Content-Disposition', ''))

    def test_10_optional_fields_and_override_and_themes(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })

        # Clean any test phones
        test_phones = ['07709998811', '07709998822', '07709998833']
        conn = database.get_db()
        conn.execute("DELETE FROM registrations WHERE phone IN (?, ?, ?)", tuple(test_phones))
        conn.commit()
        conn.close()

        # 1. Register with optional fields left empty: height, weight, barriers, natid, id_card empty
        # but with program and joined provided
        res1 = self.client.post('/register', data={
            'name': 'يوسف كمال الخفاجي',
            'lname': 'الخفاجي',
            'dob': '2016-01-10', # 10 years old -> scouts
            'phone': '07709998811',
            'school': 'مدرسة النور',
            'home': 'بغداد',
            'program': 'ملتقى الأشبال القرآني الأول',
            'joined': '2024-02-15',
            'height': '',
            'weight': '',
            'barriers': '',
            'natid': '',
            'manual_override': ''
        }, follow_redirects=True)
        self.assertEqual(res1.status_code, 200)

        conn = database.get_db()
        p1 = conn.execute("SELECT * FROM registrations WHERE phone = '07709998811'").fetchone()
        conn.close()
        self.assertIsNotNone(p1)
        self.assertEqual(p1['department_id'], 'scouts')
        self.assertEqual(p1['program'], 'ملتقى الأشبال القرآني الأول')
        self.assertEqual(p1['joined'], '2024-02-15')
        self.assertIsNone(p1['height'])
        self.assertIsNone(p1['weight'])

        # 2. Detail page for p1 (Scouts):
        res_detail1 = self.client.get(f'/person/{p1["id"]}')
        self.assertEqual(res_detail1.status_code, 200)
        content1 = res_detail1.data.decode('utf-8')
        # Check moved and renamed questions
        self.assertIn('اسم اول برنامج الذي شاركت به', content1)
        self.assertIn('ملتقى الأشبال القرآني الأول', content1)
        self.assertIn('تاريخ الانضمام للبرنامج الذي شاركت به', content1)
        self.assertIn('2024-02-15', content1)
        # Check dynamic theme class
        self.assertIn('theme-scouts-active', content1)
        self.assertIn('badge-scouts', content1)
        # Check that empty optional fields are NOT rendered in the A4 sheet
        self.assertNotIn('العوائق التي تمنع الاستمرار في البرامج', content1)
        self.assertNotIn('رقم الجنسية / الهوية الموحدة', content1)

        # 3. Test Manual Override: Age 10 (< 15) with override 'friends'
        res2 = self.client.post('/register', data={
            'name': 'مصطفى هيثم العبيدي',
            'dob': '2016-05-20', # 10 years old
            'phone': '07709998822',
            'manual_override': 'friends' # Forced exception
        }, follow_redirects=True)
        self.assertEqual(res2.status_code, 200)

        conn = database.get_db()
        p2 = conn.execute("SELECT * FROM registrations WHERE phone = '07709998822'").fetchone()
        conn.close()
        self.assertIsNotNone(p2)
        # Must be in 'friends' due to override, NOT 'scouts'
        self.assertEqual(p2['department_id'], 'friends')
        self.assertEqual(p2['manual_override'], 'friends')

        # Check detail page for p2 (Friends with override)
        res_detail2 = self.client.get(f'/person/{p2["id"]}')
        content2 = res_detail2.data.decode('utf-8')
        self.assertIn('theme-friends-active', content2)
        self.assertIn('badge-friends-brown', content2)
        self.assertIn('استثناء القسم', content2)

        # 4. Test Manual Override: Age 22 (>= 15) with override 'scouts'
        res3 = self.client.post('/register', data={
            'name': 'علي ناصر الدليمي',
            'dob': '2004-01-01', # 22 years old
            'phone': '07709998833',
            'manual_override': 'scouts' # Forced exception
        }, follow_redirects=True)
        self.assertEqual(res3.status_code, 200)

        conn = database.get_db()
        p3 = conn.execute("SELECT * FROM registrations WHERE phone = '07709998833'").fetchone()
        conn.close()
        self.assertIsNotNone(p3)
        # Must be in 'scouts' due to override, NOT 'friends'
        self.assertEqual(p3['department_id'], 'scouts')
        self.assertEqual(p3['manual_override'], 'scouts')

        # Check detail page for p3
        res_detail3 = self.client.get(f'/person/{p3["id"]}')
        content3 = res_detail3.data.decode('utf-8')
        self.assertIn('theme-scouts-active', content3)
        self.assertIn('استثناء القسم', content3)

    def test_11_ai_photo_api_and_pre_adjustments(self):
        self.client.post('/login', data={
            'username': 'Markan',
            'password': config.DEFAULT_ADMIN_PASS
        })

        import io
        import base64
        from PIL import Image

        # Create a sample small test image (100x120)
        img = Image.new('RGB', (100, 120), color=(100, 150, 200))
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        b64_str = base64.b64encode(buf.getvalue()).decode('utf-8')

        # Test pre-processing adjustments with mode='manual_only' (Button تطبيق)
        res_manual = self.client.post('/api/ai/process-photo', data={
            'image_base64': b64_str,
            'brightness': '1.2',
            'contrast': '1.1',
            'mode': 'manual_only'
        }, headers={'X-Requested-With': 'XMLHttpRequest'})

        self.assertEqual(res_manual.status_code, 200)
        data_manual = res_manual.get_json()
        self.assertTrue(data_manual['success'])
        self.assertTrue(data_manual['image_url'].startswith('/static/uploads/photo_manual_'))

        # Test pre-processing adjustments and API endpoint (AI mode: either 200 on success, or 502/400 with fallback_url)
        res = self.client.post('/api/ai/process-photo', data={
            'image_base64': b64_str,
            'brightness': '1.2',
            'contrast': '1.1',
            'mode': 'ai'
        }, headers={'X-Requested-With': 'XMLHttpRequest'})

        self.assertIn(res.status_code, [200, 400, 502])
        data = res.get_json()
        if not data.get('success'):
            self.assertIsNotNone(data.get('fallback_url'))
            self.assertTrue(data['fallback_url'].startswith('/static/uploads/photo_pre_'))
            photo_to_use = data['fallback_url']
        else:
            self.assertIsNotNone(data.get('image_url'))
            photo_to_use = data['image_url']

        # Test regular supervisor role cannot use AI mode (maintenance protection)
        conn = database.get_db()
        conn.execute("INSERT OR IGNORE INTO users (username, password_hash, full_name, role) VALUES ('regular_mod', 'hash', 'مشرف عادي', 'admin')")
        conn.commit()
        conn.close()

        with self.client.session_transaction() as sess:
            sess['username'] = 'regular_mod'
            sess['role'] = 'admin'

        res_forbidden = self.client.post('/api/ai/process-photo', data={
            'image_base64': b64_str,
            'mode': 'ai'
        })
        self.assertEqual(res_forbidden.status_code, 403)

        # But regular supervisor CAN use manual_only mode
        res_allowed_manual = self.client.post('/api/ai/process-photo', data={
            'image_base64': b64_str,
            'mode': 'manual_only'
        })
        self.assertEqual(res_allowed_manual.status_code, 200)

        # Restore admin
        self.client.post('/login', data={'username': 'Markan', 'password': config.DEFAULT_ADMIN_PASS})

        # Test direct update photo endpoint on a person
        conn = database.get_db()
        p = conn.execute("SELECT id FROM registrations LIMIT 1").fetchone()
        conn.close()

        res_update = self.client.post(f'/api/person/{p["id"]}/update-photo', json={
            'photo_url': data['fallback_url']
        })
        self.assertEqual(res_update.status_code, 200)
        self.assertTrue(res_update.get_json()['success'])

if __name__ == '__main__':
    unittest.main()
