from datetime import datetime, date
import database

def seed():
    database.init_db()
    conn = database.get_db()
    cursor = conn.cursor()

    # Check if registrations already exist
    count = cursor.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
    if count == 0:
        # Sample 1: Scouts of Mercy (Age: 12)
        cursor.execute("""
        INSERT INTO registrations (
            reg_number, name, lname, dob, age, family, school, home, phone,
            natid, joined, program, height, weight, health, skills, books,
            goal, barriers, notes, photo_path, id_card_path, department_id,
            manual_override, is_favorite, created_by
        ) VALUES (
            'RY-2026-0001', 'يوسف أحمد', 'الموسوي', '2014-06-15', 12, 5, 'مدرسة المتفوقين للبنين', 'الكاظمية - بغداد', '07712345678',
            '1998234812', '2026-01-10', 'برنامج الأشبال الكشفي - الدورة الأولى', 145, 38, 'سليم معافى، لا يعاني من أمراض مزمنة',
            'إتقان العقد الكشفية الأولية ومحبة القراءة', 12, 'أن يصبح قائداً كشفياً معتمداً ومتميزاً في دراسته',
            'لا توجد عوائق سوى فترة الامتحانات النهائية', 'طالب مجتهد وملتزم بالحضور', '', '', 'scouts',
            '', 1, 'Markan'
        )
        """)

        # Sample 2: Friends of the Believer (Age: 19)
        cursor.execute("""
        INSERT INTO registrations (
            reg_number, name, lname, dob, age, family, school, home, phone,
            natid, joined, program, height, weight, health, skills, books,
            goal, barriers, notes, photo_path, id_card_path, department_id,
            manual_override, is_favorite, created_by
        ) VALUES (
            'RY-2026-0002', 'حيدر علي', 'الشمري', '2007-03-22', 19, 6, 'كلية الهندسة - جامعة بغداد', 'الكرخ - المنصور', '07809876543',
            '2003881290', '2025-11-05', 'ملتقى الشباب الرسالي والريادة المجتمعية', 178, 72, 'سليم والحمد لله',
            'مهارات البرمجة، إدارة فرق العمل، الخطابة والإلقاء', 25, 'تأسيس مبادرات تطوعية تخدم الشباب والمجتمع وتطوير الذات إيمانياً وعلمياً',
            'تنظيم وقت الدراسة الجامعية مع البرامج الأسبوعية', 'شاب واعد ذو حس قيادي عالي', '', '', 'friends',
            '', 0, 'Markan'
        )
        """)
        conn.commit()
        print("Successfully seeded 2 sample registrations!")
    else:
        print(f"Database already has {count} registrations.")

    conn.close()

if __name__ == '__main__':
    seed()
