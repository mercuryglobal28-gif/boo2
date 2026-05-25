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


@app.route('/api/categories')
def api_categories():
    categories = [
        {"id": "1", "title": "Альтернативная история"},
        {"id": "2", "title": "Боевая фантастика и фэнтези"},
        {"id": "15", "title": "Боевик"},
        {"id": "270", "title": "Бояръ-аниме"},
        {"id": "271", "title": "Бытовое фэнтези"},
        {"id": "169", "title": "Военная история"},
        {"id": "89", "title": "Биографии и мемуары"}
    ]
    return jsonify(categories)


def parse_opds(url):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        root = ET.fromstring(resp.content)
        ns = {'atom': 'http://www.w3.org/2005/Atom'}
        
        books = []
        next_page_path = None
        
        for link in root.findall('atom:link', ns):
            if link.get('rel') == 'next':
                next_page_path = link.get('href')
                break

        
        for entry in root.findall('atom:entry', ns):
            title_elem = entry.find('atom:title', ns)
            if title_elem is None: continue
            title = title_elem.text
            
            author_elem = entry.find('atom:author/atom:name', ns)
            author = author_elem.text if author_elem is not None else "Неизвестно"
            
            downloads = []
            for link in entry.findall('atom:link', ns):
                type_str = str(link.get('type', ''))
                if 'application/' in type_str and 'opds-catalog' not in type_str:
                    href = link.get('href')
                    fmt_name = type_str.split('/')[-1].replace('+zip', '').replace('x-mobipocket-ebook', 'mobi').upper()
                    vps_download_url = f"/api/download?url={urllib.parse.quote(href)}"
                    downloads.append({'format': fmt_name, 'link': vps_download_url})
            
            if downloads:
                books.append({'title': title, 'author': author, 'downloads': downloads})
                
        
        next_page_api_url = None
        if next_page_path:
            next_page_api_url = f"/api/fetch_page?path={urllib.parse.quote(next_page_path)}"

        return {
            "books": books,
            "next_page": next_page_api_url
        }
    except Exception as e:
        return {"error": str(e)}


@app.route('/api/category/<genre_id>')
def api_category_books(genre_id):
    opds_url = f"{TARGET_SITE}/opds/new/0/newgenres/{genre_id}"
    return jsonify(parse_opds(opds_url))


@app.route('/api/search')
def api_search():
    query = request.args.get('q', '')
    if not query:
        return jsonify({"error": "Empty query"})
        
    encoded_query = urllib.parse.quote(query)
    opds_url = f"{TARGET_SITE}/opds/search?searchType=books&searchTerm={encoded_query}"
    return jsonify(parse_opds(opds_url))


@app.route('/api/fetch_page')
def api_fetch_page():
    path = request.args.get('path')
    if not path:
        return jsonify({"error": "No path provided"})
    
    full_url = f"{TARGET_SITE}{path}"
    return jsonify(parse_opds(full_url))


@app.route('/api/download')
def api_download():
    target_url = request.args.get('url')
    if not target_url:
        return "No URL provided", 400
        
    full_url = target_url if target_url.startswith('http') else f"{TARGET_SITE}{target_url}"
    
    try:
        req = requests.get(full_url, headers=HEADERS, stream=True, timeout=20)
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
