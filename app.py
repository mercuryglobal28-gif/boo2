import os
import urllib.parse
import xml.etree.ElementTree as ET
from flask import Flask, request, jsonify, Response, stream_with_context
import requests

app = Flask(__name__)
TARGET_SITE = "https://flibusta.is"
HEADERS = {'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1'}

@app.route('/')
def index():
    return jsonify({
        "status": "Online",
        "message": "Welcome to Flibusta Mobile API",
        "endpoints": ["/api/categories", "/api/category/<id>", "/api/search?q=", "/api/download?url=", "/api/fetch_page?path="]
    })

# ==========================================
# 1. قائمة التصنيفات المختارة للتطبيق
# ==========================================
@app.route('/api/categories')
def api_categories():
    categories = [
        {"id": "1", "title": "Альтернативная история (تاريخ بديل)"},
        {"id": "2", "title": "Боевая фантастика и фэнтези (فانتازيا قتالية)"},
        {"id": "15", "title": "Боевик (أكشن)"},
        {"id": "270", "title": "Бояръ-аниме (بويار-أنمي)"},
        {"id": "271", "title": "Бытовое фэнтези (فانتازيا يومية)"},
        {"id": "169", "title": "Военная история (تاريخ عسكري)"},
        {"id": "89", "title": "Биографии и мемуары (سير ذاتية ومذكرات)"}
    ]
    return jsonify(categories)

# ==========================================
# دالة مساعدة لتحليل ملفات OPDS واستخراج كافة المعلومات
# ==========================================
def parse_opds(url):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        root = ET.fromstring(resp.content)
        
        # تعريف فضاء الأسماء (Namespaces) الموجودة في ملف الـ XML
        ns = {
            'atom': 'http://www.w3.org/2005/Atom',
            'dc': 'http://purl.org/dc/terms/',
            'opds': 'http://opds-spec.org/2010/catalog'
        }
        
        books = []
        next_page_path = None
        
        # البحث عن رابط الصفحة التالية
        for link in root.findall('atom:link', ns):
            if link.get('rel') == 'next':
                next_page_path = link.get('href')
                break

        # استخراج الكتب بكافة تفاصيلها
        for entry in root.findall('atom:entry', ns):
            title_elem = entry.find('atom:title', ns)
            if title_elem is None: continue
            title = title_elem.text
            
            author_elem = entry.find('atom:author/atom:name', ns)
            author = author_elem.text if author_elem is not None else "Неизвестно"
            
            # --- جلب المعلومات الإضافية ---
            language_elem = entry.find('dc:language', ns)
            language = language_elem.text if language_elem is not None else ""
            
            issued_elem = entry.find('dc:issued', ns)
            year = issued_elem.text if issued_elem is not None else ""
            
            content_elem = entry.find('atom:content', ns)
            description = content_elem.text if content_elem is not None else ""
            
            # جلب كل التصنيفات الخاصة بالكتاب
            categories = [cat.get('label') or cat.get('term') for cat in entry.findall('atom:category', ns)]
            
            downloads = []
            cover_image = None
            
            for link in entry.findall('atom:link', ns):
                rel = link.get('rel')
                href = link.get('href')
                type_str = str(link.get('type', ''))
                
                # التقاط صورة الغلاف (وتمريرها عبر السيرفر الخاص بك لتجنب الحظر)
                if rel == 'http://opds-spec.org/image' or rel == 'x-stanza-cover-image':
                    full_img_url = href if href.startswith('http') else f"{TARGET_SITE}{href}"
                    cover_image = f"/api/download?url={urllib.parse.quote(full_img_url)}"

                # التقاط روابط التحميل
                if 'application/' in type_str and 'opds-catalog' not in type_str:
                    fmt_name = type_str.split('/')[-1].replace('+zip', '').replace('x-mobipocket-ebook', 'mobi').upper()
                    vps_download_url = f"/api/download?url={urllib.parse.quote(href)}"
                    downloads.append({'format': fmt_name, 'link': vps_download_url})
            
            # إضافة الكتاب إلى القائمة (فقط إذا كان يحتوي على روابط تحميل)
            if downloads:
                books.append({
                    'title': title,
                    'author': author,
                    'language': language,
                    'year': year,
                    'categories': categories,
                    'description': description, # ملاحظة: الوصف يأتي كـ HTML 
                    'cover_image': cover_image,
                    'downloads': downloads
                })
                
        # تجهيز رابط الصفحة التالية ليستخدمه التطبيق
        next_page_api_url = None
        if next_page_path:
            next_page_api_url = f"/api/fetch_page?path={urllib.parse.quote(next_page_path)}"

        return {
            "books": books,
            "next_page": next_page_api_url
        }
    except Exception as e:
        return {"error": str(e)}

# ==========================================
# 2. جلب الكتب حسب التصنيف
# ==========================================
@app.route('/api/category/<genre_id>')
def api_category_books(genre_id):
    opds_url = f"{TARGET_SITE}/opds/new/0/newgenres/{genre_id}"
    return jsonify(parse_opds(opds_url))

# ==========================================
# 3. محرك البحث باستخدام OPDS
# ==========================================
@app.route('/api/search')
def api_search():
    query = request.args.get('q', '')
    if not query:
        return jsonify({"error": "Empty query"})
        
    encoded_query = urllib.parse.quote(query)
    opds_url = f"{TARGET_SITE}/opds/search?searchType=books&searchTerm={encoded_query}"
    return jsonify(parse_opds(opds_url))

# ==========================================
# 4. جلب الصفحة التالية (Pagination)
# ==========================================
@app.route('/api/fetch_page')
def api_fetch_page():
    path = request.args.get('path')
    if not path:
        return jsonify({"error": "No path provided"})
    
    full_url = f"{TARGET_SITE}{path}"
    return jsonify(parse_opds(full_url))

# ==========================================
# 5. مسار التحميل (للكتب والصور معاً)
# ==========================================
@app.route('/api/download')
def api_download():
    target_url = request.args.get('url')
    if not target_url:
        return "No URL provided", 400
        
    full_url = target_url if target_url.startswith('http') else f"{TARGET_SITE}{target_url}"
    
    try:
        req = requests.get(full_url, headers=HEADERS, stream=True, timeout=20)
        
        # إذا كان الطلب لصورة لا نضيف ترويسة attachment، لكي تُعرض الصورة بدلاً من تحميلها كملف
        if 'image' in req.headers.get('content-type', ''):
            content_disposition = 'inline'
        else:
            content_disposition = req.headers.get('Content-Disposition', f'attachment; filename="book.file"')
        
        return Response(
            stream_with_context(req.iter_content(chunk_size=4096)),
            content_type=req.headers.get('content-type'),
            headers={'Content-Disposition': content_disposition}
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
