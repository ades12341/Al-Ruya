import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
DATABASE_PATH = os.path.join(BASE_DIR, 'database.db')
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max

# Gemini API Configuration
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '').strip()

# Initial Administrator Credentials
DEFAULT_ADMIN_USER = os.environ.get('DEFAULT_ADMIN_USER', 'Markan')
DEFAULT_ADMIN_PASS = os.environ.get('DEFAULT_ADMIN_PASS', 'Markan@Ruya2026')
DEFAULT_ADMIN_NAME = "المشرف العام (Markan)"
