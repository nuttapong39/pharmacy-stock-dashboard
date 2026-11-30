"""ฟอนต์ของระบบที่เลือกได้ในหน้าตั้งค่า — ไฟล์ woff2 จาก Google Fonts (สัญญาอนุญาต SIL OFL) เก็บไว้ใน static/fonts/

ไม่ดึงจาก Google ตอนเปิดเว็บ (ระบบใช้ใน LAN และ CSP อนุญาตเฉพาะ 'self') — ดาวน์โหลดครั้งเดียวด้วย
    python manage.py fetch-fonts
แล้ว commit ไฟล์ใน static/fonts/ ไปพร้อมโค้ด
"""
import re
import urllib.request
from pathlib import Path

import config

FONT_DIR = config.BASE_DIR / 'static' / 'fonts'
SYSTEM = 'system'
# slug → (ชื่อที่แสดง, ชื่อตระกูลบน Google Fonts)
FONTS = {
    'sarabun': ('Sarabun', 'Sarabun'),
    'prompt': ('Prompt', 'Prompt'),
    'kanit': ('Kanit', 'Kanit'),
    'noto-sans-thai': ('Noto Sans Thai', 'Noto Sans Thai'),
    'ibm-plex-sans-thai': ('IBM Plex Sans Thai', 'IBM Plex Sans Thai'),
    'anuphan': ('Anuphan', 'Anuphan'),
    'bai-jamjuree': ('Bai Jamjuree', 'Bai Jamjuree'),
}
CHOICES = {SYSTEM: 'ฟอนต์ของเครื่อง (ค่าเริ่มต้น)', **{k: v[0] for k, v in FONTS.items()}}
WEIGHTS = (400, 600, 700)
SUBSETS = ('thai', 'latin')                       # ภาษาไทย + อังกฤษ/ตัวเลข — ไม่เอาเวียดนาม/latin-ext ให้ไฟล์เล็ก
FALLBACK = '"Sarabun", "Noto Sans Thai", "Leelawadee UI", "Tahoma", system-ui, sans-serif'
# Google ส่ง woff2 เฉพาะเบราว์เซอร์รุ่นใหม่ — ใช้ User-Agent ทั่วไปของ Chrome (ไม่ส่งข้อมูลระบบ/ผู้ใช้)
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
CSS_API = 'https://fonts.googleapis.com/css2?family={family}:wght@{weights}&display=swap'
BLOCK = re.compile(r'/\*\s*([\w-]+)\s*\*/\s*(@font-face\s*\{.*?\})', re.S)


def valid(slug):
    return slug if slug in CHOICES else SYSTEM


def css_file(slug):
    """ไฟล์ CSS ของฟอนต์ (static/fonts/<slug>.css) หรือ None = ฟอนต์ของเครื่อง"""
    return f'fonts/{slug}.css' if slug in FONTS else None


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def fetch(slug, out=FONT_DIR):
    """ดาวน์โหลดฟอนต์หนึ่งตระกูล → static/fonts/<slug>/*.woff2 + static/fonts/<slug>.css (URL ชี้ไฟล์ในเครื่อง)"""
    name, family = FONTS[slug]
    css = _get(CSS_API.format(family=family.replace(' ', '+'), weights=';'.join(map(str, WEIGHTS)))).decode('utf-8')
    folder = out / slug
    folder.mkdir(parents=True, exist_ok=True)
    faces, total = [], 0
    for subset, face in BLOCK.findall(css):
        if subset not in SUBSETS:
            continue
        url = re.search(r'url\((https://[^)]+\.woff2)\)', face).group(1)
        weight = re.search(r'font-weight:\s*(\d+)', face).group(1)
        file = f'{slug}-{weight}-{subset}.woff2'
        data = _get(url)
        (folder / file).write_bytes(data)
        total += len(data)
        faces.append(face.replace(url, f'{slug}/{file}'))
    if not faces:
        raise RuntimeError(f'ไม่พบไฟล์ฟอนต์ {name} ในคำตอบของ Google Fonts')
    (out / f'{slug}.css').write_text(
        f'/* {name} — Google Fonts, SIL Open Font License 1.1 · ดาวน์โหลดด้วย manage.py fetch-fonts */\n'
        + '\n'.join(faces) + '\n'
        + f'body.font-{slug}, .font-preview-{slug} {{ font-family: "{family}", {FALLBACK}; }}\n',
        encoding='utf-8', newline='\n')
    return len(faces), total
