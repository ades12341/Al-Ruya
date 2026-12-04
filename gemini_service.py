import os
import io
import base64
import requests
from PIL import Image, ImageEnhance
import config
import database

def get_gemini_api_key():
    """Retrieve Gemini API Key from environment or database settings."""
    env_key = os.environ.get('GEMINI_API_KEY', '').strip()
    if env_key:
        return env_key
    # Check database site_settings
    db_key = database.get_setting('gemini_api_key', '').strip()
    if db_key:
        return db_key
    return getattr(config, 'GEMINI_API_KEY', '').strip()

OFFICIAL_PROMPT = (
    "اجعلها صورة معاملات رسمية اتبع هذه التعليمات. "
    "اجعلني ارتدي الدشداشه الكويتيه ، لاتغير ملامحي او الحواجب او لحيتي اذا كانت لدي  . "
    "ابق الملامح جميعها نفس ما هي ومن دون توضيح قوي "
    "الخلفيه يجب ان تكون بيضاء اوذات لون فاتح وموحد وخاليه من اي ظلال او انماط "
    "الإضاءة يجب ان تكون جيده وموحده على الوجه بدون ظلال قويه او وهج "
    "والتعبير: العينان واجعل قياسها 3.5 × 4.5 سم"
)

def apply_image_adjustments(image_bytes, crop_data=None, brightness=1.0, contrast=1.0):
    """
    Applies pre-processing adjustments:
    - Crop / Aspect ratio (e.g. 3.5x4.5 standard passport size)
    - Brightness adjustment
    - Contrast adjustment
    Returns pre-processed image bytes (JPEG format).
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode in ('RGBA', 'LA', 'P'):
        # Convert to RGB with pure white background
        background = Image.new('RGB', img.size, (255, 255, 255))
        if img.mode == 'P':
            img = img.convert('RGBA')
        background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
        img = background
    elif img.mode != 'RGB':
        img = img.convert('RGB')

    # Apply Crop if provided {x, y, width, height} as absolute or percentage
    if crop_data and isinstance(crop_data, dict):
        orig_w, orig_h = img.size
        try:
            x = float(crop_data.get('x', 0))
            y = float(crop_data.get('y', 0))
            w = float(crop_data.get('width', orig_w))
            h = float(crop_data.get('height', orig_h))

            # If normalized coordinates (0 to 1)
            if 0 < w <= 1.0 and 0 < h <= 1.0:
                x = x * orig_w
                y = y * orig_h
                w = w * orig_w
                h = h * orig_h

            x1 = max(0, min(x, orig_w - 1))
            y1 = max(0, min(y, orig_h - 1))
            x2 = max(x1 + 10, min(x + w, orig_w))
            y2 = max(y1 + 10, min(y + h, orig_h))

            img = img.crop((int(x1), int(y1), int(x2), int(y2)))
        except Exception:
            pass

    # Apply Brightness
    try:
        b_val = float(brightness)
        if b_val != 1.0 and 0.2 <= b_val <= 3.0:
            enhancer = ImageEnhance.Brightness(img)
            img = enhancer.enhance(b_val)
    except Exception:
        pass

    # Apply Contrast
    try:
        c_val = float(contrast)
        if c_val != 1.0 and 0.2 <= c_val <= 3.0:
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(c_val)
    except Exception:
        pass

    # Ensure Passport 3.5 x 4.5 standard proportions (ratio: 7:9, e.g. 700x900 or 525x675)
    target_width = 700
    target_height = 900
    img = img.resize((target_width, target_height), Image.Resampling.LANCZOS)

    out_io = io.BytesIO()
    img.save(out_io, format='JPEG', quality=95)
    return out_io.getvalue()

def process_with_gemini(image_bytes, api_key=None, custom_prompt=None):
    """
    Sends the pre-adjusted image to Gemini API with the exact required prompt.
    Returns (success: bool, result_bytes or error_message: str, mime_type: str)
    """
    key = api_key or get_gemini_api_key()
    if not key:
        return False, "لم يتم العثور على مفتاح GEMINI_API_KEY. يرجى ضبطه في إعدادات المنصة أو كمتغير بيئة.", None

    prompt = custom_prompt or OFFICIAL_PROMPT
    b64_image = base64.b64encode(image_bytes).decode('utf-8')

    # Models supporting image input and generation/multimodal output
    # Primary: gemini-2.5-flash with image output capability or imagen-3.0
    # Let's try gemini-2.5-flash / gemini-2.0-flash / imagen
    models_to_try = [
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-1.5-flash"
    ]

    last_error = ""

    # Call Gemini REST generateContent
    for model_name in models_to_try:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": "image/jpeg",
                                "data": b64_image
                            }
                        }
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.4
            }
        }

        try:
            resp = requests.post(endpoint, json=payload, headers={"Content-Type": "application/json"}, timeout=45)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    for part in parts:
                        # If an inline image returned
                        if "inline_data" in part:
                            inline = part["inline_data"]
                            img_data = base64.b64decode(inline.get("data", ""))
                            mime = inline.get("mime_type", "image/jpeg")
                            # Standardize to 3.5 x 4.5 ratio
                            img = Image.open(io.BytesIO(img_data)).convert('RGB')
                            img = img.resize((700, 900), Image.Resampling.LANCZOS)
                            buf = io.BytesIO()
                            img.save(buf, format='JPEG', quality=95)
                            return True, buf.getvalue(), "image/jpeg"
                # If the text model returned description or instructions without image parts
                last_error = "قام النموذج بمعالجة الطلب ولكن لم يرجع صورة مباشرة."
            else:
                err_data = resp.json() if resp.text.startswith('{') else {}
                err_msg = err_data.get("error", {}).get("message", f"HTTP {resp.status_code}: {resp.text[:120]}")
                last_error = err_msg
        except requests.exceptions.Timeout:
            last_error = "استغرق الاتصال بخدمة Gemini وقتاً أطول من المتوقع، يرجى إعادة المحاولة."
        except Exception as e:
            last_error = str(e)

    # If Gemini generateContent did not return an image inline, try Imagen-3 / image generation if available or handle gracefully
    imagen_endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={key}"
    try:
        img_payload = {
            "instances": [{"prompt": prompt}],
            "parameters": {"sampleCount": 1, "aspectRatio": "3:4"}
        }
        resp = requests.post(imagen_endpoint, json=img_payload, headers={"Content-Type": "application/json"}, timeout=40)
        if resp.status_code == 200:
            res_json = resp.json()
            predictions = res_json.get("predictions", [])
            if predictions and "bytesBase64Encoded" in predictions[0]:
                out_bytes = base64.b64decode(predictions[0]["bytesBase64Encoded"])
                img = Image.open(io.BytesIO(out_bytes)).convert('RGB')
                img = img.resize((700, 900), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format='JPEG', quality=95)
                return True, buf.getvalue(), "image/jpeg"
    except Exception:
        pass

    return False, f"فشل الحصول على الصورة المعدلة: {last_error}", None
