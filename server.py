#!/usr/bin/env python3
"""
Сервер слайд-шоу с поддержкой НЕСКОЛЬКИХ папок с фото.
On-the-fly уменьшение, авто-поворот (EXIF), кэширование.
"""
import http.server
import socketserver
import os
import urllib.parse
import mimetypes
from PIL import Image, ImageOps

# ============ НАСТРОЙКИ ============
PORT = 8080
SERVE_DIR = "."                # Папка с index.html

# СПИСОК ПАПОК С ФОТО (можно указать сколько угодно)
PHOTOS_DIRS = [
    "/mnt/nas/photo1",
    "/mnt/nas/photo2"
]

PHOTOS_URL = "/photos/"        # URL-префикс для доступа

# Параметры обработки
MAX_SIZE = 1200
JPEG_QUALITY = 80
CACHE_DIR = "cache"
# ==================================

class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.unquote(self.path)

        # API: список фото из ВСЕХ папок
        if path == "/api/list.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            
            all_photos = []
            for photos_dir in PHOTOS_DIRS:
                if not os.path.exists(photos_dir):
                    continue
                for root, dirs, files in os.walk(photos_dir):
                    dirs[:] = [d for d in dirs if not d.startswith('.')]
                    for f in sorted(files):
                        if not f.startswith('.') and os.path.splitext(f)[1].lower() in \
                                {'.jpg','.jpeg','.png','.gif','.bmp','.webp'}:
                            rel = os.path.relpath(os.path.join(root, f), photos_dir)
                            # Добавляем имя папки в URL чтобы различать
                            folder_name = os.path.basename(photos_dir)
                            url = PHOTOS_URL + urllib.parse.quote(
                                folder_name + "/" + rel.replace('\\', '/'), safe='/')
                            all_photos.append(url)
            
            # Перемешиваем, чтобы фото из разных папок смешались
            import random
            random.shuffle(all_photos)
            
            for photo_url in all_photos:
                self.wfile.write((photo_url + "\n").encode())
            return

        # Обработка запросов к фото
        if path.startswith(PHOTOS_URL):
            rel = path[len(PHOTOS_URL):]
            parts = rel.split('/', 1)
            if len(parts) < 2:
                self.send_error(404)
                return
            
            folder_name = parts[0]
            file_path_in_folder = parts[1]
            
            # Ищем в какой папке лежит этот файл
            orig_path = None
            for photos_dir in PHOTOS_DIRS:
                if os.path.basename(photos_dir) == folder_name:
                    candidate = os.path.normpath(os.path.join(photos_dir, file_path_in_folder))
                    if os.path.isfile(candidate):
                        orig_path = candidate
                        break
            
            if orig_path is None:
                self.send_error(404)
                return
            
            # Безопасность
            real_orig = os.path.realpath(orig_path)
            safe = False
            for photos_dir in PHOTOS_DIRS:
                if os.path.exists(photos_dir) and real_orig.startswith(os.path.realpath(photos_dir)):
                    safe = True
                    break
            if not safe:
                self.send_error(403)
                return

            # Путь для кэша
            cache_path = os.path.join(CACHE_DIR, folder_name, file_path_in_folder)
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)

            # Отдаём из кэша если есть и актуален
            if os.path.exists(cache_path) and os.path.getmtime(cache_path) >= os.path.getmtime(orig_path):
                self.serve_file(cache_path)
                return

            # Обрабатываем на лету
            try:
                img = Image.open(orig_path)
                img = ImageOps.exif_transpose(img)

                w, h = img.size
                if w > MAX_SIZE or h > MAX_SIZE:
                    img.thumbnail((MAX_SIZE, MAX_SIZE), Image.LANCZOS)

                if img.mode in ('RGBA', 'LA', 'P'):
                    background = Image.new('RGB', img.size, (255, 255, 255))
                    if img.mode == 'P':
                        img = img.convert('RGBA')
                    background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                    img = background
                elif img.mode != 'RGB':
                    img = img.convert('RGB')

                img.save(cache_path, 'JPEG', quality=JPEG_QUALITY)
                self.serve_file(cache_path)

            except Exception as e:
                print(f"Ошибка обработки {orig_path}: {e}")
                self.send_error(500)
            return

        # Остальные запросы
        super().do_GET()

    def serve_file(self, filepath):
        mime, _ = mimetypes.guess_type(filepath)
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", os.path.getsize(filepath))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        with open(filepath, "rb") as f:
            self.wfile.write(f.read())

if __name__ == "__main__":
    os.chdir(SERVE_DIR)
    print(f"Сервер на порту {PORT}")
    print(f"Папки с фото:")
    for d in PHOTOS_DIRS:
        exists = "✅" if os.path.exists(d) else "❌"
        print(f"  {exists} {d}")
    print(f"Кэш в: {os.path.abspath(CACHE_DIR)}")
    with socketserver.TCPServer(("0.0.0.0", PORT), Handler) as httpd:
        httpd.serve_forever()
