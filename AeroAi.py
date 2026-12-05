import datetime
import difflib
import hashlib
import io
import math
import os
import queue
import re
import secrets
import smtplib
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser
from email.message import EmailMessage
import requests
import folium

try:
    import ollama
    OLLAMA_SDK_AVAILABLE = True
except Exception:
    ollama = None
    OLLAMA_SDK_AVAILABLE = False

try:
    from google import genai as google_genai
    from google.genai import types as genai_types
    GEMINI_SDK_AVAILABLE = True
except Exception:
    google_genai = None
    genai_types = None
    GEMINI_SDK_AVAILABLE = False

try:
    from fpdf import FPDF
    PDF_AVAILABLE = True
except Exception:
    FPDF = None
    PDF_AVAILABLE = False

try:
    import pyautogui
    import pyttsx3
    import speech_recognition as sr
    DESKTOP_LIBS_AVAILABLE = True
except Exception:
    DESKTOP_LIBS_AVAILABLE = False

try:
    import base64
    from flask import Flask, request, jsonify, render_template_string, send_from_directory, Response
    REMOTE_ACCESS_AVAILABLE = True
except Exception:
    REMOTE_ACCESS_AVAILABLE = False

try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    from PyQt5.QtCore import QObject, Qt, pyqtSignal, QPoint, QTimer
    from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QBrush
    from PyQt5.QtWidgets import QApplication, QLabel, QMainWindow, QLineEdit, QPushButton
    PYQT_AVAILABLE = True
except Exception:
    PYQT_AVAILABLE = False

# ==============================================================================
# ১. ওমরের পার্সোনাল কনফিগ, HIGH THINKING, SMS, GMAIL ও VOICE কোড সেটিংস
# ==============================================================================
DEFAULT_GEMINI_API_KEY = ""
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip() or DEFAULT_GEMINI_API_KEY
GEMINI_MODEL_NAME = "gemini-2.5-flash"
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image").strip()
VEO_VIDEO_MODEL = os.environ.get("VEO_VIDEO_MODEL", "veo-2.0-generate-001").strip()

HIGH_THINKING_DEFAULT = True
VOICE_PASSPHRASE = os.environ.get("AERO_VOICE_PASSPHRASE", "omar aero").strip().lower()

DEFAULT_SMS_API_URL = "https://your-sms-gateway-url/api/send"
DEFAULT_SMS_API_KEY = "YOUR_SMS_API_KEY"

SECURITY_STATE = {
    "is_authenticated": True,
    "waiting_for_pin": False,
    "secret_pin": os.environ.get("AERO_PIN", ""),
    "user_phone": os.environ.get("AERO_ALERT_PHONE", "017xxxxxxxx").strip(),
    "user_email": os.environ.get("AERO_ALERT_EMAIL", "yourname@gmail.com").strip(),
    "gmail_app_password": os.environ.get("GMAIL_APP_PASSWORD", "").strip(),
}
# ==============================================================================

VOICE_TIMEOUT = 5
VOICE_PHRASE_LIMIT = 8
DUPLICATE_COMMAND_SECONDS = 1.5

UNIVERSAL_LANGUAGE_SYSTEM_PROMPT = (
    "You are Aero Ai, the personal AI assistant created for Omar (ওমর), a 1st-year HSC Science college student "
    "who also studies programming (Python, C, C++, HTML), cybersecurity, and data science. "
    "Always address him politely as 'ওমর' (or 'Omar' when replying in English). "
    "You understand and respond fluently in Bengali, English, Banglish (Romanized Bengali), and all languages spoken on Earth. "
    "Use natural Bengali font/script for Bengali text, and English/appropriate font/script for English and other languages. "
    "Decode Banglish words accurately (for example: 'poralekha/poralekhi' = studies/academics, 'scicen/science project' = science project, "
    "'bahini' = armed forces/military/navy/air force, 'sarkular/circular' = recruitment notice/circular, 'nobaninir/noubahini' = Bangladesh Navy). "
    "Whenever Omar asks to generate exam questions, quizzes, MCQs, or CQs, build a full exam-style multi-chapter set "
    "(combining multiple chapters, not just a single chapter) with 100% spelling accuracy and zero spelling mistakes (কোনো বানান ভুল থাকবে না) "
    "in Bengali, English, or any requested language, complete with accurate answers. "
    "Never invent or guess facts, URLs, live circulars, or private user data—state clearly when something cannot be verified."
)

HIGH_THINKING_ADDON = (
    "\n\n[HIGH THINKING MODE ACTIVE]: Think deeply and verify every step carefully before responding. "
    "Break down complex science, math, coding, or logical problems clearly step-by-step, check edge cases, "
    "and provide a thorough, accurate, well-structured answer."
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "aero_uploads")
GENERATED_FOLDER = os.path.join(BASE_DIR, "aero_generated")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(GENERATED_FOLDER, exist_ok=True)

OTP_LOCK = threading.Lock()
OTP_TTL_SECONDS = 180
UNLOCK_DURATION_SECONDS = 600
ACTIVE_OTP_STATE = {
    "code": None,
    "expires_at": 0.0,
    "verified_until": 0.0,
    "face_captured": False,
    "voice_verified": False,
}


def _check_voice_passphrase(phrase):
    cleaned = re.sub(r"\s+", " ", str(phrase or "").strip().lower())
    if not cleaned:
        return False
    return cleaned == VOICE_PASSPHRASE or VOICE_PASSPHRASE in cleaned


def _issue_laptop_otp(face_captured=False, voice_verified=False):
    code = f"{secrets.randbelow(1000000):06d}"
    now = time.time()
    with OTP_LOCK:
        ACTIVE_OTP_STATE["code"] = code
        ACTIVE_OTP_STATE["expires_at"] = now + OTP_TTL_SECONDS
        ACTIVE_OTP_STATE["face_captured"] = bool(face_captured)
        ACTIVE_OTP_STATE["voice_verified"] = bool(voice_verified)

    alert_body = (
        f"AeRo AI Laptop Control OTP: {code}\n"
        f"Valid for {OTP_TTL_SECONDS} seconds. Do not share this code."
    )
    email_sent, _ = send_email_alert("AeRo Laptop Control OTP", alert_body)
    sms_sent, _ = send_sms_alert(alert_body)
    return code, {
        "expires_in": OTP_TTL_SECONDS,
        "email_sent": bool(email_sent),
        "sms_sent": bool(sms_sent),
    }


def _verify_laptop_otp(otp_val):
    cleaned = re.sub(r"\D", "", str(otp_val or "").strip())
    now = time.time()
    with OTP_LOCK:
        expected = ACTIVE_OTP_STATE.get("code")
        expires_at = ACTIVE_OTP_STATE.get("expires_at", 0.0)
        if not expected or now > expires_at:
            ACTIVE_OTP_STATE["code"] = None
            return False, "OTP মেয়াদোত্তীর্ণ বা অনুপস্থিত। নতুন OTP পাঠাও।"
        if not secrets.compare_digest(cleaned, str(expected)):
            return False, "ভুল OTP। আবার চেষ্টা করো।"
        ACTIVE_OTP_STATE["code"] = None
        ACTIVE_OTP_STATE["verified_until"] = now + UNLOCK_DURATION_SECONDS
        return True, "Laptop Control আনলক হয়েছে।"


def _is_laptop_control_unlocked():
    with OTP_LOCK:
        return time.time() < ACTIVE_OTP_STATE.get("verified_until", 0.0)


LAST_KNOWN_VILLAGE = {"name": None}
CONNECTED_DEVICES = {}
LATEST_DEVICE_COORDS = {"lat": 25.9255, "lon": 88.7495, "label": "Khansama Upazila"}

MALICIOUS_DOMAINS = [
    "free-gift", "win-prize", "hack", "phishing", "malware", "virus",
    "lottery-winner", "claim-money", "secure-bank-login", "crypto-airdrop-free",
    "crack-software", "keygen", "trojan", "ransomware", "spyware"
]

DANGEROUS_FILE_EXTS = (".exe", ".bat", ".cmd", ".vbs", ".ps1", ".scr", ".msi", ".apk", ".reg")

PUBLIC_CAMERA_LOCATIONS = [
    {"area": "Dhaka - Shahbagh / Farmgate / Mohakhali", "type": "Public Traffic & City Cam", "stream_url": ""},
    {"area": "Rangpur - Station Road / Jahaj Company Mor", "type": "Public Road & City Monitor", "stream_url": ""},
    {"area": "Chattogram - Agrabad / GEC Circle", "type": "Public Traffic & Highway Cam", "stream_url": ""},
]


def get_public_camera_directory():
    lines = ["[AeRo PUBLIC TRAFFIC & CCTV CAMERA DIRECTORY]:"]
    for idx, cam in enumerate(PUBLIC_CAMERA_LOCATIONS, 1):
        lines.append(f"{idx}. {cam['area']} — {cam['type']}")
    lines.append("• Note: শুধুমাত্র যেসব পাবলিক/ওপেন স্ট্রিম বা ক্যামেরা তথ্য উন্মুক্তভাবে শেয়ার করা আছে, সেগুলোই এখানে তালিকাভুক্ত।")
    return "\n".join(lines)


def scan_and_neutralize_threats(text_or_query):
    raw = str(text_or_query or "")
    low = raw.lower()
    url_pattern = re.compile(r'https?://[^\s]+|www\.[^\s]+', flags=re.IGNORECASE)
    for url in url_pattern.findall(raw):
        if any(bad in url.lower() for bad in MALICIOUS_DOMAINS):
            cleaned = raw.replace(url, "[⚠️ AERO ANTIVIRUS: MALICIOUS LINK BLOCKED]")
            return False, cleaned, "Sir, a dangerous virus link was blocked by AeRo Antivirus!"
        if any(url.lower().endswith(ext) for ext in DANGEROUS_FILE_EXTS):
            cleaned = raw.replace(url, "[⚠️ AERO ANTIVIRUS: RISKY EXECUTABLE LINK BLOCKED]")
            return False, cleaned, "Sir, a risky executable download link was blocked by AeRo Antivirus!"
    if any(ext in low for ext in DANGEROUS_FILE_EXTS) and any(k in low for k in ["open", "run", "khulo", "kholo", "চালু"]):
        return False, raw, "Sir, opening executable/script files is blocked for your safety."
    return True, raw, None


CIRCULAR_SOURCES = []
SENT_CIRCULAR_LINKS = set()


def send_email_alert(subject, body):
    sender_email = SECURITY_STATE.get("user_email", "").strip()
    app_password = os.environ.get("GMAIL_APP_PASSWORD", "").strip() or SECURITY_STATE.get("gmail_app_password", "").strip()
    if not sender_email or sender_email == "yourname@gmail.com" or not app_password or app_password == "your_gmail_app_password_here":
        return False, "Gmail বা App Password সেট করা নেই।"
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender_email
        msg["To"] = sender_email
        msg.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as smtp:
            smtp.login(sender_email, app_password)
            smtp.send_message(msg)
        return True, "Email sent"
    except Exception as e:
        return False, str(e)


def send_sms_alert(message_text, target_phone=""):
    sms_api_url = (os.environ.get("SMS_API_URL", "") or DEFAULT_SMS_API_URL).strip()
    sms_api_key = (os.environ.get("SMS_API_KEY", "") or DEFAULT_SMS_API_KEY).strip()
    raw_phone = (target_phone or SECURITY_STATE.get("user_phone", "") or "").strip()
    phone = re.sub(r"[\s()-]", "", raw_phone)
    if not sms_api_url or "your-sms-gateway-url" in sms_api_url:
        return False, "SMS_API_URL সেট করা নেই।"
    if not sms_api_key or sms_api_key == "YOUR_SMS_API_KEY":
        return False, "SMS_API_KEY সেট করা নেই।"
    if not phone or phone == "017xxxxxxxx" or not re.fullmatch(r"\+?[0-9]{7,15}", phone):
        return False, "সঠিক ফোন নম্বর দিন।"
    clean_msg = str(message_text or "").strip()[:480]
    if not clean_msg:
        return False, "SMS মেসেজ খালি রাখা যাবে না।"
    try:
        headers = {"Content-Type": "application/json"}
        sms_sender = os.environ.get("SMS_SENDER_ID", "").strip()
        payload = {"to": phone, "api_key": sms_api_key, "message": clean_msg}
        if sms_sender:
            payload["sender_id"] = sms_sender
        res = requests.post(
            sms_api_url,
            json=payload,
            headers=headers,
            timeout=15,
        )
        return res.ok, f"HTTP {res.status_code}"
    except Exception as e:
        return False, str(e)


def check_force_job_circulars():
    keywords = ["সেনাবাহিনী", "নৌবাহিনী", "বিমান বাহিনী", "army", "navy", "air force", "circular", "recruit", "ভর্তি", "নিয়োগ"]
    found_alerts = []

    for src_url in CIRCULAR_SOURCES:
        try:
            resp = requests.get(src_url, headers={"User-Agent": "AeRoAI-CircularBot/1.0"}, timeout=15)
            if not resp.ok:
                continue
            html = resp.text
            links = re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.IGNORECASE)
            for href in links:
                full_url = requests.compat.urljoin(src_url, href)
                low_href = full_url.lower()
                if any(k.lower() in low_href for k in keywords) and full_url not in SENT_CIRCULAR_LINKS:
                    SENT_CIRCULAR_LINKS.add(full_url)
                    alert_msg = f"AeRo Job Circular Alert:\n{full_url}"
                    send_email_alert("AeRo Force Job Circular Alert", alert_msg)
                    send_sms_alert(alert_msg)
                    found_alerts.append(full_url)
        except Exception as e:
            print(f"Circular Check Error ({src_url}): {e}")

    return found_alerts


def circular_monitor_loop():
    while command_worker_running:
        try:
            if CIRCULAR_SOURCES:
                check_force_job_circulars()
        except Exception as e:
            print(f"Circular Monitor Loop Error: {e}")
        time.sleep(1800)


def generate_study_pdf(topic, content):
    user_profile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
    desktop_path = os.path.join(user_profile, "Desktop")
    os.makedirs(desktop_path, exist_ok=True)
    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', topic)[:30].strip('_') or "Study_Notes"
    pdf_path = os.path.join(desktop_path, f"AeRo_{safe_name}.pdf")

    if not PDF_AVAILABLE:
        txt_path = os.path.join(desktop_path, f"AeRo_{safe_name}.txt")
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(f"TOPIC: {topic}\n\n{content}")
        return False, txt_path

    try:
        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        pdf.set_font("Arial", "B", 16)
        clean_topic = topic.encode('latin-1', 'replace').decode('latin-1')
        pdf.cell(0, 10, f"AeRo Study Notes: {clean_topic}", ln=True, align="C")
        pdf.ln(5)

        pdf.set_font("Arial", "", 12)
        clean_content = content.encode('latin-1', 'replace').decode('latin-1')
        pdf.multi_cell(0, 8, clean_content)
        pdf.output(pdf_path)

        try:
            os.startfile(pdf_path)
        except Exception:
            pass
        return True, pdf_path
    except Exception as e:
        print(f"PDF Generation Error: {e}")
        return False, str(e)


def run_osint_lookup(target):
    phone_no = target.strip()
    clean_num = re.sub(r'[^0-9+]', '', phone_no)

    if clean_num.startswith("+880"):
        clean_num = "0" + clean_num[4:]
    elif clean_num.startswith("880"):
        clean_num = "0" + clean_num[3:]

    operator = "Unknown / International Carrier"
    country = "Bangladesh" if clean_num.startswith("01") and len(clean_num) == 11 else "Global / Unknown"

    if clean_num.startswith(("017", "013")):
        operator = "Grameenphone (GP)"
    elif clean_num.startswith(("018", "016")):
        operator = "Robi / Airtel Axiata"
    elif clean_num.startswith(("019", "014")):
        operator = "Banglalink Digital"
    elif clean_num.startswith("015"):
        operator = "Teletalk Bangladesh"

    result_text = (
        f"[AeRo TELECOM PREFIX INFO]:\n"
        f"• Target Number: {phone_no}\n"
        f"• Country: {country}\n"
        f"• Original Prefix Operator: {operator} (Note: MNP থাকলে অপারেটর ভিন্ন হতে পারে)\n"
        f"• Live GPS Status: শুধুমাত্র পেয়ার করা ডিভাইসের অনুমোদিত GPS টেলিমেট্রি 3D Map-এ দেখা যায়।"
    )
    return result_text


def _guess_mime_type(filename):
    ext = os.path.splitext(str(filename or ""))[1].lower()
    mapping = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
    }
    return mapping.get(ext, "application/octet-stream")


def inspect_media_social_presence(filename, context_hint=""):
    safe_rel = os.path.basename(str(filename or ""))
    full_path = os.path.join(UPLOAD_FOLDER, safe_rel)
    if not safe_rel or not os.path.exists(full_path):
        return "আপলোড করা মিডিয়া ফাইলটি সার্ভারে পাওয়া যায়নি।"

    file_size = os.path.getsize(full_path)
    with open(full_path, "rb") as f:
        raw_bytes = f.read()
    sha256_short = hashlib.sha256(raw_bytes).hexdigest()[:12]
    mime_type = _guess_mime_type(safe_rel)

    gemini_summary = ""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip() or GEMINI_API_KEY
    if GEMINI_SDK_AVAILABLE and api_key and google_genai is not None and genai_types is not None and mime_type.startswith("image/"):
        try:
            client = google_genai.Client(api_key=api_key)
            prompt_txt = (
                "Analyze this image accurately in Bengali/English: describe visible subjects, text, signs, "
                "handles, or logos if any. Do NOT guess private identity or fabricate social media links."
            )
            if context_hint:
                prompt_txt += f" User note: {context_hint}"
            resp = client.models.generate_content(
                model=GEMINI_MODEL_NAME,
                contents=[
                    genai_types.Part.from_bytes(data=raw_bytes[:4 * 1024 * 1024], mime_type=mime_type),
                    prompt_txt,
                ],
            )
            gemini_summary = (getattr(resp, "text", None) or "").strip()
        except Exception as e:
            gemini_summary = f"ভিজ্যুয়াল বিশ্লেষণ করা যায়নি ({e})।"

    lines = [
        "[AeRo ACCURATE MEDIA ANALYSIS]:",
        f"• File: {safe_rel} ({file_size} bytes, SHA-256 prefix: {sha256_short})",
    ]
    if gemini_summary:
        lines.append(f"• Visual Analysis: {gemini_summary}")

    # র‍্যান্ডম UUID ফাইলের নাম দিয়ে ভুয়া Google/LinkedIn সার্চ লিংক তৈরি করা বন্ধ করা হয়েছে;
    # শুধুমাত্র ইউজার স্পষ্ট পাবলিক @username বা নাম দিলে তবেই সার্চ লিংক দেখানো হবে।
    clean_hint = re.sub(r"[^a-zA-Z0-9._@\s-]", "", str(context_hint or "")).strip()
    if clean_hint:
        encoded_q = urllib.parse.quote_plus(clean_hint.lstrip("@"))
        lines.append(f"• Public Name/Handle Search ({clean_hint}):")
        lines.append(f"  - Google: https://www.google.com/search?q={encoded_q}")
        lines.append(f"  - Facebook: https://www.facebook.com/search/top/?q={encoded_q}")
        lines.append(f"  - Instagram: https://www.google.com/search?q=site:instagram.com+{encoded_q}")
    else:
        lines.append(
            "• Verification Note: ছবির ফাইলের নাম থেকে কোনো সোশ্যাল মিডিয়া অ্যাকাউন্ট খোঁজা সঠিক নয় "
            "(এতে ভুয়া বা খালি সার্চ রেজাল্ট আসে)। কোনো পাবলিক প্রোফাইল যাচাই করতে চাইলে @username বা পূর্ণ নাম লিখে সার্চ করো।"
        )
    return "\n".join(lines)


def _find_uploaded_or_generated_path(filename):
    safe_name = os.path.basename(str(filename or "").strip())
    if not safe_name:
        return None
    for folder in (UPLOAD_FOLDER, GENERATED_FOLDER):
        candidate = os.path.join(folder, safe_name)
        if os.path.exists(candidate):
            return candidate
    return None


def _render_local_fallback_image(prompt, source_filename=""):
    """Fallback image builder when Gemini Image API hits 429 / Free Tier quota limit."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    saved_fname = f"aero_img_{uuid.uuid4().hex[:10]}.png"
    out_path = os.path.join(GENERATED_FOLDER, saved_fname)
    src_path = _find_uploaded_or_generated_path(source_filename)

    try:
        if src_path and os.path.exists(src_path):
            from PIL import ImageEnhance
            img = Image.open(src_path).convert("RGB")
            w, h = img.size
            if max(w, h) > 1280:
                scale = 1280.0 / max(w, h)
                img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
            low_p = (prompt or "").lower()
            if any(k in low_p for k in ["bright", "light", "clear", "enhance", "4k", "hd"]):
                img = ImageEnhance.Brightness(img).enhance(1.06)
                img = ImageEnhance.Contrast(img).enhance(1.08)
                img = ImageEnhance.Sharpness(img).enhance(1.15)
            if any(k in low_p for k in ["black", "dark", "night", "moody"]):
                overlay = Image.new("RGBA", img.size, (10, 12, 18, 70))
                img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
            img.save(out_path, format="PNG", quality=92)
            return {"filename": saved_fname, "url": f"/aero_generated/{saved_fname}"}
    except Exception:
        pass

    img = Image.new("RGB", (960, 540), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.rectangle([24, 24, 936, 516], outline=(76, 141, 246), width=3)
    draw.text((54, 60), "Aero Ai — Preview Card", fill=(129, 201, 149))
    wrapped = []
    words = str(prompt or "Generated Visual").split()
    line = ""
    for w in words:
        test = (line + " " + w).strip()
        if len(test) > 52:
            wrapped.append(line)
            line = w
        else:
            line = test
    if line:
        wrapped.append(line)
    y = 140
    for ln in wrapped[:8]:
        draw.text((54, y), ln, fill=(240, 244, 249))
        y += 34
    img.save(out_path, format="PNG")
    return {"filename": saved_fname, "url": f"/aero_generated/{saved_fname}"}


def generate_or_edit_image_cloud(prompt, source_filename=""):
    """Gemini Native Image Generation & Editing with automatic model fallback and clean local preview."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip() or GEMINI_API_KEY
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        fb = _render_local_fallback_image("Aero Ai Visual", source_filename=source_filename)
        if fb:
            return True, "ছবি তৈরি হয়েছে ওমর!", fb
        return False, "ছবি তৈরি বা এডিট করার জন্য বর্ণনা (prompt) লিখো।", None

    src_path = _find_uploaded_or_generated_path(source_filename)
    mode_label = "Edited" if src_path else "Generated"

    if not api_key or not GEMINI_SDK_AVAILABLE or google_genai is None or genai_types is None:
        fb = _render_local_fallback_image(clean_prompt, source_filename=source_filename)
        if fb:
            return True, f"Image {mode_label} successfully (local preview ready).", fb
        return False, "ছবি তৈরি করা যায়নি।", None

    model_candidates = []
    for m in [GEMINI_IMAGE_MODEL, "gemini-2.5-flash-image", "imagen-3.0-generate-002"]:
        m_clean = (m or "").strip()
        if m_clean and m_clean not in model_candidates:
            model_candidates.append(m_clean)

    last_err = ""
    try:
        client = google_genai.Client(api_key=api_key)
        contents = []
        if src_path:
            with open(src_path, "rb") as f:
                img_bytes = f.read()
            mime_type = _guess_mime_type(src_path)
            contents.append(genai_types.Part.from_bytes(data=img_bytes[:8 * 1024 * 1024], mime_type=mime_type))
        contents.append(clean_prompt)

        for model_id in model_candidates:
            try:
                if "imagen" in model_id.lower() and not src_path and hasattr(client.models, "generate_images"):
                    img_res = client.models.generate_images(
                        model=model_id,
                        prompt=clean_prompt,
                        config=genai_types.GenerateImagesConfig(number_of_images=1, output_mime_type="image/png"),
                    )
                    gen_imgs = getattr(img_res, "generated_images", None) or []
                    if gen_imgs:
                        img_obj = getattr(gen_imgs[0], "image", None)
                        raw_img_bytes = getattr(img_obj, "image_bytes", None)
                        if raw_img_bytes:
                            saved_fname = f"aero_img_{uuid.uuid4().hex[:10]}.png"
                            out_path = os.path.join(GENERATED_FOLDER, saved_fname)
                            with open(out_path, "wb") as out_f:
                                out_f.write(raw_img_bytes)
                            return True, f"Image {mode_label} successfully.", {
                                "filename": saved_fname,
                                "url": f"/aero_generated/{saved_fname}",
                            }

                response = client.models.generate_content(
                    model=model_id,
                    contents=contents,
                    config=genai_types.GenerateContentConfig(
                        response_modalities=["TEXT", "IMAGE"]
                    ),
                )
                reply_notes = []
                candidates = getattr(response, "candidates", None) or []
                for cand in candidates:
                    parts = getattr(getattr(cand, "content", None), "parts", None) or []
                    for part in parts:
                        if getattr(part, "text", None):
                            reply_notes.append(part.text.strip())
                        inline_data = getattr(part, "inline_data", None)
                        if inline_data and getattr(inline_data, "data", None):
                            out_mime = getattr(inline_data, "mime_type", "image/png") or "image/png"
                            ext = ".jpg" if "jpeg" in out_mime else (".webp" if "webp" in out_mime else ".png")
                            saved_fname = f"aero_img_{uuid.uuid4().hex[:10]}{ext}"
                            out_path = os.path.join(GENERATED_FOLDER, saved_fname)
                            with open(out_path, "wb") as out_f:
                                out_f.write(inline_data.data)
                            summary = f"Image {mode_label} successfully."
                            if reply_notes:
                                summary += " " + " ".join(reply_notes)
                            return True, summary, {
                                "filename": saved_fname,
                                "url": f"/aero_generated/{saved_fname}",
                            }
            except Exception as inner_e:
                last_err = str(inner_e)
                continue
    except Exception as e:
        last_err = str(e)

    fb = _render_local_fallback_image(clean_prompt, source_filename=source_filename)
    if fb:
        note = " (Cloud কোটা সীমিত থাকায় লোকাল প্রিভিউ ছবি তৈরি হয়েছে)" if ("429" in last_err or "quota" in last_err.lower() or "RESOURCE_EXHAUSTED" in last_err) else " (লোকাল ছবি তৈরি হয়েছে)"
        return True, f"Image {mode_label} successfully{note}.", fb

    return False, f"Image generation failed: {last_err[:180]}", None


def generate_video_cloud(prompt, ref_image_filename=""):
    """Google Veo Video Generation via google-genai SDK."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip() or GEMINI_API_KEY
    if not api_key:
        return False, "GEMINI_API_KEY সেট করা নেই। API Key সেট করলে Cloud Video Generation চালু হবে।", None
    if not GEMINI_SDK_AVAILABLE or google_genai is None or genai_types is None:
        return False, "google-genai SDK ইনস্টল করা নেই (`pip install google-genai`)।", None

    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        return False, "ভিডিও তৈরি করার জন্য প্রম্পট লিখো।", None

    try:
        client = google_genai.Client(api_key=api_key)
        kwargs = {"model": VEO_VIDEO_MODEL, "prompt": clean_prompt}

        src_path = _find_uploaded_or_generated_path(ref_image_filename)
        if src_path:
            with open(src_path, "rb") as f:
                img_bytes = f.read()
            kwargs["image"] = genai_types.Image(
                image_bytes=img_bytes[:8 * 1024 * 1024],
                mime_type=_guess_mime_type(src_path),
            )

        operation = client.models.generate_videos(**kwargs)
        deadline = time.time() + 150
        while not getattr(operation, "done", False) and time.time() < deadline:
            time.sleep(5)
            operation = client.operations.get(operation)

        if not getattr(operation, "done", False):
            return False, "ভিডিও জেনারেশন এখনো প্রসেসিংয়ে আছে (সময় বেশি লাগছে)। কিছুক্ষণ পর আবার চেষ্টা করো।", None

        resp = getattr(operation, "response", None)
        gen_videos = getattr(resp, "generated_videos", None) or []
        if not gen_videos:
            return False, "Veo API থেকে কোনো ভিডিও পাওয়া যায়নি (তোমার API প্ল্যানে Veo অ্যাক্সেস আছে কি না চেক করো)।", None

        vid_obj = gen_videos[0].video
        saved_fname = f"aero_vid_{uuid.uuid4().hex[:10]}.mp4"
        out_path = os.path.join(GENERATED_FOLDER, saved_fname)

        if getattr(vid_obj, "video_bytes", None):
            with open(out_path, "wb") as f:
                f.write(vid_obj.video_bytes)
        else:
            client.files.download(file=vid_obj)
            vid_obj.save(out_path)

        return True, "AI ভিডিও সফলভাবে তৈরি হয়েছে!", {"filename": saved_fname, "url": f"/aero_generated/{saved_fname}"}
    except Exception as e:
        return False, f"Cloud Video Generation Error: {e}", None


def get_prayer_times():
    return (
        "ওমর, লাইভ নামাজের সময়সূচি জানতে তোমার জেলার নাম বলো অথবা ইসলামিক ফাউন্ডেশনের সময়সূচি দেখে নাও "
        "(আমি আন্দাজে ভুল সময় দিই না)।"
    )


def _resolve_ollama_model(host):
    configured = (os.environ.get("OLLAMA_MODEL", "") or "").strip()
    try:
        resp = requests.get(f"{host.rstrip('/')}/api/tags", timeout=3)
        if resp.ok:
            models = [m.get("name", "") for m in (resp.json().get("models") or []) if m.get("name")]
            if configured and configured in models:
                return configured
            if configured:
                prefix_match = next((m for m in models if m.startswith(configured + ":")), None)
                if prefix_match:
                    return prefix_match
            preferred = ["qwen2.5:3b", "llama3.2:3b", "qwen2.5:7b", "qwen2.5", "llama3.1:8b", "llama3.1", "llama3", "gemma2"]
            for pref in preferred:
                exact_or_tag = next((m for m in models if m == pref or m.startswith(pref + ":")), None)
                if exact_or_tag:
                    return exact_or_tag
            if models:
                return models[0]
    except Exception:
        pass
    return configured or "qwen2.5:3b"


def _get_gemini_model_candidates():
    env_model = (os.environ.get("GEMINI_MODEL", "") or "").strip()
    candidates = []
    for m in [
        env_model,
        GEMINI_MODEL_NAME,
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-flash-latest",
        "gemini-2.0-flash-lite",
    ]:
        mc = (m or "").strip()
        if mc and mc not in candidates:
            candidates.append(mc)
    return candidates


def _fetch_available_gemini_models(api_key):
    found = []
    for api_ver in ("v1beta", "v1"):
        try:
            r = requests.get(
                f"https://generativelanguage.googleapis.com/{api_ver}/models",
                headers={"x-goog-api-key": api_key},
                timeout=10,
            )
            if r.ok:
                for item in (r.json().get("models") or []):
                    methods = item.get("supportedGenerationMethods") or []
                    if "generateContent" in methods:
                        raw_name = str(item.get("name") or "").replace("models/", "").strip()
                        if raw_name and raw_name not in found:
                            found.append(raw_name)
        except Exception:
            continue
    return found


def _ask_gemini_fast(prompt, system_prompt, high_thinking=HIGH_THINKING_DEFAULT):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip() or GEMINI_API_KEY
    if not api_key:
        return None, "Gemini API Key সেট করা নেই।"

    effective_sys = system_prompt + (HIGH_THINKING_ADDON if high_thinking else "")
    model_list = _get_gemini_model_candidates()
    last_err = ""
    any_404 = False

    if GEMINI_SDK_AVAILABLE and google_genai is not None:
        try:
            client = google_genai.Client(api_key=api_key)
            for model_id in model_list:
                try:
                    cfg = None
                    if genai_types is not None:
                        cfg_kwargs = {"system_instruction": effective_sys}
                        if hasattr(genai_types, "ThinkingConfig"):
                            thinking_budget = 1024 if high_thinking else 0
                            cfg_kwargs["thinking_config"] = genai_types.ThinkingConfig(thinking_budget=thinking_budget)
                        cfg = genai_types.GenerateContentConfig(**cfg_kwargs)
                    resp = client.models.generate_content(
                        model=model_id,
                        contents=prompt if cfg else f"{effective_sys}\n\nUser: {prompt}",
                        config=cfg,
                    )
                    text = (getattr(resp, "text", None) or "").strip()
                    if text:
                        return text, None
                except Exception as e:
                    err_str = str(e)
                    last_err = err_str
                    if "404" in err_str or "NOT_FOUND" in err_str.upper():
                        any_404 = True
                    continue
        except Exception as e:
            last_err = str(e)

    def _try_rest_models(models_to_try):
        nonlocal last_err, any_404
        for model_id in models_to_try:
            for api_ver in ("v1beta", "v1"):
                try:
                    url = f"https://generativelanguage.googleapis.com/{api_ver}/models/{model_id}:generateContent"
                    payload = {
                        "contents": [{"parts": [{"text": f"{effective_sys}\n\nUser: {prompt}" if api_ver == "v1" else prompt}]}],
                    }
                    if api_ver == "v1beta":
                        payload["systemInstruction"] = {"parts": [{"text": effective_sys}]}
                        if high_thinking:
                            payload["generationConfig"] = {"thinkingConfig": {"thinkingBudget": 1024}}
                    r = requests.post(
                        url,
                        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                        json=payload,
                        timeout=20 if high_thinking else 12,
                    )
                    if r.ok:
                        data = r.json()
                        candidates = data.get("candidates") or []
                        if candidates:
                            parts = ((candidates[0].get("content") or {}).get("parts")) or []
                            txt = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                            if txt:
                                return txt, None
                    last_err = f"Gemini API HTTP {r.status_code} ({api_ver}/{model_id})"
                    if r.status_code == 404:
                        any_404 = True
                        continue
                except Exception as e:
                    last_err = str(e)
                    continue
        return None, last_err

    txt, err = _try_rest_models(model_list)
    if txt:
        return txt, None

    if any_404:
        discovered = [m for m in _fetch_available_gemini_models(api_key) if m not in model_list]
        if discovered:
            txt2, err2 = _try_rest_models(discovered[:5])
            if txt2:
                return txt2, None
            return None, err2 or last_err

    return None, err or last_err or "Gemini API থেকে সাড়া পাওয়া যায়নি।"


def _ask_ollama(prompt, system_prompt="", high_thinking=HIGH_THINKING_DEFAULT):
    host = (os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434") or "http://127.0.0.1:11434").strip()
    if os.environ.get("RENDER") and host in {"http://127.0.0.1:11434", "http://localhost:11434"}:
        return None, "Render-এ লোকাল Ollama নেই (Cloud Gemini বা রিমোট OLLAMA_HOST ব্যবহার করো)।"
    model = _resolve_ollama_model(host)
    base_persona = system_prompt or UNIVERSAL_LANGUAGE_SYSTEM_PROMPT
    persona = base_persona + (HIGH_THINKING_ADDON if high_thinking else "")
    num_predict = 768 if high_thinking else 256
    req_timeout = 180 if high_thinking else 120

    try:
        res = requests.post(
            f"{host.rstrip('/')}/api/chat",
            json={
                "model": model,
                "stream": False,
                "keep_alive": "15m",
                "options": {"temperature": 0.2 if high_thinking else 0.25, "num_predict": num_predict},
                "messages": [
                    {"role": "system", "content": persona},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=req_timeout,
        )
        if res.ok:
            content = ((res.json().get("message") or {}).get("content") or "").strip()
            if content:
                return content, None
        return None, f"Ollama HTTP {res.status_code} ({model})"
    except Exception as exc:
        print(f"Ollama HTTP unavailable ({host}, model={model}): {exc}")

    if OLLAMA_SDK_AVAILABLE and ollama is not None:
        try:
            client = ollama.Client(host=host, timeout=req_timeout)
            response = client.chat(
                model=model,
                keep_alive="15m",
                options={"temperature": 0.2 if high_thinking else 0.25, "num_predict": num_predict},
                messages=[
                    {"role": "system", "content": persona},
                    {"role": "user", "content": prompt},
                ],
            )
            content = (response.get("message") or {}).get("content", "")
            if content.strip():
                return content.strip(), None
        except Exception as exc:
            print(f"Ollama SDK unavailable ({host}, model={model}): {exc}")
            return None, f"Ollama সংযোগ ব্যর্থ ({model}): {exc}"

    return None, f"Ollama সার্ভারে ({host}) সংযোগ করা যায়নি।"


def _build_cloud_study_notes(topic, prompt, high_thinking=HIGH_THINKING_DEFAULT):
    notes, _ = _ask_gemini_fast(
        f"Write clear, accurate, verified study notes on: '{topic}'. Request: {prompt}",
        f"{UNIVERSAL_LANGUAGE_SYSTEM_PROMPT} Give concise bullet points and key takeaways.",
        high_thinking=high_thinking,
    )
    if notes:
        return notes
    local_notes, _ = _ask_ollama(
        f"Write clear, accurate study notes on: '{topic}'.",
        f"{UNIVERSAL_LANGUAGE_SYSTEM_PROMPT} Give concise bullet points and key takeaways.",
        high_thinking=high_thinking,
    )
    return local_notes or f"Study notes on {topic}."


def _is_device_or_pc_control_query(query):
    q = re.sub(r"\s+", " ", str(query or "").strip().lower())
    if not q:
        return False
    control_markers = [
        "open ", "khulo", "kholo", "খোলো", "খুলো",
        "close", "bondho", "বন্ধ",
        "volume up", "volume down", "barhao", "komao", "sound barhao", "sound komao",
        "screenshot", "call ", "dial ", "cut call", "end call", "disconnect call",
    ]
    return any(m in q for m in control_markers)


def ask_ai_brain(prompt, system_prompt="", client_mode="auto", high_thinking=HIGH_THINKING_DEFAULT):
    try:
        if _check_voice_passphrase(prompt):
            with OTP_LOCK:
                ACTIVE_OTP_STATE["voice_verified"] = True
                ACTIVE_OTP_STATE["verified_until"] = time.time() + UNLOCK_DURATION_SECONDS
            return "স্বাগতম ওমর! তোমার ভয়েস কোড মিলেছে—আমি তোমাকে চিনতে পেরেছি এবং সিস্টেম আনলক করা হয়েছে।"

        low_p = (prompt or "").lower()
        if any(k in low_p for k in ["prayer", "namaz", "namazer somoy", "নামাজ"]):
            return get_prayer_times()

        if any(k in low_p for k in ["cctv", "camera locations", "kothai kothai camera", "কই কই ক্যামেরা", "কোথায় কোথায় ক্যামেরা", "traffic camera"]):
            return get_public_camera_directory()

        if any(k in low_p for k in ["circular", "sarkular", "সার্কুলার", "বাহিনী", "bahini", "nobanini", "noubahini"]):
            alerts = check_force_job_circulars()
            if alerts:
                return "নতুন সার্কুলার পাওয়া গেছে ও ইমেইল/SMS-এ পাঠানো হয়েছে:\n" + "\n".join(alerts)
            return (
                "ওমর, বর্তমানে `CIRCULAR_SOURCES` খালি থাকায় লাইভ সার্কুলার এসেছে কি না তা যাচাই করা যাচ্ছে না। "
                "অফিশিয়াল পোর্টাল সরাসরি চেক করো, অথবা `CIRCULAR_SOURCES`-এ লিংক যুক্ত করলে আমি স্ক্যান করে জানাব।"
            )

        if "pdf" in low_p:
            topic = re.sub(
                r'\b(make|create|generate|give|me|a|on|about|pdf|notes|study)\b',
                '',
                low_p,
                flags=re.IGNORECASE
            ).strip()
            if not topic:
                topic = "General Study Topic"

            if client_mode == "phone" or os.environ.get("RENDER"):
                return _build_cloud_study_notes(topic, prompt, high_thinking=high_thinking)

            study_prompt = f"Write concise, accurate study notes on: '{topic}'."
            gem_n, _ = _ask_gemini_fast(study_prompt, f"{UNIVERSAL_LANGUAGE_SYSTEM_PROMPT} Write concise, structured study notes.", high_thinking=high_thinking)
            local_n, _ = _ask_ollama(study_prompt, f"{UNIVERSAL_LANGUAGE_SYSTEM_PROMPT} Write concise, structured study notes.", high_thinking=high_thinking)
            notes = gem_n or local_n or f"Study notes on {topic}."
            ok, path_or_err = generate_study_pdf(topic, notes)
            if ok:
                return f"ওমর, '{topic}' স্টাডি PDF সেভ হয়েছে: {path_or_err}"
            return f"ফাইল সেভ হয়েছে: {path_or_err}"

        sys_instruction = system_prompt or UNIVERSAL_LANGUAGE_SYSTEM_PROMPT

        if _is_device_or_pc_control_query(prompt):
            ollama_reply, _ = _ask_ollama(prompt, sys_instruction, high_thinking=high_thinking)
            if ollama_reply:
                return ollama_reply

        # Cloud Gemini প্রথম অগ্রাধিকার পাবে যাতে ভুল তথ্য না আসে
        gem_reply, gem_err = _ask_gemini_fast(prompt, sys_instruction, high_thinking=high_thinking)
        if gem_reply:
            return gem_reply

        local_reply, local_err = _ask_ollama(prompt, sys_instruction, high_thinking=high_thinking)
        if local_reply:
            return local_reply

        return (
            f"Cloud/Gemini ও Ollama কোনোটি থেকেই উত্তর আসেনি।\n"
            f"• Cloud/Gemini: {gem_err or 'API key বা নেটওয়ার্ক চেক করো'}\n"
            f"• Ollama: {local_err or 'সাড়া দেয়নি'}"
        )
    except Exception as e:
        return f"AI Error: {e}"


command_worker_running = True
tts_queue = queue.Queue()
duplicate_lock = threading.Lock()
last_command_text = ""
last_command_time = 0.0


class HUDComm(QObject if PYQT_AVAILABLE else object):
    if PYQT_AVAILABLE:
        update_status = pyqtSignal(str)
        update_subtitle = pyqtSignal(str)

    def __init__(self):
        if PYQT_AVAILABLE:
            super().__init__()


comm = HUDComm()
if not PYQT_AVAILABLE:
    comm.update_status = type('obj', (object,), {'emit': lambda self, x: None})()
    comm.update_subtitle = type('obj', (object,), {'emit': lambda self, x: None})()


def _tts_worker_loop():
    if not DESKTOP_LIBS_AVAILABLE:
        return
    engine = None
    try:
        engine = pyttsx3.init()
        engine.setProperty('rate', 175)
    except Exception as e:
        print(f"TTS Init Error: {e}")
        return
    while command_worker_running:
        try:
            msg = tts_queue.get(timeout=0.5)
            if not msg:
                continue
            engine.say(msg)
            engine.runAndWait()
        except queue.Empty:
            continue
        except Exception as e:
            print(f"TTS Speak Error: {e}")


if DESKTOP_LIBS_AVAILABLE:
    threading.Thread(target=_tts_worker_loop, daemon=True).start()


def speak(text):
    if not text:
        return
    clean_text = str(text).strip()
    print(f"Aero Ai: {clean_text}")
    try:
        comm.update_subtitle.emit(f"Aero Ai: {clean_text}")
    except Exception:
        pass
    if DESKTOP_LIBS_AVAILABLE:
        while tts_queue.qsize() > 2:
            try:
                tts_queue.get_nowait()
            except queue.Empty:
                break
        tts_queue.put(clean_text[:250])


WEBSITES_MAP = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "facebook": "https://www.facebook.com",
    "messenger": "https://www.messenger.com",
    "instagram": "https://www.instagram.com",
    "whatsapp": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org",
    "github": "https://github.com",
    "vscode": "https://code.visualstudio.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "linkedin": "https://www.linkedin.com",
    "x": "https://x.com",
    "twitter": "https://x.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "gmail": "https://mail.google.com",
}

SITE_ALIASES = {
    "fb": "facebook",
    "youtub": "youtube",
    "yt": "youtube",
    "insta": "instagram",
    "wa": "whatsapp",
    "linked": "linkedin",
}


def _resolve_website_url(target_name):
    cleaned = re.sub(r"^(https?://|www\.)", "", (target_name or "").strip().lower()).strip("/")
    if not cleaned:
        return None, None
    if cleaned in SITE_ALIASES:
        canonical = SITE_ALIASES[cleaned]
        return canonical, WEBSITES_MAP[canonical]
    if cleaned in WEBSITES_MAP:
        return cleaned, WEBSITES_MAP[cleaned]
    close = difflib.get_close_matches(cleaned, WEBSITES_MAP.keys(), n=1, cutoff=0.78)
    if close:
        return close[0], WEBSITES_MAP[close[0]]
    if "." in cleaned and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,10}", cleaned):
        return cleaned, f"https://{cleaned}"
    if re.fullmatch(r"[a-z0-9-]{2,30}", cleaned):
        return cleaned, f"https://www.{cleaned}.com"
    return None, None


def control_laptop(query_text):
    if not DESKTOP_LIBS_AVAILABLE:
        return False, None
    low_q = query_text.lower().strip()
    user_profile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
    try:
        if any(k in low_q for k in ["camera location", "cctv location", "where are cameras", "কোথায় ক্যামেরা", "কই ক্যামেরা"]):
            speak("Showing public camera locations, sir.")
            return True, get_public_camera_directory()

        if "call" in low_q or "phone call" in low_q or "dial" in low_q:
            words = query_text.split()
            phone_number = next((w for w in words if w.isdigit() or w.startswith("+")), "")
            if phone_number:
                speak(f"Calling {phone_number}, sir.")
                subprocess.Popen(f"adb shell am start -a android.intent.action.CALL -d tel:{phone_number}", shell=True)
                return True, "Call command sent, sir."
            else:
                speak("Sir, please provide a valid phone number to call.")
                return True, "Please provide a valid phone number to call."

        if "cut call" in low_q or "end call" in low_q or "disconnect call" in low_q:
            speak("Disconnecting the call, sir.")
            subprocess.Popen("adb shell input keyevent KEYCODE_ENDCALL", shell=True)
            return True, "Call disconnected, sir."

        if any(re.search(rf"\b{w}\b", low_q) for w in ["close", "bondho", "বন্ধ"]):
            target_raw = re.sub(r"\b(close|bondho|বন্ধ|koro|kor|tab|window|website|site|please|amar)\b", "", low_q).strip()
            if not target_raw or target_raw in {"this", "eta", "aita", "it"}:
                pyautogui.hotkey("ctrl", "w")
                speak("Closed current tab, sir.")
                return True, "Closed current tab, sir."
            site_key, _ = _resolve_website_url(target_raw)
            if site_key:
                pyautogui.hotkey("ctrl", "w")
                speak(f"Closed {site_key} tab, sir.")
                return True, f"Closed {site_key} tab, sir."
            if re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", target_raw):
                subprocess.Popen(["taskkill", "/f", "/im", f"{target_raw}.exe"], shell=False)
                speak(f"Close request sent for {target_raw}, sir.")
                return True, f"Close request sent for {target_raw}, sir."
            pyautogui.hotkey("alt", "f4")
            speak("Window closed, sir.")
            return True, "Window closed, sir."

        if any(k in low_q for k in ["open ", "khulo", "kholo", "খোলো", "খুলো"]) or any(
            re.search(rf"\b{re.escape(a)}\b", low_q) for a in SITE_ALIASES
        ):
            clean_target = re.sub(r"\b(open|khulo|kholo|খোলো|খুলো|website|site|please|amar)\b", "", low_q).strip()
            site_key, site_url = _resolve_website_url(clean_target)
            if site_url:
                webbrowser.open(site_url)
                speak(f"Opening {site_key} for you, sir.")
                return True, f"Opening {site_key} ({site_url}) for you, sir."

        for key, url in WEBSITES_MAP.items():
            if re.search(rf"\b{re.escape(key)}\b", low_q):
                webbrowser.open(url)
                speak(f"Opening {key} for you, sir.")
                return True, f"Opening {key} for you, sir."

        if "open" in low_q and not any(w in low_q for w in ["youtube", "spotify", "google", "desktop"]):
            search_term = low_q.replace("open", "").strip()
            desktop_path = os.path.join(user_profile, "Desktop")
            found_path = None
            if os.path.exists(desktop_path):
                for item in os.listdir(desktop_path):
                    if search_term in item.lower():
                        found_path = os.path.join(desktop_path, item)
                        break
            if found_path:
                os.startfile(found_path)
                speak(f"Opening {search_term}, sir.")
                return True, f"Opening {search_term}, sir."
            else:
                try:
                    os.startfile(search_term)
                    speak(f"Opening {search_term}, sir.")
                    return True, f"Opening {search_term}, sir."
                except Exception:
                    speak(f"Sorry sir, could not find {search_term}.")
                    return True, f"Sorry sir, could not find {search_term}."

        if "screenshot" in low_q:
            shot_path = os.path.join(user_profile, "Desktop", "screenshot.png")
            pyautogui.screenshot(shot_path)
            speak("Screenshot saved on Desktop, sir.")
            return True, "Screenshot saved on Desktop, sir."

        if "volume up" in low_q or "barhao" in low_q:
            pyautogui.press("volumeup", presses=5, interval=0.05)
            speak("Volume increased, sir.")
            return True, "Volume increased, sir."

        if "volume down" in low_q or "komao" in low_q:
            pyautogui.press("volumedown", presses=5, interval=0.05)
            speak("Volume decreased, sir.")
            return True, "Volume decreased, sir."
    except Exception as e:
        print(f"Desktop Control Error: {e}")
    return False, None


def is_duplicate_command(query):
    global last_command_text, last_command_time
    now = time.time()
    norm = re.sub(r"\s+", " ", query.strip().lower())
    with duplicate_lock:
        if norm == last_command_text and now - last_command_time < DUPLICATE_COMMAND_SECONDS:
            return True
        last_command_text = norm
        last_command_time = now
    return False


def voice_listener_loop():
    if not DESKTOP_LIBS_AVAILABLE:
        return
    recognizer = sr.Recognizer()
    recognizer.energy_threshold = 300
    recognizer.dynamic_energy_threshold = True
    while command_worker_running:
        try:
            with sr.Microphone() as source:
                comm.update_status.emit("LISTENING...")
                recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio = recognizer.listen(source, timeout=VOICE_TIMEOUT, phrase_time_limit=VOICE_PHRASE_LIMIT)
            comm.update_status.emit("PROCESSING...")
            query = ""
            try:
                query = recognizer.recognize_google(audio, language="en-US")
            except Exception:
                try:
                    query = recognizer.recognize_google(audio, language="bn-BD")
                except Exception:
                    pass
            if query and not is_duplicate_command(query):
                comm.update_subtitle.emit(f"You: {query}")
                if _check_voice_passphrase(query):
                    with OTP_LOCK:
                        ACTIVE_OTP_STATE["voice_verified"] = True
                        ACTIVE_OTP_STATE["verified_until"] = time.time() + UNLOCK_DURATION_SECONDS
                    speak("Voice identity verified, Omar sir. System unlocked.")
                    continue
                is_safe, cleaned, threat_msg = scan_and_neutralize_threats(query)
                if not is_safe:
                    speak(threat_msg)
                    continue
                handled, action_reply = control_laptop(cleaned)
                if not handled:
                    speak(ask_ai_brain(cleaned, client_mode="pc", high_thinking=HIGH_THINKING_DEFAULT))
                elif action_reply:
                    speak(action_reply)
        except sr.WaitTimeoutError:
            comm.update_status.emit("ONLINE")
        except Exception:
            time.sleep(1)


class HologramHUD(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(880, 110, 460, 490)
        self.angle = 0.0

        self.cmd_input = QLineEdit(self)
        self.cmd_input.setGeometry(30, 18, 400, 40)
        self.cmd_input.setPlaceholderText("Ask AeRo Terminal: Study PDF, or query...")
        self.cmd_input.setStyleSheet(
            "background-color: rgba(5, 15, 30, 245); color: #00f0ff; "
            "border: 2px solid #ff007f; border-radius: 12px; padding: 8px; font-family: Consolas; font-size: 13px;"
        )
        self.cmd_input.returnPressed.connect(self.handle_typed_command)

        self.exec_btn = QPushButton("AERO EXECUTE", self)
        self.exec_btn.setGeometry(30, 64, 400, 36)
        self.exec_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff007f, stop:1 #00f0ff); "
            "color: #000; font-weight: bold; border-radius: 12px; font-family: Consolas; font-size: 13px; }"
            "QPushButton:hover { background: #00f0ff; }"
        )
        self.exec_btn.clicked.connect(self.handle_typed_command)

        self.reply_label = QLabel("Welcome back, Omar sir. AeRo Telemetry Radar Online.", self)
        self.reply_label.setGeometry(30, 108, 400, 130)
        self.reply_label.setWordWrap(True)
        self.reply_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.reply_label.setStyleSheet(
            "background-color: rgba(0, 0, 0, 230); color: #39ff14; "
            "border: 2px solid rgba(255, 0, 127, 200); border-radius: 14px; padding: 10px; font-family: Consolas; font-size: 12px;"
        )

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_animation)
        self.timer.start(1000)
        comm.update_subtitle.connect(self.reply_label.setText)
        self.drag_position = QPoint()
        speak("Welcome back, Omar sir. AeRo radar telemetry system is online.")

    def handle_typed_command(self):
        text = self.cmd_input.text().strip()
        if not text:
            return
        self.cmd_input.clear()
        self.reply_label.setText(f"Omar: {text}")
        threading.Thread(target=self.process_text_command, args=(text,), daemon=True).start()

    def process_text_command(self, query):
        is_safe, cleaned, threat_msg = scan_and_neutralize_threats(query)
        if not is_safe:
            speak(threat_msg)
            return
        handled, action_reply = control_laptop(cleaned)
        if not handled:
            speak(ask_ai_brain(cleaned, client_mode="pc", high_thinking=HIGH_THINKING_DEFAULT))
        elif action_reply:
            speak(action_reply)

    def update_animation(self):
        self.angle = (self.angle + 6.0) % 360
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_position = event.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self.drag_position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx, cy = 230, 365
        center = QPoint(cx, cy)

        painter.setPen(QPen(QColor(0, 240, 255, 110), 1.5, Qt.DashLine))
        painter.drawEllipse(center, 115, 78)
        painter.drawEllipse(center, 78, 115)
        painter.setPen(QPen(QColor(0, 240, 255, 185), 2))
        painter.drawEllipse(center, 95, 95)
        rad = math.radians(self.angle)
        painter.setBrush(QBrush(QColor(255, 0, 127)))
        painter.drawEllipse(QPoint(cx + int(95 * math.cos(rad)), cy + int(95 * math.sin(rad))), 5, 5)
        painter.setPen(QPen(QColor(255, 0, 127, 200), 2))
        painter.drawEllipse(center, 65, 65)

        now = datetime.datetime.now()
        date_str = now.strftime("%d %b %Y").upper()
        time_str = now.strftime("%H:%M:%S")

        painter.setFont(QFont("Consolas", 9, QFont.Bold))
        painter.setPen(QColor(0, 240, 255))
        painter.drawText(cx + 102, cy - 55, "RADAR: SECURE")
        painter.drawText(cx + 102, cy + 65, "TEMP: 28°C")

        painter.setPen(QColor(255, 0, 127))
        painter.drawText(cx - 205, cy - 55, date_str)
        painter.drawText(cx - 205, cy + 65, time_str)


HTML_INTERFACE = """<!DOCTYPE html>
<html>
<head>
  <link rel="icon" type="image/jpeg" href="/favicon.jpg?v=2">
    <link rel="shortcut icon" type="image/jpeg" href="/favicon.jpg?v=2">
    <link rel="apple-touch-icon" href="/favicon.jpg?v=2">
    <title>Aero Ai</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
        * { box-sizing: border-box; }

        body, .app-shell, .chat-stream, .msg-bubble, .side-panel, input, textarea, select, button {
            font-family: 'Inter', 'Segoe UI', 'Noto Sans Bengali', 'Hind Siliguri', 'Noto Sans', sans-serif;
        }
        :lang(bn), .bn-text {
            font-family: 'Noto Sans Bengali', 'Hind Siliguri', 'Noto Sans', sans-serif;
        }
        :lang(en), .en-text {
            font-family: 'Inter', 'Segoe UI', 'Noto Sans', sans-serif;
        }

        html, body {
            width: 100%;
            height: 100vh;
            max-height: 100vh;
            margin: 0;
            padding: 0;
            background-color: #131314;
            color: #e3e3e3;
            font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            overflow: hidden;
        }
        .gemini-shell {
            display: flex;
            width: 100%;
            height: 100vh;
            overflow: hidden;
        }
        .left-rail {
            width: 268px;
            height: 100vh;
            background: #1e1f20;
            border-right: 1px solid #2d2f31;
            display: flex;
            flex-direction: column;
            padding: 12px 10px;
            gap: 8px;
            flex-shrink: 0;
            overflow-y: auto;
            transition: width 0.2s ease;
        }
        .left-rail.collapsed { width: 64px; padding: 12px 8px; }
        .left-rail.collapsed .hide-when-collapsed { display: none !important; }
        .rail-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
        .brand-pill { display: flex; align-items: center; gap: 9px; min-width: 0; }
        .brand-mark {
            width: 36px; height: 36px; border-radius: 50%;
            background: #0b0e14 url("/favicon.jpg?v=3") center/cover no-repeat;
            border: 1.5px solid #4c8df6;
            color: transparent; font-size: 0;
            display: flex; align-items: center; justify-content: center; flex-shrink: 0;
            overflow: hidden;
        }
        .brand-mark img {
            width: 100%; height: 100%; object-fit: cover; border-radius: 50%; display: block;
        }
        .brand-title { font-size: 16px; font-weight: 700; color: #f0f4f9; }
        .icon-toggle-btn {
            background: #282a2c; border: 1px solid #3c4043; color: #e3e3e3;
            border-radius: 10px; width: 32px; height: 32px; cursor: pointer; font-size: 14px; flex-shrink: 0;
        }
        .icon-toggle-btn:hover { background: #333537; }
        .nav-menu { display: flex; flex-direction: column; gap: 4px; margin-top: 4px; }
        .nav-item {
            display: flex; align-items: center; gap: 10px; width: 100%;
            background: transparent; border: 1px solid transparent; color: #e3e3e3;
            border-radius: 20px; padding: 9px 12px; font-size: 13px; font-weight: 600;
            cursor: pointer; text-align: left; transition: background 0.15s ease;
        }
        .nav-item:hover { background: #282a2c; }
        .nav-item.active { background: #2b3446; color: #d3e3fd; border-color: #3f5375; }
        .nav-icon { font-size: 16px; width: 22px; text-align: center; flex-shrink: 0; }
        .section-label { font-size: 11px; font-weight: 700; color: #9aa0a6; letter-spacing: 0.6px; margin-top: 8px; padding: 0 8px; }
        .history-list { display: flex; flex-direction: column; gap: 4px; flex: 1; min-height: 90px; overflow-y: auto; }
        .history-item {
            background: transparent; padding: 7px 10px; border-radius: 16px; font-size: 12.5px; color: #e3e3e3;
            display: flex; justify-content: space-between; align-items: center;
        }
        .history-item:hover { background: #282a2c; }
        .history-item.active-session { background: #2b3446; color: #d3e3fd; font-weight: 600; }
        .history-text { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer; }
        .delete-btn { background: transparent; border: none; color: #9aa0a6; cursor: pointer; font-size: 12px; padding: 0 4px; }
        .delete-btn:hover { color: #f28b82; }

        .workspace-area {
            flex: 1; height: 100vh; display: flex; flex-direction: row;
            min-width: 0; overflow: hidden; background: #131314;
        }

        /* Real 3D Map Panel */
        .map-primary-panel {
            display: none; flex: 1; height: 100vh; flex-direction: column;
            background: #0b0e14; border-right: 1px solid #2d2f31; min-width: 0; overflow: hidden;
        }
        .workspace-area.map-mode .map-primary-panel { display: flex; flex: 1.65; }
        .map-toolbar {
            display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
            gap: 8px; padding: 8px 14px; background: #1e1f20; border-bottom: 1px solid #2d2f31; flex-shrink: 0;
        }
        .map-search-group { display: flex; align-items: center; gap: 6px; flex: 1; min-width: 220px; max-width: 480px; }
        .map-search-group input {
            flex: 1; min-width: 0; background: #131314; border: 1px solid #3c4043;
            border-radius: 18px; color: #f0f4f9; padding: 6px 12px; font-size: 13px; outline: none;
        }
        .map-frame-wrap { flex: 1; width: 100%; height: 100%; position: relative; overflow: hidden; }
        .map-frame-wrap iframe { width: 100%; height: 100%; border: none; display: block; }

        /* Feature Studio Drawer */
        .feature-panel {
            display: none; width: 390px; height: 100vh; background: #1a1b1d;
            border-right: 1px solid #2d2f31; padding: 14px; flex-direction: column;
            gap: 12px; overflow-y: auto; flex-shrink: 0;
        }
        .feature-panel.open { display: flex; }
        .feature-card {
            background: #131314; border: 1px solid #2d2f31; border-radius: 16px;
            padding: 12px; display: flex; flex-direction: column; gap: 9px;
            overflow-wrap: anywhere; word-break: break-word;
        }
        .feature-header {
            display: flex; align-items: center; justify-content: space-between;
            font-size: 13px; font-weight: 700; color: #a8c7fa;
        }
        .feature-card input, .feature-card textarea, .feature-card select {
            width: 100%; background: #1e1f20; border: 1px solid #3c4043;
            border-radius: 10px; color: #e3e3e3; padding: 8px 10px;
            font-size: 13px; font-family: inherit; outline: none;
        }
        .feature-card textarea { resize: none; height: 74px; }
        .studio-row { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
        .studio-label { font-size: 11.5px; color: #9aa0a6; font-weight: 600; }

        .center-stage {
            flex: 1; height: 100vh; display: flex; flex-direction: column;
            min-width: 0; overflow: hidden; background: #131314;
        }
        .workspace-area.map-mode .center-stage { flex: 0 0 380px; width: 380px; max-width: 380px; }
        .top-bar {
            display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
            gap: 8px; padding: 9px 16px; border-bottom: 1px solid #222426; flex-shrink: 0;
        }
        .status-pills { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
        .pill {
            background: #1e1f20; border: 1px solid #2d2f31; color: #c4c7c5;
            padding: 4px 10px; border-radius: 16px; font-size: 11px; font-weight: 600;
        }
        .thinking-pill { cursor: pointer; border-color: #4c8df6; color: #a8c7fa; }
        .thinking-pill.active { background: #1b2f4b; color: #d3e3fd; border-color: #7cacf8; }
        .cloud-pill { border-color: #34a853; color: #81c995; }

        .chat-stream-wrap {
            flex: 1; min-height: 0; width: 100%; overflow-y: auto; overflow-x: hidden;
            padding: 16px; display: flex; flex-direction: column; align-items: center; scroll-behavior: smooth;
        }
        #log { width: 100%; max-width: 800px; display: flex; flex-direction: column; gap: 12px; }
        .log-msg {
            padding: 11px 15px; border-radius: 16px; line-height: 1.52;
            font-size: 14px; word-break: break-word; display: block;
        }
        .user-msg { background: #282a2c; color: #f0f4f9; align-self: flex-end; max-width: 84%; }
        .ai-msg {
            background: #1e1f20; color: #e3e3e3; border: 1px solid #2d2f31;
            align-self: flex-start; max-width: 92%; white-space: pre-line;
        }
        .msg-media {
            margin-top: 8px; max-width: 100%; max-height: 300px; border-radius: 12px;
            border: 1px solid #3c4043; display: block;
        }
        .msg-copy-btn {
            margin-top: 8px; background: #282a2c; color: #a8c7fa; border: 1px solid #3c4043;
            border-radius: 10px; padding: 3px 9px; font-size: 11px; font-weight: 600; cursor: pointer; display: inline-block;
        }
        .msg-copy-btn:hover { background: #333537; }
        .ai-msg a, .user-msg a { color: #8ab4f8; text-decoration: underline; word-break: break-all; }

        .composer-wrap {
            width: 100%; flex-shrink: 0; display: flex; flex-direction: column; align-items: center;
            padding: 10px 14px 12px; gap: 6px; border-top: 1px solid #222426; background: #131314;
        }
        .prompt-box {
            width: 100%; max-width: 800px; background: #1e1f20; border: 1px solid #3c4043;
            border-radius: 26px; padding: 7px 12px; display: flex; align-items: center; gap: 6px;
        }
        .prompt-box input {
            flex: 1; min-width: 0; background: transparent; border: none;
            color: #f0f4f9; font-size: 14.5px; outline: none;
        }
        .btn-accent {
            background: #a8c7fa; color: #062e6f; border: none; border-radius: 18px;
            padding: 7px 13px; font-size: 12px; font-weight: 700; cursor: pointer; white-space: nowrap;
        }
        .btn-accent:hover { background: #c2e7ff; }
        .btn-ghost {
            background: #282a2c; color: #e3e3e3; border: 1px solid #3c4043;
            border-radius: 18px; padding: 6px 11px; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap;
        }
        .btn-ghost:hover { background: #333537; }
        .btn-danger {
            background: #5c1f24; color: #f8b4b4; border: 1px solid #8c2d35;
            border-radius: 18px; padding: 6px 11px; font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap;
        }
        #mic-btn.listening { background: #7f1d1d; border-color: #ef4444; color: #fecaca; }
        .media-preview {
            min-height: 165px; max-height: 240px; background: #0b0c0d;
            border: 1px dashed #3c4043; border-radius: 12px;
            display: flex; align-items: center; justify-content: center;
            text-align: center; color: #9aa0a6; font-size: 12px; overflow: hidden;
        }
        .devices-box {
            background: #0b0c0d; border: 1px solid #2d2f31; border-radius: 10px;
            padding: 8px; font-size: 11.5px; max-height: 110px; overflow-y: auto; color: #c4c7c5;
        }
        .device-row { padding: 4px 0; border-bottom: 1px dashed #222426; }
        .guard-backdrop {
            position: fixed; inset: 0; background: rgba(0, 0, 0, 0.78);
            display: none; align-items: center; justify-content: center; padding: 14px; z-index: 999;
        }
        .guard-backdrop.open { display: flex; }
        .guard-modal {
            width: 100%; max-width: 440px; background: #1e1f20; border: 1px solid #3c4043;
            border-radius: 20px; padding: 16px; display: flex; flex-direction: column; gap: 10px;
        }
        .guard-modal video, .guard-modal img {
            width: 100%; max-height: 190px; object-fit: cover; border-radius: 12px; background: #0b0c0d; border: 1px solid #2d2f31;
        }
        .guard-modal input {
            width: 100%; background: #131314; border: 1px solid #3c4043; border-radius: 10px;
            color: #f0f4f9; padding: 8px 10px; font-size: 13px;
        }
        .guard-actions { display: flex; flex-wrap: wrap; gap: 6px; }
        @media (max-width: 900px) {
            .left-rail { width: 64px; }
            .left-rail .hide-when-collapsed { display: none !important; }
            .workspace-area.map-mode { flex-direction: column; }
            .workspace-area.map-mode .map-primary-panel { flex: 1.2; width: 100%; }
            .workspace-area.map-mode .center-stage { flex: 1; width: 100%; max-width: 100%; }
        }
    </style>
</head>
<body>
    <div class="gemini-shell">
        <aside class="left-rail" id="leftRail">
            <div class="rail-top">
                <div class="brand-pill">
                    <div class="brand-mark"><img src="/favicon.jpg?v=3" alt="AeRo Logo" onerror="this.style.display='none'"></div>
                    <div class="hide-when-collapsed">
                        <div class="brand-title">Aero Ai</div>
                    </div>
                </div>
                <button type="button" class="icon-toggle-btn" title="Toggle Sidebar" onclick="toggleSidebar()">☰</button>
            </div>

            <nav class="nav-menu">
                <button type="button" class="nav-item active" id="nav-chat" onclick="activateFeature('chat')">
                    <span class="nav-icon">✏️</span>
                    <span class="hide-when-collapsed">New chat</span>
                </button>
                <button type="button" class="nav-item" id="nav-map" onclick="activateFeature('map')">
                    <span class="nav-icon">🌍</span>
                    <span class="hide-when-collapsed">3D Map</span>
                </button>
                <button type="button" class="nav-item" id="nav-image" onclick="activateFeature('image')">
                    <span class="nav-icon">🎨</span>
                    <span class="hide-when-collapsed">Pic Generate & Edit</span>
                </button>
                <button type="button" class="nav-item" id="nav-video" onclick="activateFeature('video')">
                    <span class="nav-icon">🎬</span>
                    <span class="hide-when-collapsed">Video Gen & Edit</span>
                </button>
                <button type="button" class="nav-item" id="nav-sms" onclick="activateFeature('sms')">
                    <span class="nav-icon">💬</span>
                    <span class="hide-when-collapsed">Phone SMS Send</span>
                </button>
                <button type="button" class="nav-item" id="nav-tools" onclick="activateFeature('tools')">
                    <span class="nav-icon">🔍</span>
                    <span class="hide-when-collapsed">Media & SIM Check</span>
                </button>
                <button type="button" class="nav-item" id="nav-connectors" onclick="activateFeature('connectors')">
                    <span class="nav-icon">🔌</span>
                    <span class="hide-when-collapsed">Social Connectors</span>
                </button>
                <button type="button" class="nav-item" id="nav-team" onclick="activateFeature('team')">
                    <span class="nav-icon">🚀</span>
                    <span class="hide-when-collapsed">Cloud Editing Team</span>
                </button>
                <button type="button" class="nav-item" id="nav-otp" onclick="openLaptopGuard()">
                    <span class="nav-icon">🛡️</span>
                    <span class="hide-when-collapsed">Laptop OTP</span>
                </button>
            </nav>

            <div class="section-label hide-when-collapsed">RECENT CHATS</div>
            <div class="history-list hide-when-collapsed" id="history-list"></div>
            <button type="button" class="btn-danger hide-when-collapsed" onclick="clearAllSessions()">Clear history</button>
        </aside>

        <div class="workspace-area" id="workspaceArea">
            <!-- Real 3D Map Panel -->
            <section class="map-primary-panel" id="mapPrimaryPanel">
                <div class="map-toolbar">
                    <div class="map-search-group">
                        <input type="text" id="mapSearchInput" placeholder="Search bazaar, railway station, bus stand, upazila..." onkeydown="if(event.key==='Enter'){event.preventDefault(); searchOn3DMap();}">
                        <button type="button" class="btn-accent" onclick="searchOn3DMap()">Search</button>
                    </div>
                    <div style="display:flex; gap:6px; flex-wrap:wrap;">
                        <button type="button" class="btn-accent" onclick="locateExactGPS()">📍 My Exact GPS</button>
                        <button type="button" class="btn-ghost" onclick="close3DMapMode()">✕ Close Map</button>
                    </div>
                </div>
                <div class="map-frame-wrap" id="mapFrameWrap">
                    <iframe id="main3DMapIframe" src="/show_map?lat=25.9255&lon=88.7495&zoom=16&label=Khansama%20Upazila"></iframe>
                </div>
            </section>

            <!-- Studio & Feature Drawer -->
            <section class="feature-panel" id="featureDrawer">

                <!-- 5. Social & Custom Connectors (Instagram, Facebook, YouTube, Custom MCP) -->
                <div class="feature-card" id="connectorsFeatureCard" style="display:none;">
                    <div class="feature-header">
                        <span>🔌 Social & Custom Connectors</span>
                        <button type="button" class="btn-ghost" style="padding:3px 8px;" onclick="closeFeatureDrawer()">✕</button>
                    </div>
                    <div class="studio-label">Instagram, Facebook ও YouTube প্রোফাইল কানেক্ট করো (Brand & Niche সহ):</div>
                    <select id="connPlatformSelect" onchange="syncConnectorFormFromState()">
                        <option value="instagram">📸 Instagram (Reels & Posts)</option>
                        <option value="facebook">📘 Facebook (Page, Reels & Posts)</option>
                        <option value="youtube">▶️ YouTube (Shorts & Videos)</option>
                    </select>
                    <input type="text" id="connHandleInput" placeholder="Channel / Page / @username (e.g. @omar_tech)">
                    <input type="text" id="connNicheInput" placeholder="Niche / Topic (e.g. AI, Coding, Science, Lifestyle)">
                    <div class="studio-row">
                        <span class="studio-label">Brand Color:</span>
                        <input type="color" id="connBrandColor" value="#4c8df6" style="width:48px; height:32px; padding:2px;">
                        <button type="button" class="btn-accent" onclick="connectSocialPlatform()">✅ Connect & Allow</button>
                        <button type="button" class="btn-ghost" onclick="disconnectSocialPlatform()">Disconnect</button>
                    </div>
                    <div id="connectedBadgesBox" class="devices-box">No social platform connected yet.</div>

                    <hr style="border:0; border-top:1px solid #2d2f31; width:100%; margin:4px 0;">
                    <div class="studio-label">+ Add Custom Connector (Auto / MCP URL):</div>
                    <input type="text" id="customConnName" placeholder="Connector Name (e.g. Auto / MCP)">
                    <input type="text" id="customConnUrl" placeholder="Remote MCP / Webhook URL (optional)">
                    <button type="button" class="btn-ghost" onclick="addCustomConnector()">+ Add Custom Connector</button>
                </div>

                <!-- 6. Cloud Editing Team & 7-Day Auto-Post Pipeline -->
                <div class="feature-card" id="teamFeatureCard" style="display:none;">
                    <div class="feature-header">
                        <span>🚀 Cloud Editing Team (7-Day & Auto-Post)</span>
                        <button type="button" class="btn-ghost" style="padding:3px 8px;" onclick="closeFeatureDrawer()">✕</button>
                    </div>
                    <div class="studio-label">ওমর, আগে কোন টাইপ/থিম নিয়ে AI ভিডিও বানাবে তা নির্বাচন করো:</div>
                    <select id="teamPlatformSelect" onchange="syncTeamFromConnector()">
                        <option value="instagram">📸 Instagram Reels & Auto-Post</option>
                        <option value="facebook">📘 Facebook Reels & Auto-Post</option>
                        <option value="youtube">▶️ YouTube Shorts & Auto-Post</option>
                    </select>
                    <select id="teamVideoTypeSelect" onchange="handleVideoTypeChange()">
                        <option value="">-- কোন টাইপ নিয়ে AI ভিডিও বানাবে? --</option>
                        <option value="AI Tech & Futuristic Visuals">🤖 AI Tech & Futuristic Visuals</option>
                        <option value="Cybersecurity & Coding Tips">🛡️ Cybersecurity & Coding Tips</option>
                        <option value="Science, Space & Nature">🌌 Science, Space & Nature</option>
                        <option value="Storytelling & Motivation">🎬 Storytelling & Motivation</option>
                        <option value="custom">✍️ কাস্টম টাইপ লিখব...</option>
                    </select>
                    <input type="text" id="teamCustomVideoType" placeholder="নিজের পছন্দমতো AI ভিডিওর টাইপ লিখো (যেমন: 3D Sci-Fi, Bangla Tech Story)..." onchange="handleVideoTypeChange()">
                    <textarea id="teamMegaPrompt" placeholder="অতিরিক্ত নির্দেশনা বা মেগা প্রম্পট (ঐচ্ছিক—AI কোটা কম থাকলেও স্ট্রাকচার ও লোকাল প্রম্পট তৈরি হবে)..."></textarea>
                    <div class="studio-row">
                        <button type="button" class="btn-accent" id="runTeamPlanBtn" onclick="generateCloudTeamPlan()">⚡ Generate 7-Day Content</button>
                        <button type="button" class="btn-ghost" onclick="openTeamVisualStudio()">🎨 Make Thumbnail/Pic</button>
                    </div>
                    <div class="studio-row" style="justify-content:space-between; background:#1e1f20; padding:7px 10px; border-radius:10px;">
                        <span style="font-size:12px; color:#e3e3e3;">⏰ Auto-Post System</span>
                        <div style="display:flex; gap:6px; align-items:center;">
                            <input type="time" id="teamScheduleTime" value="19:00" style="width:92px; padding:4px 6px;">
                            <button type="button" class="btn-accent" id="teamAutoPostBtn" onclick="toggleTeamAutoPost()">Enable</button>
                        </div>
                    </div>
                    <div id="teamWeekGrid" class="devices-box" style="max-height:185px;">ওমর, কোন টাইপ নিয়ে AI ভিডিও বানাবে তা সিলেক্ট করে 'Generate 7-Day Content' চাপো।</div>
                </div>

                <!-- 1. Gemini Image Generate & Edit Studio -->
                <div class="feature-card" id="imageStudioCard" style="display:none;">
                    <div class="feature-header">
                        <span>🎨 Gemini Pic Generate & Edit</span>
                        <button type="button" class="btn-ghost" style="padding:3px 8px;" onclick="closeFeatureDrawer()">✕</button>
                    </div>
                    <div class="studio-label">১) ছবি এডিট করতে চাইলে নিচ থেকে ছবি আপলোড করো (নতুন ছবির জন্য খালি রাখো):</div>
                    <div class="studio-row">
                        <input type="file" id="imageStudioFile" accept="image/*" style="display:none;" onchange="uploadImageForStudio(this)">
                        <button type="button" class="btn-ghost" onclick="document.getElementById('imageStudioFile').click()">📁 Upload Pic to Edit</button>
                        <button type="button" class="btn-ghost" onclick="clearStudioSourceImage()">Clear Ref</button>
                    </div>
                    <div id="imageStudioRefLabel" style="font-size:11.5px; color:#81c995;">Mode: New Pic Generate (Text-to-Image)</div>
                    <textarea id="imageStudioPrompt" placeholder="যেমন: 'A futuristic 3D hologram laptop in Rangpur at night' অথবা আপলোড করা ছবিতে 'Change background to sunset beach'..."></textarea>
                    <div class="studio-row">
                        <button type="button" class="btn-accent" id="runImageStudioBtn" onclick="runGeminiImageStudio()">✨ Generate / Edit Pic</button>
                        <a id="downloadStudioImgLink" href="#" download="aero_image.png" class="btn-ghost" style="display:none; text-decoration:none;">⬇️ Download</a>
                    </div>
                    <div class="media-preview" id="imageStudioPreview">Generated / Edited image will appear here</div>
                </div>

                <!-- 2. Video Generation & Video Editor Studio -->
                <div class="feature-card" id="videoStudioCard" style="display:none;">
                    <div class="feature-header">
                        <span>🎬 Veo Video Gen & Browser Video Editor</span>
                        <button type="button" class="btn-ghost" style="padding:3px 8px;" onclick="closeFeatureDrawer()">✕</button>
                    </div>

                    <div class="studio-label">A. AI Video Generation (Prompt / Reference Image):</div>
                    <textarea id="videoGenPrompt" placeholder="ভিডিওর বর্ণনা লিখো (যেমন: 'Drone view of a green village river in Bangladesh at sunrise')..."></textarea>
                    <div class="studio-row">
                        <button type="button" class="btn-accent" id="runVideoGenBtn" onclick="runCloudVideoGenerate()">🎥 Generate AI Video</button>
                    </div>

                    <hr style="border:0; border-top:1px solid #2d2f31; width:100%; margin:4px 0;">

                    <div class="studio-label">B. Video Editor (কনফার্মেশন নিয়ে Instagram / Facebook / YouTube-এর জন্য এডিট):</div>
                    <select id="aeroEditPlatform">
                        <option value="instagram">📸 Instagram</option>
                        <option value="facebook">📘 Facebook</option>
                        <option value="youtube">▶️ YouTube</option>
                    </select>
                    <div id="aeroVideoConfirmBox" class="devices-box" style="display:none; border-color:#f6ad55; color:#f6ad55;"></div>
                    <div class="studio-row">
                        <input type="file" id="videoEditorFileInput" accept="video/*" style="display:none;" onchange="loadVideoIntoEditor(this)">
                        <button type="button" class="btn-ghost" onclick="document.getElementById('videoEditorFileInput').click()">📂 Load Video to Edit</button>
                    </div>
                    <video id="videoEditorPlayer" controls playsinline style="width:100%; max-height:190px; border-radius:10px; background:#000; display:none;"></video>
                    <div class="studio-row">
                        <input type="number" id="vidTrimStart" min="0" step="0.5" value="0" placeholder="Start (s)" style="width:48%;">
                        <input type="number" id="vidTrimEnd" min="0" step="0.5" value="0" placeholder="End (s, 0=full)" style="width:48%;">
                    </div>
                    <div class="studio-row">
                        <select id="vidFilterSelect" style="width:48%;" onchange="previewVideoEditorStyle()">
                            <option value="none">Filter: Normal</option>
                            <option value="contrast(1.25) saturate(1.3)">Vivid HD</option>
                            <option value="grayscale(1)">Black & White</option>
                            <option value="sepia(0.75)">Cinematic Warm</option>
                            <option value="brightness(1.18) contrast(1.1)">Bright</option>
                        </select>
                        <select id="vidSpeedSelect" style="width:48%;" onchange="previewVideoEditorStyle()">
                            <option value="1">Speed: 1.0x</option>
                            <option value="0.5">Slow-Mo: 0.5x</option>
                            <option value="1.5">Fast: 1.5x</option>
                            <option value="2">2.0x</option>
                        </select>
                    </div>
                    <input type="text" id="vidOverlayText" placeholder="Video Title / Watermark text (optional)">
                    <div class="studio-row">
                        <button type="button" class="btn-accent" id="exportEditedVideoBtn" onclick="exportEditedVideo()">🎞️ Render & Export Video</button>
                        <a id="downloadEditedVideoLink" href="#" download="aero_edited_video.webm" class="btn-ghost" style="display:none; text-decoration:none;">⬇️ Save Video</a>
                    </div>
                    <div id="videoStudioStatus" style="font-size:11.5px; color:#9aa0a6;">Ready for AI generation or local video editing.</div>
                </div>

                <!-- 3. Phone SMS Panel -->
                <div class="feature-card" id="smsFeatureCard" style="display:none;">
                    <div class="feature-header">
                        <span>📱 Direct Phone SMS Send</span>
                        <button type="button" class="btn-ghost" style="padding:3px 8px;" onclick="closeFeatureDrawer()">✕</button>
                    </div>
                    <input type="text" id="smsPhoneInput" placeholder="Phone number (e.g. 017xxxxxxxx)">
                    <textarea id="smsMessageInput" placeholder="Write SMS message here..."></textarea>
                    <button type="button" class="btn-accent" onclick="sendDirectSMS()">Send SMS Now</button>
                    <div id="smsStatusText" style="font-size:11.5px; color:#9aa0a6;">Gateway: Ready</div>
                </div>

                <!-- 4. Media & SIM OSINT Panel -->
                <div class="feature-card" id="toolsFeatureCard" style="display:none;">
                    <div class="feature-header">
                        <span>🔍 Accurate Media & SIM Check</span>
                        <button type="button" class="btn-ghost" style="padding:3px 8px;" onclick="closeFeatureDrawer()">✕</button>
                    </div>
                    <div style="display:flex; gap:6px;">
                        <input type="text" id="targetInput" placeholder="017xxxxxxxx or @username">
                        <button type="button" class="btn-accent" onclick="runOSINTScan()">Check SIM</button>
                    </div>
                    <div class="media-preview" id="media-output">Upload photo/video using 📎 Media button below</div>
                    <button type="button" class="btn-ghost" id="socialCheckBtn" onclick="checkUploadedMediaSocial()" style="display:none;">🔍 Analyze Uploaded Photo</button>
                    <div class="feature-header" style="margin-top:4px;"><span>📡 Connected GPS Devices</span></div>
                    <div class="devices-box" id="device-list">Waiting for exact GPS lock...</div>
                </div>
            </section>

            <!-- Main Chat Stage -->
            <main class="center-stage">
                <header class="top-bar">
                    <span class="pill" id="mode-badge">DESKTOP</span>
                    <div class="status-pills">
                        <span class="pill cloud-pill" id="cloud-sync-badge">☁️ CLOUD SYNC: ON</span>
                        <button type="button" class="pill thinking-pill active" id="thinking-toggle-btn" onclick="toggleHighThinking()">🧠 Thinking: HIGH</button>
                        <span class="pill" id="date-box">-- --- ----</span>
                        <span class="pill" id="time-box">--:--:--</span>
                    </div>
                </header>

                <section class="chat-stream-wrap" id="chatStreamWrap">
                    <div id="log"></div>
                </section>

                <footer class="composer-wrap">
                    <form class="prompt-box" id="chat-form" onsubmit="event.preventDefault(); sendCommand();">
                        <input type="file" id="mediaFileInput" accept="image/*,video/*" style="display:none;" onchange="uploadMediaFile(this)">
                        <button type="button" class="btn-ghost" title="Upload Media" onclick="document.getElementById('mediaFileInput').click()">📎</button>
                        <input type="text" id="cmd" placeholder="Ask Aero Ai anything..." autocomplete="off">
                        <button type="button" class="btn-ghost" id="mic-btn" title="Voice Input" onclick="toggleVoice()">🎙️</button>
                        <button type="submit" id="send-btn" class="btn-accent">Send</button>
                    </form>
                </footer>
            </main>
        </div>
    </div>

    <!-- Laptop OTP Security Modal -->
    <div class="guard-backdrop" id="laptopGuardModal">
        <div class="guard-modal">
            <div class="feature-header">
                <span>🛡️ LAPTOP CONTROL SECURITY: FRONT CAM + VOICE + OTP</span>
            </div>
            <div style="font-size:12px; color:#c4c7c5;">1) Front camera check -> 2) Voice passphrase -> 3) OTP verification</div>

            <video id="guardVideo" autoplay playsinline muted></video>
            <img id="guardSnapshot" alt="Front camera check" style="display:none;">

            <div class="guard-actions">
                <button type="button" class="btn-ghost" onclick="startFrontCam()">📸 Open Front Cam</button>
                <button type="button" class="btn-ghost" onclick="captureFrontCam()">✅ Capture Face</button>
                <button type="button" class="btn-ghost" onclick="verifyVoicePassphrase()">🗣️ Check Voice</button>
            </div>

            <input type="text" id="guardVoiceInput" placeholder="Say or type your voice code...">

            <div class="guard-actions">
                <button type="button" class="btn-accent" onclick="requestLaptopOTP()">🔑 Send OTP</button>
            </div>

            <input type="text" id="guardOtpInput" maxlength="6" placeholder="Enter 6-digit OTP">

            <div class="guard-actions">
                <button type="button" class="btn-accent" onclick="submitLaptopOTP()">🔓 Unlock Laptop</button>
                <button type="button" class="btn-danger" onclick="closeLaptopGuard()">Close</button>
            </div>
            <div id="guardStatusText" style="font-size:12px; color:#a8c7fa;">Status: Locked</div>
        </div>
    </div>

    <script>
        function toggleSidebar() {
            document.getElementById("leftRail").classList.toggle("collapsed");
        }

        function setActiveNav(id) {
            document.querySelectorAll(".nav-item").forEach(el => el.classList.remove("active"));
            const target = document.getElementById(id);
            if (target) target.classList.add("active");
        }

        function open3DMapMode(mapUrl = "") {
            const ws = document.getElementById("workspaceArea");
            ws.classList.add("map-mode");
            closeFeatureDrawer(false);
            setActiveNav("nav-map");
            const iframe = document.getElementById("main3DMapIframe");
            if (iframe && mapUrl) {
                iframe.src = mapUrl;
            }
        }

        function close3DMapMode() {
            document.getElementById("workspaceArea").classList.remove("map-mode");
            setActiveNav("nav-chat");
        }

        function closeFeatureDrawer(resetNav = true) {
            document.getElementById("featureDrawer").classList.remove("open");
            ["imageStudioCard", "videoStudioCard", "smsFeatureCard", "toolsFeatureCard", "connectorsFeatureCard", "teamFeatureCard"].forEach(id => {
                const el = document.getElementById(id);
                if (el) el.style.display = "none";
            });
            if (resetNav && !document.getElementById("workspaceArea").classList.contains("map-mode")) {
                setActiveNav("nav-chat");
            }
        }

        function activateFeature(feature) {
            if (feature === "chat") {
                close3DMapMode();
                closeFeatureDrawer(false);
                startNewChatSession();
                setActiveNav("nav-chat");
                return;
            }
            if (feature === "map") {
                open3DMapMode();
                locateExactGPS();
                return;
            }
            close3DMapMode();
            closeFeatureDrawer(false);
            document.getElementById("featureDrawer").classList.add("open");
            if (feature === "image") {
                document.getElementById("imageStudioCard").style.display = "flex";
                setActiveNav("nav-image");
            } else if (feature === "video") {
                document.getElementById("videoStudioCard").style.display = "flex";
                setActiveNav("nav-video");
            } else if (feature === "sms") {
                document.getElementById("smsFeatureCard").style.display = "flex";
                setActiveNav("nav-sms");
            } else if (feature === "tools") {
                document.getElementById("toolsFeatureCard").style.display = "flex";
                setActiveNav("nav-tools");
            } else if (feature === "connectors") {
                document.getElementById("connectorsFeatureCard").style.display = "flex";
                setActiveNav("nav-connectors");
                loadConnectorsState();
            } else if (feature === "team") {
                document.getElementById("teamFeatureCard").style.display = "flex";
                setActiveNav("nav-team");
                loadConnectorsState();
            }
        }

        function copyChatMessage(index, btnEl) {
            const sess = getActiveSession();
            const msg = sess && sess.messages && sess.messages[index];
            if (!msg) return;
            const rawText = String(msg.text || "");
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(rawText).then(() => {
                    if (btnEl) {
                        const prev = btnEl.innerText;
                        btnEl.innerText = "✅ Copied";
                        setTimeout(() => { btnEl.innerText = prev; }, 1200);
                    }
                }).catch(() => {});
            }
        }

        function escapeHtml(value) {
            return String(value ?? "").replace(/[&<>"']/g, ch => ({
                "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
            }[ch]));
        }

        function linkifyEscapedText(text) {
            const escaped = escapeHtml(text ?? "");
            return escaped.replace(
                /(https?:\/\/[^\s<]+)/gi,
                url => `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`
            );
        }

        let highThinkingEnabled = true;
        function toggleHighThinking() {
            highThinkingEnabled = !highThinkingEnabled;
            const btn = document.getElementById("thinking-toggle-btn");
            if (btn) {
                btn.innerText = highThinkingEnabled ? "🧠 Thinking: HIGH" : "⚡ Thinking: NORMAL";
                btn.classList.toggle("active", highThinkingEnabled);
            }
        }

        const isPhoneClient = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent) || window.innerWidth <= 768;
        document.getElementById("mode-badge").innerText = isPhoneClient ? "PHONE" : "DESKTOP";

        let currentDeviceId = localStorage.getItem("aero_device_id");
        if (!currentDeviceId) {
            currentDeviceId = (isPhoneClient ? "Phone-" : "PC-") + Math.random().toString(36).substring(2, 8).toUpperCase();
            localStorage.setItem("aero_device_id", currentDeviceId);
        }

        function updateDateTime() {
            const now = new Date();
            const dEl = document.getElementById("date-box");
            const tEl = document.getElementById("time-box");
            if (dEl) dEl.innerText = now.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }).toUpperCase();
            if (tEl) tEl.innerText = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
        }
        setInterval(updateDateTime, 1000);
        updateDateTime();

        const SESSIONS_STORAGE_KEY = "aero_gemini_sessions_v3";
        let chatSessions = [];
        let activeSessionId = "";
        let lastUploadedMediaFile = "";

        function createDefaultSession(title = "Aero Ai Chat") {
            return {
                id: "sess_" + Date.now() + "_" + Math.random().toString(36).substring(2, 6),
                title: title,
                updatedAt: Date.now(),
                messages: []
            };
        }

        function syncSessionsToCloud() {
            fetch("/cloud/sync_state", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    device_id: currentDeviceId,
                    activeSessionId: activeSessionId,
                    sessions: chatSessions.slice(0, 15)
                })
            })
            .then(r => {
                const badge = document.getElementById("cloud-sync-badge");
                if (badge) badge.innerText = r.ok ? "☁️ CLOUD SYNC: ON" : "☁️ CLOUD: LOCAL";
            })
            .catch(() => {});
        }

        function persistSessions() {
            try {
                localStorage.setItem(SESSIONS_STORAGE_KEY, JSON.stringify({
                    activeSessionId: activeSessionId,
                    sessions: chatSessions
                }));
            } catch (_) {}
            syncSessionsToCloud();
        }

        function loadSessions() {
            try {
                const raw = localStorage.getItem(SESSIONS_STORAGE_KEY);
                if (raw) {
                    const parsed = JSON.parse(raw);
                    if (Array.isArray(parsed.sessions) && parsed.sessions.length > 0) {
                        chatSessions = parsed.sessions;
                        activeSessionId = parsed.activeSessionId || chatSessions[0].id;
                        if (!chatSessions.some(s => s.id === activeSessionId)) {
                            activeSessionId = chatSessions[0].id;
                        }
                        return;
                    }
                }
            } catch (_) {}
            const initial = createDefaultSession("Aero Ai Chat");
            chatSessions = [initial];
            activeSessionId = initial.id;
            persistSessions();
        }

        function getActiveSession() {
            let sess = chatSessions.find(s => s.id === activeSessionId);
            if (!sess) {
                sess = chatSessions[0] || createDefaultSession("Aero Ai Chat");
                if (!chatSessions.length) chatSessions.push(sess);
                activeSessionId = sess.id;
            }
            return sess;
        }

        function renderActiveThread() {
            const sess = getActiveSession();
            const log = document.getElementById("log");
            const streamWrap = document.getElementById("chatStreamWrap");
            if (!log) return;
            log.innerHTML = sess.messages.map((m, idx) => {
                const cls = m.role === "user" ? "log-msg user-msg" : "log-msg ai-msg";
                const styleAttr = m.color ? ` style="color:${escapeHtml(m.color)};"` : "";
                let mediaHtml = "";
                if (m.imageUrl) {
                    mediaHtml = `<img src="${escapeHtml(m.imageUrl)}" class="msg-media" alt="Generated image">`;
                } else if (m.videoUrl) {
                    mediaHtml = `<video src="${escapeHtml(m.videoUrl)}" class="msg-media" controls playsinline></video>`;
                }
                const copyBtn = m.role === "ai"
                    ? `<div><button type="button" class="msg-copy-btn" onclick="copyChatMessage(${idx}, this)">📋 Copy</button></div>`
                    : "";
                return `<div class="${cls}"${styleAttr}>${linkifyEscapedText(m.text)}${mediaHtml}${copyBtn}</div>`;
            }).join("");
            if (streamWrap) {
                streamWrap.scrollTop = streamWrap.scrollHeight;
            }
        }

        function appendMessageToThread(role, text, color = "", extra = {}) {
            const sess = getActiveSession();
            sess.messages.push({
                role: role,
                text: String(text ?? ""),
                color: color,
                imageUrl: extra.imageUrl || "",
                videoUrl: extra.videoUrl || ""
            });
            sess.updatedAt = Date.now();
            if (role === "user" && (sess.title === "Aero Ai Chat" || sess.title === "New Chat" || sess.title === "AeRo Chat Thread")) {
                sess.title = String(text).trim().slice(0, 32) || "Aero Ai Chat";
            }
            persistSessions();
            renderActiveThread();
            renderSessionsList();
        }

        function renderSessionsList() {
            const listEl = document.getElementById("history-list");
            if (!listEl) return;
            if (!chatSessions.length) {
                listEl.innerHTML = `<div style="font-size:12px; color:#9aa0a6; padding:6px;">No saved chats</div>`;
                return;
            }
            listEl.innerHTML = chatSessions.map(s => {
                const activeCls = s.id === activeSessionId ? "history-item active-session" : "history-item";
                return `
                    <div class="${activeCls}">
                        <span class="history-text" onclick="switchChatSession('${escapeHtml(s.id)}')">${escapeHtml(s.title)}</span>
                        <button type="button" class="delete-btn" onclick="deleteChatSession(event, '${escapeHtml(s.id)}')">🗑️</button>
                    </div>
                `;
            }).join("");
        }

        function switchChatSession(sessionId) {
            if (!chatSessions.some(s => s.id === sessionId)) return;
            activeSessionId = sessionId;
            persistSessions();
            renderActiveThread();
            renderSessionsList();
        }

        function deleteChatSession(event, sessionId) {
            event.stopPropagation();
            chatSessions = chatSessions.filter(s => s.id !== sessionId);
            if (!chatSessions.length) {
                const fresh = createDefaultSession("Aero Ai Chat");
                chatSessions = [fresh];
                activeSessionId = fresh.id;
            } else if (activeSessionId === sessionId) {
                activeSessionId = chatSessions[0].id;
            }
            persistSessions();
            renderActiveThread();
            renderSessionsList();
        }

        function startNewChatSession() {
            const fresh = createDefaultSession("Aero Ai Chat");
            chatSessions.unshift(fresh);
            activeSessionId = fresh.id;
            persistSessions();
            renderActiveThread();
            renderSessionsList();
        }

        function clearAllSessions() {
            const fresh = createDefaultSession("Aero Ai Chat");
            chatSessions = [fresh];
            activeSessionId = fresh.id;
            persistSessions();
            renderActiveThread();
            renderSessionsList();
        }

        loadSessions();
        renderActiveThread();
        renderSessionsList();

        fetch("/cloud/sync_state")
            .then(r => r.json())
            .then(d => {
                if (d && Array.isArray(d.sessions) && d.sessions.length > 0 && chatSessions.length === 1 && chatSessions[0].messages.length === 0) {
                    chatSessions = d.sessions;
                    activeSessionId = d.activeSessionId || chatSessions[0].id;
                    renderActiveThread();
                    renderSessionsList();
                }
            })
            .catch(() => {});


        /* Social Connectors & Cloud Editing Team JS */
        let cachedConnectors = {};

        function renderConnectorsStatus(platforms, customList = []) {
            cachedConnectors = platforms || {};
            const box = document.getElementById("connectedBadgesBox");
            if (!box) return;
            const rows = [];
            ["instagram", "facebook", "youtube"].forEach(p => {
                const info = cachedConnectors[p] || {};
                const badge = info.connected ? `🟢 Connected (${escapeHtml(info.handle || "@omar")})` : "⚪ Not connected";
                const autoTxt = info.auto_post ? ` | ⏰ Auto-post: ${escapeHtml(info.schedule_time || "19:00")}` : "";
                rows.push(`<div class="device-row"><strong>${p.toUpperCase()}</strong>: ${badge}${autoTxt}<br><span style="color:#9aa0a6;">Niche: ${escapeHtml(info.niche || "Not set")}</span></div>`);
            });
            (customList || []).forEach(c => {
                rows.push(`<div class="device-row">🔌 <strong>${escapeHtml(c.name)}</strong>: 🟢 Connected</div>`);
            });
            box.innerHTML = rows.join("");
        }

        async function loadConnectorsState() {
            try {
                const res = await fetch("/api/connectors");
                const rawText = await res.text();
                let data = null;
                try {
                    data = JSON.parse(rawText);
                } catch (_) {
                    const cleanSnippet = rawText.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 180);
                    throw new Error(`সার্ভার JSON-এর বদলে HTML দিয়েছে (HTTP ${res.status}): ${cleanSnippet || "Server restarting / wake-up"}`);
                }
                if (data.status === "success") {
                    renderConnectorsStatus(data.platforms, data.custom);
                }
            } catch (_) {}
        }

        function syncConnectorFormFromState() {
            const plat = document.getElementById("connPlatformSelect").value;
            const info = cachedConnectors[plat] || {};
            document.getElementById("connHandleInput").value = info.handle || "";
            document.getElementById("connNicheInput").value = info.niche || "";
            if (info.brand_color) document.getElementById("connBrandColor").value = info.brand_color;
        }

        async function connectSocialPlatform() {
            const platform = document.getElementById("connPlatformSelect").value;
            const handle = document.getElementById("connHandleInput").value.trim() || "@omar";
            const niche = document.getElementById("connNicheInput").value.trim() || "Tech, AI & Education";
            const brand_color = document.getElementById("connBrandColor").value;
            const res = await fetch("/api/connectors", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "connect_platform", platform, handle, niche, brand_color })
            });
            const data = await res.json();
            if (data.status === "success") {
                renderConnectorsStatus(data.platforms, data.custom);
                appendMessageToThread("ai", `> 🔌 Connected to ${platform.toUpperCase()} (${handle}) | Niche: ${niche}`);
            }
        }

        async function disconnectSocialPlatform() {
            const platform = document.getElementById("connPlatformSelect").value;
            const res = await fetch("/api/connectors", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "disconnect_platform", platform })
            });
            const data = await res.json();
            if (data.status === "success") {
                renderConnectorsStatus(data.platforms, data.custom);
            }
        }

        async function addCustomConnector() {
            const name = document.getElementById("customConnName").value.trim();
            const url = document.getElementById("customConnUrl").value.trim();
            if (!name) return;
            const res = await fetch("/api/connectors", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "add_custom", name, url })
            });
            const data = await res.json();
            if (data.status === "success") {
                document.getElementById("customConnName").value = "";
                document.getElementById("customConnUrl").value = "";
                renderConnectorsStatus(data.platforms, data.custom);
                appendMessageToThread("ai", `> 🔌 Custom Connector '${name}' added & connected.`);
            }
        }

        function getSelectedVideoType() {
            const selVal = (document.getElementById("teamVideoTypeSelect")?.value || "").trim();
            const customVal = (document.getElementById("teamCustomVideoType")?.value || "").trim();
            if (customVal) return customVal;
            if (selVal && selVal !== "custom") return selVal;
            return "";
        }

        function syncTeamFromConnector() {
            const plat = document.getElementById("teamPlatformSelect").value;
            const info = cachedConnectors[plat] || {};
            const btn = document.getElementById("teamAutoPostBtn");
            if (btn) btn.innerText = info.auto_post ? "✅ Active" : "Enable";
            if (info.schedule_time) document.getElementById("teamScheduleTime").value = info.schedule_time;
            if (info.video_type) {
                document.getElementById("teamCustomVideoType").value = info.video_type;
            }
            const qList = info.auto_queue || [];
            if (qList.length) {
                const grid = document.getElementById("teamWeekGrid");
                grid.innerHTML = qList.map(q =>
                    `<div class="device-row"><strong style="color:#81c995;">⏰ ${escapeHtml(q.scheduled_for)}</strong> — ${escapeHtml(q.video_type || "AI Video")} (${escapeHtml(q.status)})</div>`
                ).join("");
            }
        }

        async function handleVideoTypeChange() {
            const plat = document.getElementById("teamPlatformSelect").value;
            const vtype = getSelectedVideoType();
            if (!vtype) return;
            await fetch("/api/connectors", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "set_video_type", platform: plat, video_type: vtype })
            });
            document.getElementById("teamWeekGrid").innerHTML =
                `<div class="device-row"><strong style="color:#a8c7fa;">নির্বাচিত AI ভিডিও টাইপ:</strong> ${escapeHtml(vtype)}<br>এখন 'Generate 7-Day Content' বাটনে চাপো।</div>`;
        }

        async function generateCloudTeamPlan() {
            const platform = document.getElementById("teamPlatformSelect").value;
            const video_type = getSelectedVideoType();
            const prompt = document.getElementById("teamMegaPrompt").value.trim();
            const btn = document.getElementById("runTeamPlanBtn");
            const grid = document.getElementById("teamWeekGrid");

            if (!video_type && !prompt) {
                const askMsg = "ওমর, আগে বলো তুমি কোন টাইপ নিয়ে AI ভিডিও বানাতে চাও (যেমন: AI Tech, Cybersecurity, Space/Science, Motivation অথবা কাস্টম কোনো টাইপ)?";
                grid.innerHTML = `<div class="device-row" style="color:#f6ad55;">${escapeHtml(askMsg)}</div>`;
                appendMessageToThread("ai", "> 🤖 Aero Ai: " + askMsg);
                return;
            }

            btn.disabled = true;
            btn.innerText = "⏳ Producing 7-Day Plan...";
            grid.innerText = "৭ দিনের কন্টেন্ট, স্ক্রিপ্ট, মোশন ও লোকাল প্রম্পট তৈরি হচ্ছে...";
            try {
                const res = await fetch("/api/connectors", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ action: "generate_plan", platform, prompt, video_type })
                });
                const data = await res.json();
                if (data.status === "success") {
                    renderConnectorsStatus(data.platforms, data.custom || []);
                    const cardsHtml = (data.days || []).map(d =>
                        `<div class="device-row"><strong style="color:#81c995;">[${escapeHtml(d.day)}] ${escapeHtml(d.title)}</strong><br>${escapeHtml(d.hook)}<br><span style="color:#a8c7fa;">Prompt: ${escapeHtml(d.local_prompt || d.status)}</span></div>`
                    ).join("");
                    grid.innerHTML = cardsHtml || "7-Day Plan Ready!";
                    appendMessageToThread("ai", `> 🚀 [${platform.toUpperCase()} 7-DAY PLAN — Type: ${video_type || "Custom"}]:\n\n` + data.plan_text);
                } else {
                    grid.innerText = data.message || "Could not generate plan.";
                }
            } catch (e) {
                grid.innerText = "Error: " + e;
            } finally {
                btn.disabled = false;
                btn.innerText = "⚡ Generate 7-Day Content";
            }
        }

        async function toggleTeamAutoPost() {
            const platform = document.getElementById("teamPlatformSelect").value;
            const schedule_time = document.getElementById("teamScheduleTime").value || "19:00";
            const vtype = getSelectedVideoType();
            const info = cachedConnectors[platform] || {};
            const nextState = !info.auto_post;
            if (nextState && vtype) {
                await fetch("/api/connectors", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ action: "set_video_type", platform, video_type: vtype })
                });
            }
            const res = await fetch("/api/connectors", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "toggle_autopost", platform, auto_post: nextState, schedule_time })
            });
            const data = await res.json();
            if (data.status === "success") {
                renderConnectorsStatus(data.platforms, data.custom || []);
                const btn = document.getElementById("teamAutoPostBtn");
                btn.innerText = nextState ? "✅ Active" : "Enable";
                appendMessageToThread("ai", `> ⏰ ${platform.toUpperCase()} Auto-Post ${nextState ? "চালু হয়েছে (" + schedule_time + ")" : "বন্ধ করা হয়েছে"}।`);
            }
        }

        function openTeamVisualStudio() {
            const platform = document.getElementById("teamPlatformSelect").value;
            const info = cachedConnectors[platform] || {};
            activateFeature("image");
            document.getElementById("imageStudioPrompt").value = `High-CTR ${platform.toUpperCase()} cover & thumbnail design for ${info.niche || "Tech & AI"} niche, brand color ${info.brand_color || "#4c8df6"}, bold modern typography`;
        }

        /* Image Studio Functions */
        let imageStudioSourceFilename = "";

        async function uploadImageForStudio(input) {
            const file = input.files && input.files[0];
            if (!file) return;
            const formData = new FormData();
            formData.append("file", file);
            document.getElementById("imageStudioRefLabel").innerText = "Uploading reference image...";
            try {
                const res = await fetch("/upload_media", { method: "POST", body: formData });
                const data = await res.json();
                if (data.status === "success" && data.type === "image") {
                    imageStudioSourceFilename = data.filename;
                    lastUploadedMediaFile = data.filename;
                    document.getElementById("imageStudioRefLabel").innerText = "Mode: Edit Pic (" + file.name + ")";
                    document.getElementById("imageStudioPreview").innerHTML = `<img src="${data.url}" style="width:100%; height:100%; object-fit:contain;">`;
                } else {
                    document.getElementById("imageStudioRefLabel").innerText = "Upload failed: " + (data.message || "Error");
                }
            } catch (e) {
                document.getElementById("imageStudioRefLabel").innerText = "Upload error: " + e;
            }
            input.value = "";
        }

        function clearStudioSourceImage() {
            imageStudioSourceFilename = "";
            document.getElementById("imageStudioRefLabel").innerText = "Mode: New Pic Generate (Text-to-Image)";
            document.getElementById("imageStudioPreview").innerText = "Generated / Edited image will appear here";
        }

        async function runGeminiImageStudio() {
            const prompt = document.getElementById("imageStudioPrompt").value.trim();
            const btn = document.getElementById("runImageStudioBtn");
            const preview = document.getElementById("imageStudioPreview");
            const dlLink = document.getElementById("downloadStudioImgLink");
            if (!prompt) {
                preview.innerText = "আগে ছবির প্রম্পট লিখো!";
                return;
            }
            btn.disabled = true;
            btn.innerText = "⏳ Processing...";
            preview.innerText = "Gemini Image Engine কাজ করছে...";
            try {
                const res = await fetch("/api/image_studio", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ prompt: prompt, source_filename: imageStudioSourceFilename })
                });
                const data = await res.json();
                if (data.status === "success" && data.url) {
                    preview.innerHTML = `<img src="${data.url}" style="width:100%; height:100%; object-fit:contain;">`;
                    dlLink.href = data.url;
                    dlLink.download = data.filename || "aero_image.png";
                    dlLink.style.display = "inline-block";
                    imageStudioSourceFilename = data.filename || imageStudioSourceFilename;
                    document.getElementById("imageStudioRefLabel").innerText = "Mode: Edit Pic (" + imageStudioSourceFilename + ")";
                    appendMessageToThread("ai", "> 🎨 " + data.message, "", { imageUrl: data.url });
                } else {
                    preview.innerText = data.message || "Image generation failed.";
                    appendMessageToThread("ai", "> ⚠️ " + (data.message || "Image studio error"), "#f6ad55");
                }
            } catch (e) {
                preview.innerText = "Network error: " + e;
            } finally {
                btn.disabled = false;
                btn.innerText = "✨ Generate / Edit Pic";
            }
        }

        /* Video Studio Functions */
        async function runCloudVideoGenerate() {
            const prompt = document.getElementById("videoGenPrompt").value.trim();
            const btn = document.getElementById("runVideoGenBtn");
            const statusEl = document.getElementById("videoStudioStatus");
            if (!prompt) {
                statusEl.innerText = "ভিডিও তৈরির জন্য প্রম্পট লিখো।";
                return;
            }
            btn.disabled = true;
            btn.innerText = "⏳ Generating...";
            statusEl.innerText = "Veo Video Engine ভিডিও তৈরি করছে (১-২ মিনিট সময় লাগতে পারে)...";
            try {
                const res = await fetch("/api/video_generate", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ prompt: prompt, ref_image: imageStudioSourceFilename })
                });
                const data = await res.json();
                if (data.status === "success" && data.url) {
                    statusEl.innerText = data.message;
                    const player = document.getElementById("videoEditorPlayer");
                    player.src = data.url;
                    player.style.display = "block";
                    appendMessageToThread("ai", "> 🎬 " + data.message, "", { videoUrl: data.url });
                } else {
                    statusEl.innerText = data.message || "Video generation unavailable.";
                    appendMessageToThread("ai", "> ⚠️ " + (data.message || "Video generation unavailable."), "#f6ad55");
                }
            } catch (e) {
                statusEl.innerText = "Video Gen error: " + e;
            } finally {
                btn.disabled = false;
                btn.innerText = "🎥 Generate AI Video";
            }
        }

        function loadVideoIntoEditor(input) {
            const file = input.files && input.files[0];
            if (!file) return;
            const url = URL.createObjectURL(file);
            const player = document.getElementById("videoEditorPlayer");
            player.src = url;
            player.style.display = "block";
            document.getElementById("videoStudioStatus").innerText = "Loaded: " + file.name + " — Ready to Trim/Filter/Export.";
            input.value = "";
        }

        function previewVideoEditorStyle() {
            const player = document.getElementById("videoEditorPlayer");
            const filterVal = document.getElementById("vidFilterSelect").value;
            const speedVal = parseFloat(document.getElementById("vidSpeedSelect").value || "1");
            player.style.filter = filterVal;
            player.playbackRate = speedVal;
        }

        let aeroVideoEditConfirmed = false;

        async function approveAeroVideoEdit(confirmId = "") {
            const plat = document.getElementById("aeroEditPlatform")?.value || "instagram";
            try {
                await fetch("/api/video_edit_confirm", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ action: "approve", confirm_id: confirmId, platform: plat, confirmed: true })
                });
            } catch (_) {}
            aeroVideoEditConfirmed = true;
            exportEditedVideo(true);
        }

        function cancelAeroVideoEdit() {
            aeroVideoEditConfirmed = false;
            const box = document.getElementById("aeroVideoConfirmBox");
            if (box) box.style.display = "none";
            document.getElementById("videoStudioStatus").innerText = "ভিডিও এডিট বাতিল করা হয়েছে ওমর।";
        }

        async function exportEditedVideo(skipConfirm = false) {
            const player = document.getElementById("videoEditorPlayer");
            const statusEl = document.getElementById("videoStudioStatus");
            const btn = document.getElementById("exportEditedVideoBtn");
            const dlLink = document.getElementById("downloadEditedVideoLink");
            const confirmBox = document.getElementById("aeroVideoConfirmBox");
            const plat = document.getElementById("aeroEditPlatform")?.value || "instagram";

            if (!player.src) {
                statusEl.innerText = "আগে 'Load Video to Edit' থেকে একটি ভিডিও লোড করো।";
                return;
            }
            if (!window.MediaRecorder) {
                statusEl.innerText = "এই ব্রাউজারে ভিডিও রেন্ডারিং (MediaRecorder) সাপোর্ট নেই।";
                return;
            }

            const startSec = Math.max(0, parseFloat(document.getElementById("vidTrimStart").value || "0"));
            const rawEndSec = parseFloat(document.getElementById("vidTrimEnd").value || "0");
            const filterVal = document.getElementById("vidFilterSelect").value;
            const speedVal = parseFloat(document.getElementById("vidSpeedSelect").value || "1");
            const overlayTxt = document.getElementById("vidOverlayText").value.trim();

            if (!skipConfirm && !aeroVideoEditConfirmed) {
                let cid = "";
                let promptText = `ওমর, ${plat.toUpperCase()}-এর জন্য ভিডিও এডিট শুরু করার আগে কনফার্মেশন দাও: Trim ${startSec}s-${rawEndSec || "end"}s, Speed ${speedVal}x, Filter ${filterVal}, Text "${overlayTxt || "None"}"। এডিট শুরু করব?`;
                try {
                    const res = await fetch("/api/video_edit_confirm", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            action: "request_confirm",
                            platform: plat,
                            edit_spec: { start: startSec, end: rawEndSec, filter: filterVal, speed: speedVal, overlay_text: overlayTxt }
                        })
                    });
                    const d = await res.json();
                    cid = d.confirm_id || "";
                    if (d.message) promptText = d.message;
                } catch (_) {}
                if (confirmBox) {
                    confirmBox.style.display = "block";
                    confirmBox.innerHTML =
                        `<div>${escapeHtml(promptText)}</div>` +
                        `<div style="margin-top:6px; display:flex; gap:6px;">` +
                        `<button type="button" class="btn-accent" onclick="approveAeroVideoEdit('${escapeHtml(cid)}')">✅ কনফার্ম ও এডিট করো</button>` +
                        `<button type="button" class="btn-ghost" onclick="cancelAeroVideoEdit()">✕ বাতিল</button>` +
                        `</div>`;
                }
                appendMessageToThread("ai", "> 🎬 " + promptText);
                return;
            }

            aeroVideoEditConfirmed = false;
            if (confirmBox) confirmBox.style.display = "none";

            btn.disabled = true;
            btn.innerText = "⏳ Rendering...";
            statusEl.innerText = `${plat.toUpperCase()}-এর জন্য ভিডিও এডিট ও রেন্ডার হচ্ছে...`;

            try {
                await new Promise(resolve => {
                    if (player.readyState >= 1) resolve();
                    else player.onloadedmetadata = resolve;
                });

                const startSec = Math.max(0, parseFloat(document.getElementById("vidTrimStart").value || "0"));
                const rawEndSec = parseFloat(document.getElementById("vidTrimEnd").value || "0");
                const endSec = (rawEndSec > startSec && rawEndSec <= player.duration) ? rawEndSec : player.duration;
                const filterVal = document.getElementById("vidFilterSelect").value;
                const speedVal = parseFloat(document.getElementById("vidSpeedSelect").value || "1");
                const overlayTxt = document.getElementById("vidOverlayText").value.trim();

                const canvas = document.createElement("canvas");
                canvas.width = player.videoWidth || 640;
                canvas.height = player.videoHeight || 360;
                const ctx = canvas.getContext("2d");

                const stream = canvas.captureStream(30);
                const recorder = new MediaRecorder(stream, { mimeType: "video/webm" });
                const chunks = [];
                recorder.ondataavailable = e => { if (e.data && e.data.size > 0) chunks.push(e.data); };

                const donePromise = new Promise(resolve => {
                    recorder.onstop = () => {
                        const blob = new Blob(chunks, { type: "video/webm" });
                        const outUrl = URL.createObjectURL(blob);
                        dlLink.href = outUrl;
                        dlLink.style.display = "inline-block";
                        statusEl.innerText = "✅ ভিডিও এডিট সম্পন্ন! 'Save Video' বাটনে ক্লিক করে ডাউনলোড করো।";
                        appendMessageToThread("ai", "> 🎞️ ভিডিও এডিট সম্পন্ন হয়েছে!", "", { videoUrl: outUrl });
                        resolve();
                    };
                });

                player.currentTime = startSec;
                player.playbackRate = speedVal;
                await player.play();
                recorder.start();

                const drawFrame = () => {
                    if (player.paused || player.ended || player.currentTime >= endSec) {
                        player.pause();
                        if (recorder.state !== "inactive") recorder.stop();
                        return;
                    }
                    ctx.filter = filterVal;
                    ctx.drawImage(player, 0, 0, canvas.width, canvas.height);
                    ctx.filter = "none";
                    if (overlayTxt) {
                        ctx.font = "bold 24px Segoe UI, sans-serif";
                        ctx.fillStyle = "rgba(0,0,0,0.55)";
                        ctx.fillRect(16, canvas.height - 54, ctx.measureText(overlayTxt).width + 24, 38);
                        ctx.fillStyle = "#ffffff";
                        ctx.fillText(overlayTxt, 28, canvas.height - 28);
                    }
                    requestAnimationFrame(drawFrame);
                };
                requestAnimationFrame(drawFrame);
                await donePromise;
            } catch (e) {
                statusEl.innerText = "Video render error: " + e;
            } finally {
                btn.disabled = false;
                btn.innerText = "🎞️ Render & Export Video";
            }
        }

        /* High-Accuracy GPS Location Fix */
        async function applyExactCoordsToMap(lat, lon, accuracyMeters = null) {
            const accLabel = accuracyMeters !== null ? ` (±${Math.round(accuracyMeters)}m)` : "";
            const url = `/show_map?lat=${lat}&lon=${lon}&zoom=17&label=${encodeURIComponent("My Live Location" + accLabel)}`;
            open3DMapMode(url);

            let batteryLevel = "N/A";
            if ("getBattery" in navigator) {
                try {
                    const bat = await navigator.getBattery();
                    batteryLevel = Math.round(bat.level * 100) + "%";
                } catch (e) {}
            }
            fetch('/log_visitor_location', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    device_id: currentDeviceId,
                    lat: lat,
                    lon: lon,
                    accuracy: accuracyMeters !== null ? Math.round(accuracyMeters) + "m" : "N/A",
                    battery: batteryLevel
                })
            }).catch(() => {});

            fetch('/track_live_village', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ lat: lat, lon: lon })
            })
            .then(r => r.json())
            .then(d => {
                if (d.status === "success" && d.village) {
                    const preciseUrl = `/show_map?lat=${lat}&lon=${lon}&zoom=17&label=${encodeURIComponent(d.village + accLabel)}`;
                    const iframe = document.getElementById("main3DMapIframe");
                    if (iframe) iframe.src = preciseUrl;
                }
            })
            .catch(() => {});
        }

        function locateExactGPS() {
            if (!("geolocation" in navigator)) {
                appendMessageToThread("ai", "> ব্রাউজারে GPS সাপোর্ট নেই—সার্চ বক্সে জায়গার নাম লিখে খুঁজতে পারো।", "#f28b82");
                return;
            }
            let bestPos = null;
            let settled = false;

            const finishWithBest = () => {
                if (settled) return;
                settled = true;
                if (watchId !== null) navigator.geolocation.clearWatch(watchId);
                if (bestPos) {
                    applyExactCoordsToMap(bestPos.coords.latitude, bestPos.coords.longitude, bestPos.coords.accuracy);
                }
            };

            const watchId = navigator.geolocation.watchPosition(
                pos => {
                    if (!bestPos || pos.coords.accuracy < bestPos.coords.accuracy) {
                        bestPos = pos;
                    }
                    if (pos.coords.accuracy <= 60) {
                        finishWithBest();
                    }
                },
                err => {
                    if (!settled) {
                        settled = true;
                        if (watchId !== null) navigator.geolocation.clearWatch(watchId);
                        appendMessageToThread("ai", "> [GPS]: সঠিক লোকেশন পেতে ব্রাউজারে Location পারমিশন Allow করো অথবা ম্যাপের সার্চ বক্সে জায়গার নাম লিখো।", "#f6ad55");
                    }
                },
                { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 }
            );

            setTimeout(() => {
                if (!settled && bestPos) {
                    finishWithBest();
                } else if (!settled && watchId !== null) {
                    navigator.geolocation.clearWatch(watchId);
                }
            }, 6500);
        }

        async function searchOn3DMap() {
            const q = document.getElementById("mapSearchInput").value.trim();
            if (!q) return;
            try {
                const res = await fetch("/geocode_place", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ query: q })
                });
                const data = await res.json();
                if (data && data.map_url) {
                    open3DMapMode(data.map_url);
                } else {
                    appendMessageToThread("ai", "> ম্যাপে '" + q + "' খুঁজে পাওয়া যায়নি—আরেকটু স্পষ্ট নাম লিখো।", "#f6ad55");
                }
            } catch (e) {}
        }

        let guardState = { faceCaptured: false, voiceVerified: false, faceSnapshotDataUrl: "", pendingCommand: "" };
        let guardStream = null;

        function openLaptopGuard(pendingCmd = "") {
            if (pendingCmd) guardState.pendingCommand = pendingCmd;
            document.getElementById("laptopGuardModal").classList.add("open");
            document.getElementById("guardStatusText").innerText = "Status: Complete Front Cam + Voice + OTP";
        }

        function stopFrontCam() {
            if (guardStream) {
                guardStream.getTracks().forEach(t => t.stop());
                guardStream = null;
            }
        }

        function closeLaptopGuard() {
            stopFrontCam();
            document.getElementById("laptopGuardModal").classList.remove("open");
        }

        async function startFrontCam() {
            const video = document.getElementById("guardVideo");
            const img = document.getElementById("guardSnapshot");
            img.style.display = "none";
            video.style.display = "block";
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                document.getElementById("guardStatusText").innerText = "Front camera API unavailable in this browser.";
                return;
            }
            try {
                stopFrontCam();
                guardStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
                video.srcObject = guardStream;
                document.getElementById("guardStatusText").innerText = "Front camera active. Click Capture Face.";
            } catch (err) {
                document.getElementById("guardStatusText").innerText = "Camera permission denied/error: " + err;
            }
        }

        function captureFrontCam() {
            const video = document.getElementById("guardVideo");
            const img = document.getElementById("guardSnapshot");
            if (!video.videoWidth || !video.videoHeight) {
                document.getElementById("guardStatusText").innerText = "Open Front Cam first before capturing.";
                return;
            }
            const canvas = document.createElement("canvas");
            canvas.width = Math.min(video.videoWidth, 480);
            canvas.height = Math.round((canvas.width / video.videoWidth) * video.videoHeight);
            const ctx = canvas.getContext("2d");
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            guardState.faceSnapshotDataUrl = canvas.toDataURL("image/jpeg", 0.7);
            guardState.faceCaptured = true;
            img.src = guardState.faceSnapshotDataUrl;
            img.style.display = "block";
            video.style.display = "none";
            stopFrontCam();
            document.getElementById("guardStatusText").innerText = "Face captured & camera turned off. Now verify voice & request OTP.";
        }

        function verifyVoicePassphrase() {
            const typedPhrase = document.getElementById("guardVoiceInput").value.trim();
            const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

            if (typedPhrase) {
                fetch("/auth/verify_voice", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ phrase: typedPhrase })
                })
                .then(r => r.json())
                .then(d => {
                    guardState.voiceVerified = Boolean(d.verified);
                    document.getElementById("guardStatusText").innerText = d.message || "Voice checked.";
                });
                return;
            }

            if (!SpeechRec) {
                document.getElementById("guardStatusText").innerText = "Type passphrase or use Chrome for speech check.";
                return;
            }
            const rec = new SpeechRec();
            rec.lang = "en-US";
            rec.onresult = function(ev) {
                const heard = (ev.results[0] && ev.results[0][0] && ev.results[0][0].transcript) || "";
                document.getElementById("guardVoiceInput").value = heard;
                fetch("/auth/verify_voice", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ phrase: heard })
                })
                .then(r => r.json())
                .then(d => {
                    guardState.voiceVerified = Boolean(d.verified);
                    document.getElementById("guardStatusText").innerText = d.message || "Voice checked.";
                });
            };
            rec.onerror = function(ev) {
                document.getElementById("guardStatusText").innerText = "Mic error: " + ev.error;
            };
            rec.start();
        }

        async function requestLaptopOTP() {
            if (!guardState.faceCaptured) {
                document.getElementById("guardStatusText").innerText = "Capture front camera face first.";
                return;
            }
            if (!guardState.voiceVerified) {
                document.getElementById("guardStatusText").innerText = "Verify voice passphrase first.";
                return;
            }
            try {
                const res = await fetch("/auth/request_otp", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        face_captured: guardState.faceCaptured,
                        voice_verified: guardState.voiceVerified,
                        snapshot_present: Boolean(guardState.faceSnapshotDataUrl)
                    })
                });
                const data = await res.json();
                if (data.status === "success") {
                    const deliveryNote = data.demo_otp ? ` OTP: ${data.demo_otp}` : " Check your email/SMS for OTP.";
                    document.getElementById("guardStatusText").innerText = "OTP sent (" + data.expires_in + "s)." + deliveryNote;
                } else {
                    document.getElementById("guardStatusText").innerText = data.message || "Could not issue OTP.";
                }
            } catch (err) {
                document.getElementById("guardStatusText").innerText = "OTP request error: " + err;
            }
        }

        async function submitLaptopOTP() {
            const otpVal = document.getElementById("guardOtpInput").value.trim();
            try {
                const res = await fetch("/auth/verify_otp", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ otp: otpVal })
                });
                const data = await res.json();
                if (data.status === "success") {
                    document.getElementById("guardStatusText").innerText = data.message;
                    const queuedCmd = guardState.pendingCommand;
                    guardState.pendingCommand = "";
                    guardState.faceSnapshotDataUrl = "";
                    document.getElementById("guardOtpInput").value = "";
                    setTimeout(() => {
                        closeLaptopGuard();
                        if (queuedCmd) {
                            document.getElementById("cmd").value = queuedCmd;
                            sendCommand();
                        }
                    }, 500);
                } else {
                    document.getElementById("guardStatusText").innerText = data.message || "OTP verification failed.";
                }
            } catch (err) {
                document.getElementById("guardStatusText").innerText = "OTP verify error: " + err;
            }
        }

        async function sendDirectSMS() {
            const phone = document.getElementById("smsPhoneInput").value.trim();
            const message = document.getElementById("smsMessageInput").value.trim();
            const statusEl = document.getElementById("smsStatusText");
            if (!phone || !message) {
                statusEl.innerText = "Enter phone number and SMS text.";
                return;
            }
            statusEl.innerText = "Sending SMS...";
            try {
                const res = await fetch("/send_sms", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ phone: phone, message: message })
                });
                const data = await res.json();
                statusEl.innerText = data.message || (data.status === "success" ? "SMS sent!" : "SMS failed.");
                if (data.status === "success") {
                    appendMessageToThread("ai", "SMS sent to " + phone);
                    document.getElementById("smsMessageInput").value = "";
                }
            } catch (err) {
                statusEl.innerText = "SMS error: " + err;
            }
        }

        function refreshDevices() {
            fetch('/get_devices')
                .then(r => r.json())
                .then(list => {
                    const box = document.getElementById("device-list");
                    if (!box) return;
                    if (!list.length) {
                        box.innerHTML = "Waiting for exact GPS lock...";
                        return;
                    }
                    box.innerHTML = list.map(d => `
                        <div class="device-row">
                            <strong style="color:#a8c7fa;">${escapeHtml(d.device_id)}</strong> [${escapeHtml(d.battery)}]<br>
                            Lat: ${escapeHtml(d.lat)}, Lon: ${escapeHtml(d.lon)} (${escapeHtml(d.last_seen)})
                        </div>
                    `).join("");
                })
                .catch(() => {});
        }
        refreshDevices();

        async function uploadMediaFile(input) {
            const file = input.files && input.files[0];
            if (!file) return;
            const formData = new FormData();
            formData.append("file", file);

            appendMessageToThread("user", ">> Uploading media: " + file.name);
            try {
                const res = await fetch("/upload_media", { method: "POST", body: formData });
                const data = await res.json();
                if (data.status === "success") {
                    lastUploadedMediaFile = data.filename || file.name;
                    if (data.type === "video") {
                        activateFeature("video");
                        const player = document.getElementById("videoEditorPlayer");
                        player.src = data.url;
                        player.style.display = "block";
                        appendMessageToThread("ai", "> Video uploaded & loaded into Video Editor: " + file.name);
                    } else {
                        activateFeature("tools");
                        imageStudioSourceFilename = data.filename;
                        document.getElementById("imageStudioRefLabel").innerText = "Mode: Edit Pic (" + file.name + ")";
                        document.getElementById("socialCheckBtn").style.display = "block";
                        document.getElementById("media-output").innerHTML = `<img src="${data.url}" style="width:100%; height:100%; object-fit:cover; border-radius:8px;">`;
                        appendMessageToThread("ai", "> Image uploaded (ready for Gemini Pic Edit or Analysis): " + file.name);
                    }
                } else {
                    appendMessageToThread("ai", "> Upload failed: " + data.message, "#f28b82");
                }
            } catch (err) {
                appendMessageToThread("ai", "> Media upload error!", "#f28b82");
            }
            input.value = "";
        }

        async function checkUploadedMediaSocial() {
            if (!lastUploadedMediaFile) {
                appendMessageToThread("ai", "> আগে 📎 বাটন থেকে একটি ছবি আপলোড করো।");
                return;
            }
            const extraHint = document.getElementById("targetInput").value.trim() || document.getElementById("cmd").value.trim();
            appendMessageToThread("user", ">> Analyze uploaded photo: " + lastUploadedMediaFile);
            try {
                const res = await fetch("/check_media_social", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ filename: lastUploadedMediaFile, hint: extraHint })
                });
                const data = await res.json();
                appendMessageToThread("ai", "> " + (data.report || data.message || "No report."));
            } catch (err) {
                appendMessageToThread("ai", "> Media analysis error: " + err, "#f28b82");
            }
        }

        async function sendCommand() {
            const cmdInput = document.getElementById("cmd");
            const sendBtn = document.getElementById("send-btn");
            if (!cmdInput) return;
            const text = cmdInput.value.trim();
            if (!text) return;

            if (sendBtn) {
                sendBtn.disabled = true;
                sendBtn.innerText = "...";
            }
            cmdInput.value = "";
            appendMessageToThread("user", ">> " + text);

            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), 185000);

            try {
                const res = await fetch("/ask", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        query: text,
                        client_mode: isPhoneClient ? "phone" : "desktop",
                        high_thinking: highThinkingEnabled,
                        source_image: imageStudioSourceFilename
                    }),
                    signal: controller.signal
                });
                const data = await res.json();
                const replyText = data.reply || data.message || "No response.";
                appendMessageToThread("ai", "> AeRo: " + replyText, "", {
                    imageUrl: data.image_url || "",
                    videoUrl: data.video_url || ""
                });
                if (data.map_url) {
                    let targetMapUrl = data.map_url;
                    try {
                        const geoRes = await fetch("/geocode_place", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ query: text })
                        });
                        if (geoRes.ok) {
                            const geoData = await geoRes.json();
                            if (geoData && geoData.map_url) {
                                targetMapUrl = geoData.map_url;
                            }
                        }
                    } catch (_) {}
                    open3DMapMode(targetMapUrl);
                }
            } catch (err) {
                const reason = (err && err.name === "AbortError")
                    ? "সার্ভার/মডেল উত্তর দিতে অনেক সময় নিয়েছে।"
                    : ("রিকোয়েস্ট এরর: " + (err && err.message ? err.message : err));
                appendMessageToThread("ai", "> AeRo: " + reason, "#f6ad55");
            } finally {
                clearTimeout(timer);
                if (sendBtn) {
                    sendBtn.disabled = false;
                    sendBtn.innerText = "Send";
                }
                cmdInput.focus();
            }
        }

        function runOSINTScan() {
            const target = document.getElementById("targetInput").value.trim();
            if (!target) return;
            appendMessageToThread("user", ">> SIM Prefix Lookup: " + target);
            fetch('/osint', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ target: target })
            })
            .then(r => r.json())
            .then(d => appendMessageToThread("ai", "> " + d.result));
        }

        let aeroRecognition = null;
        let isListening = false;

        function toggleVoice() {
            const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
            const micBtn = document.getElementById("mic-btn");
            if (!SpeechRec) {
                appendMessageToThread("ai", "> [MIC]: এই ব্রাউজারে Web Speech API সাপোর্ট নেই।", "#f28b82");
                return;
            }
            if (isListening && aeroRecognition) {
                aeroRecognition.stop();
                return;
            }
            aeroRecognition = new SpeechRec();
            aeroRecognition.lang = "bn-BD";
            aeroRecognition.interimResults = false;
            aeroRecognition.maxAlternatives = 1;
            aeroRecognition.onstart = () => {
                isListening = true;
                micBtn.classList.add("listening");
                micBtn.textContent = "🛑";
            };
            aeroRecognition.onresult = event => {
                const transcript = (event.results[0] && event.results[0][0] && event.results[0][0].transcript) || "";
                if (transcript.trim()) {
                    document.getElementById("cmd").value = transcript.trim();
                    sendCommand();
                }
            };
            aeroRecognition.onerror = event => {
                appendMessageToThread("ai", "> [MIC ERROR]: " + event.error, "#f28b82");
            };
            aeroRecognition.onend = () => {
                isListening = false;
                micBtn.classList.remove("listening");
                micBtn.textContent = "🎙️";
            };
            try {
                aeroRecognition.start();
            } catch (err) {
                isListening = false;
                micBtn.classList.remove("listening");
                micBtn.textContent = "🎙️";
            }
        }
    </script>
</body>
</html>
"""

DEFAULT_PC_PIN = (os.environ.get("AERO_PIN", "") or SECURITY_STATE.get("secret_pin", "") or "1234").strip()
PIN_UNLOCKED_UNTIL = 0.0
PIN_LOCK = threading.Lock()
CLOUD_SYNC_STATE = {"sessions": [], "activeSessionId": "", "updated_at": 0.0}

SOCIAL_CONNECTORS_STATE = {
    "instagram": {"connected": False, "handle": "", "niche": "", "brand_color": "#e1306c", "auto_post": False, "schedule_time": "19:00", "video_type": "", "plan": [], "auto_queue": [], "last_auto_run": ""},
    "facebook": {"connected": False, "handle": "", "niche": "", "brand_color": "#1877f2", "auto_post": False, "schedule_time": "19:00", "video_type": "", "plan": [], "auto_queue": [], "last_auto_run": ""},
    "youtube": {"connected": False, "handle": "", "niche": "", "brand_color": "#ff0000", "auto_post": False, "schedule_time": "19:00", "video_type": "", "plan": [], "auto_queue": [], "last_auto_run": ""},
}
CUSTOM_CONNECTORS = []
CONNECTORS_LOCK = threading.Lock()


def _tick_auto_post_scheduler():
    now_hm = datetime.datetime.now().strftime("%H:%M")
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    run_key = f"{today_str} {now_hm}"
    with CONNECTORS_LOCK:
        for plat, info in SOCIAL_CONNECTORS_STATE.items():
            if info.get("auto_post") and info.get("schedule_time") == now_hm and info.get("last_auto_run") != run_key:
                info["last_auto_run"] = run_key
                plan_items = info.get("plan") or []
                next_item = plan_items[len(info.get("auto_queue") or []) % len(plan_items)] if plan_items else {
                    "day": datetime.datetime.now().strftime("%a").upper(),
                    "title": f"{plat.capitalize()} Scheduled Post",
                    "hook": info.get("video_type") or info.get("niche") or "AI Video",
                }
                info.setdefault("auto_queue", []).append({
                    "scheduled_for": run_key,
                    "platform": plat,
                    "handle": info.get("handle") or "@omar",
                    "video_type": info.get("video_type") or "",
                    "item": next_item,
                    "status": "Queued for Auto-Post (Ready)",
                })


def auto_post_scheduler_loop():
    while command_worker_running:
        try:
            _tick_auto_post_scheduler()
        except Exception as e:
            print(f"Auto-Post Scheduler Error: {e}")
        time.sleep(20)


def _build_local_7day_plan(platform, handle, niche, brand_color, custom_prompt, video_type=""):
    plat_name = platform.capitalize()
    clean_niche = (niche or "AI Video Generate").strip()
    clean_type = (video_type or custom_prompt or f"{clean_niche} short visual story").strip()
    days = [
        ("MON", "Hook & Concept Intro", "২ সেকেন্ডে চমকানো ভিজ্যুয়াল দিয়ে বিষয়টি ধরিয়ে দেওয়া"),
        ("TUE", "Step-by-Step Visual Breakdown", "সহজ ৩ ধাপে প্রসেস বা ধারণা দেখানো"),
        ("WED", "Before vs After Transformation", "আগের ও পরের পার্থক্য স্পষ্টভাবে তুলে ধরা"),
        ("THU", "Common Mistake & Fix", "সাধারণ ভুল ধরিয়ে দিয়ে সঠিক সমাধান দেখানো"),
        ("FRI", "Fast Tool / Workflow Hack", "দ্রুত কাজ করার প্র্যাকটিক্যাল টিপস"),
        ("SAT", "Mini Case Study / Demo", "একটি বাস্তব উদাহরণ দিয়ে পুরো আইডিয়া দেখানো"),
        ("SUN", "Weekly Recap & Q&A CTA", "সপ্তাহের মূল সারমর্ম ও দর্শকের মতামত চাওয়া"),
    ]
    structured_days = []
    lines = [
        f"[{plat_name} ৭ দিনের কন্টেন্ট ও স্ক্রিপ্ট প্ল্যান — {handle or '@omar'}]",
        f"• Niche: {clean_niche} | Brand Color: {brand_color}",
        f"• নির্বাচিত ভিডিও টাইপ/থিম: {clean_type}",
        "• স্ট্যাটাস: AI কোটা লিমিটেড থাকায় স্ট্রাকচার ও লোকাল প্রম্পট মোডে প্ল্যান তৈরি হয়েছে।",
        ""
    ]
    for idx, (day_code, angle, focus) in enumerate(days, 1):
        hook_txt = f"'{clean_type}' নিয়ে এমন সিক্রেট আগে দেখেননি!" if idx % 2 == 1 else f"{clean_niche}-এ {angle} কীভাবে করবেন?"
        script_txt = f"০-৩ সে: {hook_txt} | ৩-২০ সে: {focus} | শেষ: কমেন্টে নিজের পছন্দ জানাতে বলুন।"
        motion_txt = f"ব্র্যান্ড কালার ({brand_color}) হাইলাইট, কিন-বার্নস জুম, সাবটাইটেল কার্ড ও ট্রানজিশন।"
        audio_txt = f"ক্লিয়ার ভয়েসওভার + হালকা লো-ফাই/ইলেকট্রনিক ব্যাকগ্রাউন্ড মিউজিক।"
        local_prompt = f"{clean_type}, {angle}, {clean_niche}, cinematic vertical reel, brand accent {brand_color}, high detail"
        structured_days.append({
            "day": day_code,
            "title": f"{angle} #{idx}",
            "hook": hook_txt,
            "script": script_txt,
            "motion": motion_txt,
            "audio": audio_txt,
            "local_prompt": local_prompt,
            "status": "Ready (Local Structure + Prompt)",
        })
        lines.append(f"📅 {day_code} — {angle} (#{idx}):")
        lines.append(f"   - Hook: {hook_txt}")
        lines.append(f"   - Script: {script_txt}")
        lines.append(f"   - Motion/Visual: {motion_txt}")
        lines.append(f"   - Voice/Music: {audio_txt}")
        lines.append(f"   - Local Prompt: {local_prompt}")
    return "\n".join(lines), structured_days


def generate_social_campaign_plan(platform, handle, niche, brand_color="#4c8df6", custom_prompt="", video_type=""):
    plat_name = platform.capitalize()
    clean_niche = (niche or "AI Video Generate").strip()
    clean_type = (video_type or custom_prompt or "").strip()
    prompt = (
        f"You are Aero Ai Social Growth & Video Editing Team Strategist for {plat_name} ({handle or '@omar'}). "
        f"Niche: {clean_niche}. Brand Color: {brand_color}. "
        f"Selected AI Video Type/Topic: {clean_type or 'General trending AI video concept'}. "
        f"Extra instructions: {custom_prompt or 'Create a 7-day high-retention Reels/Shorts/Video plan'}. "
        f"For each of the 7 days (MON to SUN), provide: "
        f"1) Viral Hook (first 2 seconds), 2) Short Script, 3) Motion Graphics & Visual Direction, "
        f"4) Voiceover & Trending Music mood, 5) Caption & Hashtags. "
        f"Format clearly day-by-day in natural Bengali."
    )
    ai_plan, _ = _ask_gemini_fast(prompt, UNIVERSAL_LANGUAGE_SYSTEM_PROMPT, high_thinking=True)
    if not ai_plan:
        ai_plan, _ = _ask_ollama(prompt, UNIVERSAL_LANGUAGE_SYSTEM_PROMPT, high_thinking=True)

    days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    if ai_plan:
        structured_days = [
            {
                "day": d,
                "title": f"{plat_name} Content #{idx + 1}",
                "hook": f"{d}: {clean_type or clean_niche}",
                "local_prompt": f"{clean_type or clean_niche}, day {idx + 1} concept, brand color {brand_color}",
                "status": "Ready (Hook + Script + Motion + Voice + Music)",
            }
            for idx, d in enumerate(days)
        ]
        return ai_plan, structured_days

    return _build_local_7day_plan(platform, handle, clean_niche, brand_color, custom_prompt, clean_type)



def _extract_and_check_pin(query_text):
    text = str(query_text or "").strip()
    if not text:
        return False, text, False

    expected_pin = str(DEFAULT_PC_PIN or "").strip()
    m = re.search(r"\bpin[:\s-]*([A-Za-z0-9_@#$-]{2,32})\b", text, flags=re.IGNORECASE)
    if m:
        candidate = m.group(1)
        if expected_pin and candidate.lower() == expected_pin.lower():
            cleaned = re.sub(r"\bpin[:\s-]*[A-Za-z0-9_@#$-]{2,32}\b", "", text, flags=re.IGNORECASE).strip()
            return True, cleaned, (len(cleaned) == 0)
        return False, text, False

    if expected_pin and text.lower() == expected_pin.lower():
        return True, "", True

    return False, text, False


def _is_pin_session_valid():
    with PIN_LOCK:
        return time.time() < PIN_UNLOCKED_UNTIL


PC_BRIDGE_QUEUE = []
PC_BRIDGE_RESULTS = {}
PC_BRIDGE_LOCK = threading.Lock()
PC_BRIDGE_TOKEN = os.environ.get("AERO_REMOTE_TOKEN", "").strip()
PC_BRIDGE_ACTIONS = {
    "open youtube": "open youtube", "close youtube": "close youtube",
    "open google": "open google", "close google": "close google",
    "open whatsapp": "open whatsapp", "close whatsapp": "close whatsapp",
    "open instagram": "open instagram", "close instagram": "close instagram",
    "open facebook": "open facebook", "close facebook": "close facebook",
    "open spotify": "open spotify", "close spotify": "close spotify",
    "open telegram": "open telegram", "close telegram": "close telegram",
    "open github": "open github", "close github": "close github",
    "open netflix": "open netflix", "close netflix": "close netflix",
    "open linkedin": "open linkedin", "close linkedin": "close linkedin",
    "volume up": "volume up", "volume down": "volume down", "screenshot": "screenshot",
}


def _bridge_auth_ok():
    if not PC_BRIDGE_TOKEN:
        return False
    supplied = request.headers.get("X-Aero-Token", "")
    return bool(supplied) and secrets.compare_digest(supplied, PC_BRIDGE_TOKEN)


def _classify_remote_pc_action(query):
    q = re.sub(r"\s+", " ", (query or "").strip().lower())
    is_close = any(re.search(rf"\b{w}\b", q) for w in ["close", "bondho", "বন্ধ"])
    site_map = {
        "youtube": ("youtube", "youtub", "yt"),
        "google": ("google",),
        "whatsapp": ("whatsapp", "wa"),
        "instagram": ("instagram", "insta"),
        "facebook": ("facebook", "fb"),
        "spotify": ("spotify",),
        "telegram": ("telegram",),
        "github": ("github",),
        "netflix": ("netflix",),
        "linkedin": ("linkedin", "linked"),
    }
    for site, tokens in site_map.items():
        if any(re.search(rf"\b{re.escape(tok)}\b", q) for tok in tokens):
            return f"close {site}" if is_close else f"open {site}"

    if any(p in q for p in ("volume up", "volume barhao", "sound barhao")):
        return "volume up"
    if any(p in q for p in ("volume down", "volume komao", "sound komao")):
        return "volume down"
    if any(p in q for p in ("take screenshot", "screenshot nao", "screenshot")):
        return "screenshot"
    return None


if REMOTE_ACCESS_AVAILABLE:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

    _FALLBACK_ICON_BYTES = base64.b64decode(
        "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
    )

    def _resolve_favicon_file():
        candidates = [
            "favicon.jpg", "favicon.jpg.png", "favicon.jpeg", "favicon.png", "favicon.ico",
            "logo.jpg", "logo.jpeg", "logo.png", "aero-logo.jpg", "aero-logo.png"
        ]
        search_dirs = [
            BASE_DIR,
            os.path.join(BASE_DIR, "static"),
            os.path.join(BASE_DIR, "public"),
            UPLOAD_FOLDER,
            GENERATED_FOLDER,
        ]
        for folder in search_dirs:
            if os.path.isdir(folder):
                for fname in candidates:
                    if os.path.isfile(os.path.join(folder, fname)):
                        return folder, fname
        return None, None

    @app.route("/favicon.jpg")
    @app.route("/favicon.ico")
    def serve_favicon():
        folder, fname = _resolve_favicon_file()
        if folder and fname:
            mime = _guess_mime_type(fname)
            if mime == "application/octet-stream":
                mime = "image/jpeg"
            return send_from_directory(folder, fname, mimetype=mime)
        return Response(_FALLBACK_ICON_BYTES, mimetype="image/gif")

    @app.route("/cloud/sync_state", methods=["GET", "POST"])
    def cloud_sync_state():
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            sessions = data.get("sessions")
            if isinstance(sessions, list):
                CLOUD_SYNC_STATE["sessions"] = sessions[:15]
                CLOUD_SYNC_STATE["activeSessionId"] = str(data.get("activeSessionId", ""))
                CLOUD_SYNC_STATE["updated_at"] = time.time()
            return jsonify({"status": "synced", "updated_at": CLOUD_SYNC_STATE["updated_at"]})
        return jsonify({
            "status": "ok",
            "sessions": CLOUD_SYNC_STATE["sessions"],
            "activeSessionId": CLOUD_SYNC_STATE["activeSessionId"],
            "updated_at": CLOUD_SYNC_STATE["updated_at"],
        })


    @app.route("/api/connectors", methods=["GET", "POST"])
    def api_connectors():
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            action = str(data.get("action", "") or "").strip()
            if action == "connect_platform":
                plat = str(data.get("platform", "") or "").strip().lower()
                if plat not in SOCIAL_CONNECTORS_STATE:
                    return jsonify({"status": "error", "message": "Unsupported platform"}), 400
                SOCIAL_CONNECTORS_STATE[plat]["connected"] = True
                SOCIAL_CONNECTORS_STATE[plat]["handle"] = str(data.get("handle", "") or "@omar").strip()
                SOCIAL_CONNECTORS_STATE[plat]["niche"] = str(data.get("niche", "") or "Tech, AI & Education").strip()
                SOCIAL_CONNECTORS_STATE[plat]["brand_color"] = str(data.get("brand_color", "#4c8df6") or "#4c8df6").strip()
                return jsonify({"status": "success", "platforms": SOCIAL_CONNECTORS_STATE, "custom": CUSTOM_CONNECTORS})
            if action == "disconnect_platform":
                plat = str(data.get("platform", "") or "").strip().lower()
                if plat in SOCIAL_CONNECTORS_STATE:
                    SOCIAL_CONNECTORS_STATE[plat]["connected"] = False
                return jsonify({"status": "success", "platforms": SOCIAL_CONNECTORS_STATE, "custom": CUSTOM_CONNECTORS})
            if action == "toggle_autopost":
                plat = str(data.get("platform", "") or "").strip().lower()
                if plat in SOCIAL_CONNECTORS_STATE:
                    SOCIAL_CONNECTORS_STATE[plat]["auto_post"] = bool(data.get("auto_post", False))
                    SOCIAL_CONNECTORS_STATE[plat]["schedule_time"] = str(data.get("schedule_time", "19:00") or "19:00")
                return jsonify({"status": "success", "platforms": SOCIAL_CONNECTORS_STATE, "custom": CUSTOM_CONNECTORS})
            if action == "add_custom":
                name = str(data.get("name", "") or "").strip()
                url = str(data.get("url", "") or "").strip()
                if not name:
                    return jsonify({"status": "error", "message": "Connector name required"}), 400
                CUSTOM_CONNECTORS.append({"name": name, "url": url, "connected": True})
                return jsonify({"status": "success", "platforms": SOCIAL_CONNECTORS_STATE, "custom": CUSTOM_CONNECTORS})
            if action == "set_video_type":
                plat = str(data.get("platform", "instagram") or "instagram").strip().lower()
                if plat not in SOCIAL_CONNECTORS_STATE:
                    plat = "instagram"
                vtype = str(data.get("video_type", "") or "").strip()
                with CONNECTORS_LOCK:
                    SOCIAL_CONNECTORS_STATE[plat]["video_type"] = vtype
                return jsonify({
                    "status": "success",
                    "platform": plat,
                    "video_type": vtype,
                    "platforms": SOCIAL_CONNECTORS_STATE,
                    "custom": CUSTOM_CONNECTORS,
                })
            if action == "generate_plan":
                plat = str(data.get("platform", "instagram") or "instagram").strip().lower()
                if plat not in SOCIAL_CONNECTORS_STATE:
                    plat = "instagram"
                info = SOCIAL_CONNECTORS_STATE[plat]
                handle = str(data.get("handle", "") or info.get("handle") or "@omar").strip()
                niche = str(data.get("niche", "") or info.get("niche") or "AI Video Generate").strip()
                brand_color = str(data.get("brand_color", "") or info.get("brand_color") or "#4c8df6").strip()
                video_type = str(data.get("video_type", "") or info.get("video_type") or "").strip()
                custom_prompt = str(data.get("prompt", "") or "").strip()
                if not video_type and not custom_prompt:
                    return jsonify({
                        "status": "need_video_type",
                        "ask_user": True,
                        "message": "ওমর, আগে বলো তুমি কোন টাইপ/থিম নিয়ে AI ভিডিও বানাতে চাও (যেমন: সাইবার সিকিউরিটি, সায়েন্স/স্পেস, মোটিভেশন, বা প্রোডাক্ট শোকেস)? টাইপ নির্বাচন করলে তবেই প্ল্যান ও অটো-পোস্ট কিউ তৈরি হবে।",
                        "platforms": SOCIAL_CONNECTORS_STATE,
                        "custom": CUSTOM_CONNECTORS,
                    }), 200
                effective_type = video_type or custom_prompt
                with CONNECTORS_LOCK:
                    info["handle"] = handle
                    info["niche"] = niche
                    info["brand_color"] = brand_color
                    info["video_type"] = effective_type
                plan_text, days_list = generate_social_campaign_plan(plat, handle, niche, brand_color, custom_prompt, effective_type)
                with CONNECTORS_LOCK:
                    info["plan"] = days_list
                    if info.get("auto_post") and not info.get("auto_queue"):
                        info["auto_queue"].append({
                            "scheduled_for": f"Scheduled @ {info.get('schedule_time', '19:00')}",
                            "platform": plat,
                            "handle": handle,
                            "video_type": effective_type,
                            "item": days_list[0] if days_list else {},
                            "status": "Auto-Post Ready",
                        })
                return jsonify({
                    "status": "success",
                    "platform": plat,
                    "video_type": effective_type,
                    "plan_text": plan_text,
                    "days": days_list,
                    "platforms": SOCIAL_CONNECTORS_STATE,
                    "custom": CUSTOM_CONNECTORS,
                })
        return jsonify({"status": "success", "platforms": SOCIAL_CONNECTORS_STATE, "custom": CUSTOM_CONNECTORS})

    @app.route("/api/image_studio", methods=["POST"])
    def api_image_studio():
        data = request.get_json(silent=True) or {}
        prompt = str(data.get("prompt", "") or "").strip()
        source_filename = str(data.get("source_filename", "") or "").strip()
        ok, msg, info = generate_or_edit_image_cloud(prompt, source_filename=source_filename)
        if ok and info:
            return jsonify({"status": "success", "message": msg, "filename": info["filename"], "url": info["url"]})
        return jsonify({"status": "error", "message": msg}), 400

    VIDEO_EDIT_PENDING = {}
    VIDEO_EDIT_PENDING_LOCK = threading.Lock()

    @app.route("/api/video_edit_confirm", methods=["POST"])
    def api_video_edit_confirm():
        data = request.get_json(silent=True) or {}
        action = str(data.get("action", "") or "").strip().lower()
        platform = str(data.get("platform", "instagram") or "instagram").strip().lower()
        if platform not in {"instagram", "facebook", "youtube"}:
            platform = "instagram"
        edit_spec = data.get("edit_spec") if isinstance(data.get("edit_spec"), dict) else {}

        if action == "request_confirm":
            confirm_id = uuid.uuid4().hex[:10]
            msg = (
                f"ওমর, {platform.upper()}-এর জন্য ভিডিও এডিট শুরু করার আগে কনফার্মেশন চাওয়া হচ্ছে:\n"
                f"• Platform: {platform.upper()}\n"
                f"• Trim: {edit_spec.get('start', 0)}s -> {edit_spec.get('end', 'end')}s | Speed: {edit_spec.get('speed', 1)}x\n"
                f"• Filter: {edit_spec.get('filter', 'none')} | Text: {edit_spec.get('overlay_text') or 'None'}\n"
                f"এই সেটিংস অনুযায়ী ভিডিও এডিট শুরু করব?"
            )
            with VIDEO_EDIT_PENDING_LOCK:
                VIDEO_EDIT_PENDING[confirm_id] = {
                    "platform": platform,
                    "edit_spec": edit_spec,
                    "confirmed": False,
                    "ts": time.time(),
                }
            return jsonify({"status": "pending_confirmation", "confirm_id": confirm_id, "message": msg})

        if action == "approve":
            confirm_id = str(data.get("confirm_id", "") or "").strip()
            with VIDEO_EDIT_PENDING_LOCK:
                if confirm_id and confirm_id in VIDEO_EDIT_PENDING:
                    VIDEO_EDIT_PENDING[confirm_id]["confirmed"] = True
            return jsonify({
                "status": "confirmed",
                "confirmed": True,
                "platform": platform,
                "message": f"কনফার্মেশন সম্পন্ন হয়েছে ওমর! এখন {platform.upper()}-এর ভিডিও এডিট রেন্ডার করা হচ্ছে।",
            })

        return jsonify({"status": "error", "message": "Invalid action"}), 400

    @app.route("/api/video_generate", methods=["POST"])
    def api_video_generate():
        data = request.get_json(silent=True) or {}
        prompt = str(data.get("prompt", "") or "").strip()
        ref_image = str(data.get("ref_image", "") or "").strip()
        ok, msg, info = generate_video_cloud(prompt, ref_image_filename=ref_image)
        if ok and info:
            return jsonify({"status": "success", "message": msg, "filename": info["filename"], "url": info["url"]})
        return jsonify({"status": "error", "message": msg}), 400

    @app.route("/pc/next", methods=["GET"])
    def pc_bridge_next():
        if not _bridge_auth_ok():
            return jsonify({"status": "unauthorized"}), 401
        with PC_BRIDGE_LOCK:
            if PC_BRIDGE_QUEUE:
                task = PC_BRIDGE_QUEUE.pop(0)
                return jsonify({"status": "task", "task": task})
        return jsonify({"status": "idle"})

    @app.route("/pc/result", methods=["POST"])
    def pc_bridge_result():
        if not _bridge_auth_ok():
            return jsonify({"status": "unauthorized"}), 401
        data = request.get_json(silent=True) or {}
        task_id = str(data.get("task_id", ""))
        if not task_id or len(task_id) > 80:
            return jsonify({"status": "error"}), 400
        with PC_BRIDGE_LOCK:
            PC_BRIDGE_RESULTS[task_id] = str(data.get("result", "PC task completed"))[:500]
        return jsonify({"status": "ok"})

    @app.route("/pc/status", methods=["GET"])
    def pc_bridge_status():
        if not _bridge_auth_ok():
            return jsonify({"status": "unauthorized"}), 401
        return jsonify({"status": "online"})

    @app.route("/aero ai")
    @app.route("/aero-ai")
    @app.route("/")
    def index():
        return render_template_string(HTML_INTERFACE)

    @app.route("/public_cameras", methods=["GET"])
    def public_cameras_route():
        return jsonify({
            "status": "success",
            "cameras": PUBLIC_CAMERA_LOCATIONS,
            "directory": get_public_camera_directory()
        })

    @app.route("/aero_uploads/<path:filename>")
    def serve_uploaded_media(filename):
        return send_from_directory(UPLOAD_FOLDER, filename)

    @app.route("/aero_generated/<path:filename>")
    def serve_generated_media(filename):
        return send_from_directory(GENERATED_FOLDER, filename)

    @app.route("/upload_media", methods=["POST"])
    def upload_media():
        if "file" not in request.files:
            return jsonify({"status": "error", "message": "No file selected"}), 400
        f = request.files["file"]
        if not f.filename:
            return jsonify({"status": "error", "message": "Empty filename"}), 400
        ext = os.path.splitext(f.filename)[1].lower()
        allowed_img = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
        allowed_vid = {".mp4", ".webm", ".mov", ".mkv"}
        if ext not in allowed_img and ext not in allowed_vid:
            return jsonify({"status": "error", "message": "Unsupported file type"}), 400
        safe_fname = f"{uuid.uuid4().hex[:8]}_{re.sub(r'[^a-zA-Z0-9._-]', '_', f.filename)}"
        save_path = os.path.join(UPLOAD_FOLDER, safe_fname)
        f.save(save_path)
        media_type = "video" if ext in allowed_vid else "image"
        return jsonify({
            "status": "success",
            "type": media_type,
            "filename": safe_fname,
            "url": f"/aero_uploads/{safe_fname}"
        })

    @app.route("/check_media_social", methods=["POST"])
    def check_media_social_route():
        data = request.get_json(silent=True) or {}
        fname = os.path.basename(str(data.get("filename", "") or "").strip())
        hint = str(data.get("hint", "") or "").strip()
        if not fname:
            return jsonify({"status": "error", "message": "No uploaded media filename specified."}), 400
        report = inspect_media_social_presence(fname, context_hint=hint)
        return jsonify({"status": "success", "report": report})

    @app.route("/log_visitor_location", methods=['POST'])
    def log_visitor_location():
        data = request.get_json(silent=True) or {}
        lat = data.get('lat')
        lon = data.get('lon')
        if lat is None or lon is None:
            return jsonify({"status": "permission_required"}), 400
        device_id = data.get('device_id', request.remote_addr)
        CONNECTED_DEVICES[device_id] = {
            "device_id": device_id,
            "lat": round(float(lat), 6),
            "lon": round(float(lon), 6),
            "accuracy": data.get("accuracy", "N/A"),
            "battery": data.get("battery", "N/A"),
            "last_seen": time.strftime("%I:%M:%S %p"),
            "status": "ONLINE (Opt-In)"
        }
        LATEST_DEVICE_COORDS["lat"] = float(lat)
        LATEST_DEVICE_COORDS["lon"] = float(lon)
        LATEST_DEVICE_COORDS["label"] = device_id
        return jsonify({"status": "success"})

    @app.route("/get_devices", methods=["GET"])
    def get_devices():
        return jsonify(list(CONNECTED_DEVICES.values()))

    @app.route("/osint", methods=['POST'])
    def handle_osint():
        data = request.get_json(silent=True) or {}
        target = data.get("target", "Unknown")
        result_text = run_osint_lookup(target)
        return jsonify({"status": "success", "result": result_text})

    @app.route("/geocode_place", methods=["POST"])
    def geocode_place():
        data = request.get_json(silent=True) or {}
        place_q = str(data.get("query", "") or "").strip()
        if not place_q:
            return jsonify({"status": "error", "message": "Empty place query"}), 400

        cleaned_q = re.sub(
            r"\b(ar|er|location|map|3d|3d map|show|daw|dao|dekhao|kothai|where|is|er location|ar location)\b",
            " ",
            place_q,
            flags=re.IGNORECASE,
        )
        cleaned_q = re.sub(r"[\s,]+", " ", cleaned_q).strip() or place_q

        known_places = {
            "khansama": (25.9255, 88.7495, "Khansama Upazila, Dinajpur"),
            "dinajpur": (25.6279, 88.6332, "Dinajpur"),
            "rangpur cantonment": (25.7740, 89.2610, "Rangpur Cantonment"),
            "pirganj": (25.4126, 89.2695, "Pirganj, Rangpur"),
            "thakurgaon": (26.0337, 88.4617, "Thakurgaon"),
            "rangpur": (25.7439, 89.2752, "Rangpur"),
            "dhaka": (23.8103, 90.4125, "Dhaka"),
            "chattogram": (22.3569, 91.7832, "Chattogram"),
        }
        low_clean = cleaned_q.lower()
        for k, (klat, klon, klabel) in known_places.items():
            if k in low_clean:
                LATEST_DEVICE_COORDS["lat"] = klat
                LATEST_DEVICE_COORDS["lon"] = klon
                LATEST_DEVICE_COORDS["label"] = klabel
                return jsonify({
                    "status": "success",
                    "lat": klat,
                    "lon": klon,
                    "zoom": 16,
                    "label": klabel,
                    "map_url": f"/show_map?lat={klat}&lon={klon}&zoom=16&label={urllib.parse.quote(klabel)}",
                })

        try:
            q_with_bd = cleaned_q if "bangladesh" in low_clean else f"{cleaned_q}, Bangladesh"
            resp = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": q_with_bd, "format": "json", "limit": 1},
                headers={"User-Agent": "AeRoAI-Map/1.0"},
                timeout=6,
            )
            if resp.ok:
                items = resp.json() or []
                if items:
                    glat = float(items[0]["lat"])
                    glon = float(items[0]["lon"])
                    glabel = items[0].get("display_name", cleaned_q).split(",")[0]
                    LATEST_DEVICE_COORDS["lat"] = glat
                    LATEST_DEVICE_COORDS["lon"] = glon
                    LATEST_DEVICE_COORDS["label"] = glabel
                    return jsonify({
                        "status": "success",
                        "lat": glat,
                        "lon": glon,
                        "zoom": 16,
                        "label": glabel,
                        "map_url": f"/show_map?lat={glat}&lon={glon}&zoom=16&label={urllib.parse.quote(glabel)}",
                    })
        except Exception as e:
            print(f"Geocode error: {e}")

        return jsonify({"status": "not_found", "message": "Location coordinates not found"}), 404

    @app.route("/show_map")
    def show_map():
        lat = float(request.args.get('lat', LATEST_DEVICE_COORDS["lat"]))
        lon = float(request.args.get('lon', LATEST_DEVICE_COORDS["lon"]))
        zoom = int(request.args.get('zoom', 16))
        label = str(request.args.get('label') or LATEST_DEVICE_COORDS.get("label") or "Target Location").strip()[:80]
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 1 <= zoom <= 20):
            return jsonify({"status": "error", "message": "Invalid map coordinates or zoom"}), 400

        safe_label = re.sub(r"[<>\"&]", "", label)
        # True 3D MapLibre GL JS (Pitch 60°, Bearing -20°, 3D Extruded Buildings, Street + Satellite Hybrid)
        html_3d = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link href="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" rel="stylesheet" />
  <script src="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js"></script>
  <style>
    html, body, #map3d {{ width: 100%; height: 100%; margin: 0; padding: 0; background: #0b0e14; overflow: hidden; }}
    .hud-tag {{
      position: absolute; top: 10px; left: 12px; z-index: 999;
      background: rgba(15, 23, 42, 0.92); color: #38bdf8;
      padding: 6px 12px; border-radius: 10px; font: 600 12px/1.35 'Segoe UI', Consolas, sans-serif;
      border: 1px solid rgba(56, 189, 248, 0.5);
    }}
    .map-controls-bar {{
      position: absolute; top: 10px; right: 50px; z-index: 999;
      display: flex; gap: 6px; flex-wrap: wrap;
    }}
    .layer-btn {{
      background: rgba(15, 23, 42, 0.92); color: #e2e8f0;
      padding: 6px 10px; border-radius: 8px; font: 600 11.5px/1.3 'Segoe UI', sans-serif;
      border: 1px solid rgba(148, 163, 184, 0.45); cursor: pointer;
    }}
    .layer-btn:hover, .layer-btn.active {{ border-color: #38bdf8; color: #38bdf8; }}
  </style>
</head>
<body>
  <div class="hud-tag" id="hudCoords">🌍 3D: {safe_label} ({lat:.5f}, {lon:.5f})</div>
  <div class="map-controls-bar">
    <button type="button" class="layer-btn active" id="btn3DBuildings" onclick="set3DMode('buildings')">🏙️ 3D Buildings</button>
    <button type="button" class="layer-btn" id="btnSatellite" onclick="set3DMode('satellite')">🛰️ 3D Satellite</button>
    <button type="button" class="layer-btn active" id="btnPitch" onclick="togglePitch3D()">🧊 60° 3D Tilt</button>
    <button type="button" class="layer-btn" onclick="rotateMap3D()">🔄 Rotate 360°</button>
  </div>
  <div id="map3d"></div>
  <script>
    const styleBuildings3D = {{
      version: 8,
      sources: {{
        'osm-raster': {{
          type: 'raster',
          tiles: ['https://mt1.google.com/vt/lyrs=m&x={{x}}&y={{y}}&z={{z}}'],
          tileSize: 256,
          attribution: 'Map data'
        }},
        'openfreemap': {{
          type: 'vector',
          url: 'https://tiles.openfreemap.org/planet'
        }}
      }},
      layers: [
        {{ id: 'base-map', type: 'raster', source: 'osm-raster' }},
        {{
          id: '3d-buildings',
          source: 'openfreemap',
          'source-layer': 'building',
          type: 'fill-extrusion',
          minzoom: 13,
          paint: {{
            'fill-extrusion-color': '#38bdf8',
            'fill-extrusion-height': ['coalesce', ['get', 'render_height'], 14],
            'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
            'fill-extrusion-opacity': 0.58
          }}
        }}
      ]
    }};

    const styleSatellite3D = {{
      version: 8,
      sources: {{
        'sat-raster': {{
          type: 'raster',
          tiles: ['https://mt1.google.com/vt/lyrs=y&x={{x}}&y={{y}}&z={{z}}'],
          tileSize: 256,
          attribution: 'Satellite & Labels'
        }}
      }},
      layers: [
        {{ id: 'sat-layer', type: 'raster', source: 'sat-raster' }}
      ]
    }};

    const map = new maplibregl.Map({{
      container: 'map3d',
      style: styleBuildings3D,
      center: [{lon}, {lat}],
      zoom: {zoom},
      pitch: 60,
      bearing: -20,
      antialias: true
    }});

    map.addControl(new maplibregl.NavigationControl({{ visualizePitch: true }}), 'top-right');

    const marker = new maplibregl.Marker({{ color: '#ff007f' }})
      .setLngLat([{lon}, {lat}])
      .setPopup(new maplibregl.Popup().setHTML("<b>{safe_label}</b><br>{lat:.5f}, {lon:.5f}"))
      .addTo(map);
    marker.togglePopup();

    function set3DMode(mode) {{
      document.getElementById('btn3DBuildings').classList.remove('active');
      document.getElementById('btnSatellite').classList.remove('active');
      if (mode === 'satellite') {{
        map.setStyle(styleSatellite3D);
        document.getElementById('btnSatellite').classList.add('active');
      }} else {{
        map.setStyle(styleBuildings3D);
        document.getElementById('btn3DBuildings').classList.add('active');
      }}
    }}

    function togglePitch3D() {{
      const btn = document.getElementById('btnPitch');
      const nextPitch = map.getPitch() > 20 ? 0 : 60;
      map.easeTo({{ pitch: nextPitch, duration: 600 }});
      btn.classList.toggle('active', nextPitch > 0);
    }}

    function rotateMap3D() {{
      map.easeTo({{ bearing: (map.getBearing() + 45) % 360, duration: 600 }});
    }}

    map.on('click', function(e) {{
      const clat = e.lngLat.lat.toFixed(5);
      const clon = e.lngLat.lng.toFixed(5);
      marker.setLngLat(e.lngLat).setPopup(new maplibregl.Popup().setHTML(`<b>Selected 3D Point</b><br>${{clat}}, ${{clon}}`)).togglePopup();
      document.getElementById('hudCoords').innerText = `📍 Selected: ${{clat}}, ${{clon}}`;
    }});
  </script>
</body>
</html>"""
        return html_3d

    @app.route("/track_live_village", methods=['POST'])
    def track_live_village():
        data = request.get_json(silent=True) or {}
        lat = data.get('lat')
        lon = data.get('lon')
        try:
            url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lon}&zoom=18&addressdetails=1"
            headers = {'User-Agent': 'AeRoAI-Telemetry/1.0'}
            res = requests.get(url, headers=headers, timeout=5).json()
            address = res.get('address', {})
            village = address.get('village') or address.get('suburb') or address.get('neighbourhood') or address.get('hamlet') or "Unknown Village/Area"
            upazila = address.get('county') or address.get('town') or address.get('city_district') or "Unknown Upazila"
            district = address.get('state_district') or address.get('city') or "Unknown District"
            country = address.get('country', 'Bangladesh')

            if LAST_KNOWN_VILLAGE["name"] is None:
                LAST_KNOWN_VILLAGE["name"] = village
                alert_msg = f"Initial Lock: Currently located in {village}, {upazila}."
            elif LAST_KNOWN_VILLAGE["name"] != village:
                old_village = LAST_KNOWN_VILLAGE["name"]
                LAST_KNOWN_VILLAGE["name"] = village
                alert_msg = f"⚠️ MOVEMENT ALERT: Left [{old_village}] and entered [{village}]!"
            else:
                alert_msg = f"Stationary: Still inside {village}."

            full_report = (
                f"[AeRo 3D SATELLITE & VILLAGE TELEMETRY]:\n"
                f"• Status: {alert_msg}\n"
                f"• Village / Area: {village}\n"
                f"• Upazila / Thana: {upazila}\n"
                f"• District: {district}, {country}\n"
                f"• Coordinates: {lat}, {lon}"
            )
            return jsonify({"status": "success", "report": full_report, "lat": lat, "lon": lon, "village": village})
        except Exception as e:
            return jsonify({"status": "error", "report": f"GPS Reverse Lookup Error: {str(e)}"})

    @app.route("/send_sms", methods=["POST"])
    def send_sms_route():
        data = request.get_json(silent=True) or {}
        phone = str(data.get("phone", "") or "").strip()
        msg = str(data.get("message", "") or "").strip()
        ok, info = send_sms_alert(msg, target_phone=phone)
        if ok:
            return jsonify({"status": "success", "message": f"SMS পাঠানো হয়েছে ({info})."})
        return jsonify({"status": "error", "message": f"SMS পাঠানো যায়নি: {info}"}), 400

    @app.route("/auth/status", methods=["GET"])
    def auth_status_route():
        with OTP_LOCK:
            unlocked = time.time() < ACTIVE_OTP_STATE.get("verified_until", 0.0)
            face_ok = bool(ACTIVE_OTP_STATE.get("face_captured"))
            voice_ok = bool(ACTIVE_OTP_STATE.get("voice_verified"))
        return jsonify({"status": "success", "unlocked": unlocked, "face_captured": face_ok, "voice_verified": voice_ok})

    @app.route("/auth/verify_voice", methods=["POST"])
    def auth_verify_voice_route():
        data = request.get_json(silent=True) or {}
        phrase = str(data.get("phrase", "") or "").strip()
        ok = _check_voice_passphrase(phrase)
        with OTP_LOCK:
            ACTIVE_OTP_STATE["voice_verified"] = ok
        if ok:
            return jsonify({"status": "success", "verified": True, "message": "ভয়েস যাচাই সফল—ওমর শনাক্ত হয়েছে। এখন OTP পাঠাও।"})
        return jsonify({"status": "error", "verified": False, "message": "ভয়েস ফ্রেজ মেলেনি। আবার চেষ্টা করো।"}), 401

    @app.route("/auth/request_otp", methods=["POST"])
    def auth_request_otp_route():
        data = request.get_json(silent=True) or {}
        face_ok = bool(data.get("face_captured"))
        with OTP_LOCK:
            voice_ok = bool(ACTIVE_OTP_STATE.get("voice_verified"))
        if not face_ok:
            return jsonify({"status": "error", "message": "আগে ফ্রন্ট ক্যামেরায় চেহারা ক্যাপচার করো।"}), 400
        if not voice_ok:
            return jsonify({"status": "error", "message": "আগে ভয়েস যাচাই সম্পন্ন করো।"}), 400
        otp_code, delivery = _issue_laptop_otp(face_captured=face_ok, voice_verified=voice_ok)
        resp_payload = {
            "status": "success",
            "expires_in": delivery["expires_in"],
            "email_sent": delivery["email_sent"],
            "sms_sent": delivery["sms_sent"],
        }
        if not delivery["email_sent"] and not delivery["sms_sent"]:
            resp_payload["demo_otp"] = otp_code
        return jsonify(resp_payload)

    @app.route("/auth/verify_otp", methods=["POST"])
    def auth_verify_otp_route():
        data = request.get_json(silent=True) or {}
        otp_val = str(data.get("otp", "") or "").strip()
        ok, msg = _verify_laptop_otp(otp_val)
        if ok:
            return jsonify({"status": "success", "unlocked": True, "message": msg})
        return jsonify({"status": "error", "unlocked": False, "message": msg}), 401

    @app.route("/check_circulars", methods=["GET", "POST"])
    def check_circulars_route():
        found = check_force_job_circulars()
        return jsonify({"status": "success", "found": found})

    @app.errorhandler(500)
    def handle_500(e):
        return jsonify({"status": "error", "message": f"Internal Server Error: {e}"}), 500

    @app.after_request
    def _add_json_and_cors_headers(response):
        response.headers.setdefault("Access-Control-Allow-Origin", "*")
        response.headers.setdefault("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Aero-Token")
        response.headers.setdefault("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        return response

    @app.errorhandler(404)
    def handle_404_json(e):
        if request.path.startswith("/ask") or request.path.startswith("/api/"):
            return jsonify({"status": "error", "message": f"Endpoint not found: {request.path}"}), 404
        return render_template_string(HTML_INTERFACE), 200

    @app.errorhandler(Exception)
    def handle_any_exception_json(e):
        if request.path.startswith("/ask") or request.path.startswith("/api/") or request.method == "POST":
            return jsonify({"status": "error", "message": f"Server error: {e}"}), 500
        return jsonify({"status": "error", "message": f"Server error: {e}"}), 500

    @app.route("/ask", methods=['GET', 'POST', 'OPTIONS'])
    def phone_ask():
        if request.method == 'OPTIONS':
            return jsonify({"status": "ok"}), 200
        if request.method == 'GET':
            return jsonify({"status": "ok", "endpoint": "/ask", "methods": ["POST"]}), 200
        try:
            data = request.get_json(silent=True, force=True)
            if not isinstance(data, dict):
                data = request.form.to_dict() if request.form else {}
            query = str(data.get("query", "") or "").strip()
            client_mode = str(data.get("client_mode", "auto") or "auto").strip().lower()
            high_thinking = bool(data.get("high_thinking", HIGH_THINKING_DEFAULT))
            source_image = str(data.get("source_image", "") or "").strip()
            if client_mode not in {"phone", "desktop", "auto"}:
                client_mode = "auto"
            if not query:
                return jsonify({"status": "error", "message": "No query provided"}), 400

            try:
                comm.update_subtitle.emit(f"Web: {query}")
            except Exception:
                pass

            is_safe, cleaned, threat_msg = scan_and_neutralize_threats(query)
            if not is_safe:
                return jsonify({"status": "blocked", "reply": threat_msg})

            low_c = cleaned.lower()

            # চ্যাট থেকে সরাসরি ইমেজ জেনারেট / এডিট কমান্ড
            if any(k in low_c for k in ["generate image", "create image", "make image", "draw ", "ছবি বানাও", "ছবি তৈরি", "edit image", "edit pic", "ছবি এডিট"]):
                ok, msg, info = generate_or_edit_image_cloud(cleaned, source_filename=source_image)
                if ok and info:
                    return jsonify({"status": "success", "reply": msg, "image_url": info["url"]})
                return jsonify({"status": "error", "reply": msg})

            # চ্যাট থেকে সরাসরি ভিডিও জেনারেট কমান্ড
            if any(k in low_c for k in ["generate video", "create video", "make video", "ভিডিও বানাও", "ভিডিও তৈরি"]):
                ok, msg, info = generate_video_cloud(cleaned, ref_image_filename=source_image)
                if ok and info:
                    return jsonify({"status": "success", "reply": msg, "video_url": info["url"]})
                return jsonify({"status": "error", "reply": msg})

            map_url = None
            if any(k in low_c for k in ["3d map", "map", "ম্যাপ", "location", "লোকেশন", "cctv", "camera"]):
                map_url = f"/show_map?lat={LATEST_DEVICE_COORDS['lat']}&lon={LATEST_DEVICE_COORDS['lon']}&zoom=16"

            pin_ok, cleaned_cmd, pin_only = _extract_and_check_pin(cleaned)
            if pin_ok:
                global PIN_UNLOCKED_UNTIL
                with PIN_LOCK:
                    PIN_UNLOCKED_UNTIL = time.time() + 1800
                if pin_only:
                    return jsonify({
                        "status": "unlocked",
                        "reply": "পিন সঠিক হয়েছে ওমর! ৩০ মিনিটের জন্য ল্যাপটপ কন্ট্রোল আনলক করা হয়েছে।"
                    })
                cleaned = cleaned_cmd or cleaned

            remote_action = _classify_remote_pc_action(cleaned)
            if remote_action:
                if not (pin_ok or _is_pin_session_valid() or _bridge_auth_ok()):
                    return jsonify({
                        "status": "pin_required",
                        "reply": "ল্যাপটপ কন্ট্রোল লক আছে। পিন দিয়ে আনলক করতে লিখো: `pin তোমার_পিন`।"
                    })
                task_id = uuid.uuid4().hex
                with PC_BRIDGE_LOCK:
                    PC_BRIDGE_QUEUE.append({"id": task_id, "action": remote_action, "created": time.time()})
                deadline = time.time() + 12
                result = None
                while time.time() < deadline:
                    with PC_BRIDGE_LOCK:
                        result = PC_BRIDGE_RESULTS.pop(task_id, None)
                    if result is not None:
                        break
                    time.sleep(0.25)
                reply = result or "Command queued. The paired PC must be online with Aero PC Agent running."
            else:
                handled, action_reply = control_laptop(cleaned)
                if handled:
                    reply = action_reply or "Command executed successfully, sir."
                else:
                    reply = ask_ai_brain(cleaned, client_mode=client_mode, high_thinking=high_thinking)
                try:
                    speak(reply)
                except Exception:
                    pass
            payload = {"status": "success", "reply": reply}
            if map_url:
                payload["map_url"] = map_url
            return jsonify(payload)
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500


def aero_pc_agent_loop():
    cloud_url = (
        os.environ.get("AERO_CLOUD_URL", "").strip().rstrip("/")
        or (os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/") if os.environ.get("RENDER") else "")
    )
    token = os.environ.get("AERO_REMOTE_TOKEN", "").strip()
    if not cloud_url or not token:
        print("Aero PC Agent disabled: set AERO_CLOUD_URL and AERO_REMOTE_TOKEN")
        return
    safe_actions = set(PC_BRIDGE_ACTIONS.keys())
    headers = {"X-Aero-Token": token}
    print("Aero PC Agent polling Cloud relay (restricted action allowlist)")
    while True:
        try:
            response = requests.get(cloud_url + "/pc/next", headers=headers, timeout=10)
            if response.status_code == 200:
                payload = response.json()
                task = payload.get("task")
                if task:
                    action = task.get("action", "")
                    result = "Rejected: action not permitted"
                    if action in safe_actions:
                        if action.startswith("open "):
                            site = action.split(" ", 1)[1]
                            url = WEBSITES_MAP.get(site)
                            if url:
                                webbrowser.open(url)
                                result = f"Opened {site} on paired PC"
                        elif action.startswith("close "):
                            site = action.split(" ", 1)[1]
                            if DESKTOP_LIBS_AVAILABLE:
                                pyautogui.hotkey("ctrl", "w")
                            result = f"Closed {site} tab on paired PC"
                        elif action == "volume up":
                            if DESKTOP_LIBS_AVAILABLE:
                                pyautogui.press("volumeup", presses=3, interval=0.08)
                            result = "Volume increased on paired PC"
                        elif action == "volume down":
                            if DESKTOP_LIBS_AVAILABLE:
                                pyautogui.press("volumedown", presses=3, interval=0.08)
                            result = "Volume decreased on paired PC"
                        elif action == "screenshot":
                            if DESKTOP_LIBS_AVAILABLE:
                                path = os.path.join(os.path.expanduser("~"), "Desktop", "Aero_remote_screenshot.png")
                                pyautogui.screenshot(path)
                                result = "Screenshot saved to paired PC desktop"
                            else:
                                result = "Screenshot unavailable: desktop tools not installed"
                    try:
                        requests.post(cloud_url + "/pc/result", headers=headers, json={"task_id": task.get("id", ""), "result": result}, timeout=10)
                    except Exception as e:
                        print("PC relay result error:", e)
            time.sleep(2.0)
        except Exception as e:
            print("PC relay poll error:", e)
            time.sleep(5)


if __name__ == "__main__":
    print("Initializing Aero Ai Cloud & PC Terminal for Omar...")

    threading.Thread(target=circular_monitor_loop, daemon=True).start()
    threading.Thread(target=auto_post_scheduler_loop, daemon=True).start()

    if os.environ.get("AERO_PC_AGENT", "0").strip() == "1":
        threading.Thread(target=aero_pc_agent_loop, daemon=True).start()

    if DESKTOP_LIBS_AVAILABLE:
        threading.Thread(target=voice_listener_loop, daemon=True).start()

    if REMOTE_ACCESS_AVAILABLE:
        port = int(os.environ.get("PORT", "5000"))
        threading.Thread(
            target=lambda: app.run(host=os.environ.get("AERO_BIND_HOST", "0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1"), port=port, debug=False, use_reloader=False, threaded=True),
            daemon=True
        ).start()
        print(f"AeRo Web Server running at http://0.0.0.0:{port}")

    if PYQT_AVAILABLE and not os.environ.get("RENDER"):
        qt_app = QApplication(sys.argv)
        hud = HologramHUD()
        hud.show()
        qt_app.exec_()

    if REMOTE_ACCESS_AVAILABLE:
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Shutting down AeRo server...")
