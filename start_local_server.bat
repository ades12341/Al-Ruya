@echo off
chcp 65001 > nul
title منصة الرؤية - سيرفر التخزين المنعزل المحلي (Local Storage Backend)
color 0B

echo ======================================================================
echo           منصة الرؤية للتسجيل المركزي الخاص
echo       سيرفر التخزين المنعزل المحلي (Isolated Storage Server)
echo ======================================================================
echo.
echo مسار التخزين المنعزل: C:\Isolated_Registrations_Data\
echo المنفذ الافتراضي: 3000
echo كلمة المرور السرية للمزامنة: MK1_R5A*
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [خطأ]: لم يتم العثور على بايثون (Python) في هذا الجهاز!
    echo يرجى التأكد من تثبيت Python 3 وإضافته إلى مسارات النظام (PATH).
    pause
    exit /b 1
)

echo اختر وضع التشغيل المطلوب:
echo [1] تشغيل السيرفر المحلي فقط على http://localhost:3000
echo [2] تشغيل السيرفر المحلي + إنشاء نفق Cloudflare Tunnel مباشر
echo [3] فتح مجلد التخزين المنعزل C:\Isolated_Registrations_Data
echo.
set /p user_choice="أدخل رقم الخيار (1 أو 2 أو 3): "

if "%user_choice%"=="3" (
    explorer "C:\Isolated_Registrations_Data"
    exit /b 0
)

if "%user_choice%"=="2" (
    echo.
    echo جاري فحص أداة cloudflared...
    where cloudflared >nul 2>nul
    if %errorlevel% neq 0 (
        echo.
        echo [تنبيه]: أداة cloudflared غير مثبتة في مسار النظام العالمي.
        echo لتشغيل النفق، يمكنك تحميل ملف cloudflared.exe من رابط Cloudflare الرسمي
        echo أو تشغيل السيرفر أولاً ثم كتابة الأمر:
        echo cloudflared tunnel --url http://localhost:3000
        echo.
        pause
    ) else (
        echo تشغيل نفق Cloudflare في نافذة منفصلة...
        start "Cloudflare Tunnel - Ruya Platform" cmd /k "cloudflared tunnel --url http://localhost:3000"
    )
)

echo.
echo ======================================================================
echo تشغيل السيرفر المحلي الآن... اضغط Ctrl+C لإيقاف السيرفر بأي وقت
echo ======================================================================
echo.

python local_server.py
pause
