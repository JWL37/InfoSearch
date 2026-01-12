import time
import requests
import sqlite3
import yaml
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

class SearchRobot:
    def __init__(self, config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
        self.db_path = self.config['db']['path']
        self.delay = self.config['logic']['request_delay']
        self.max_docs = self.config['logic']['max_docs']
        self.allowed = self.config['logic']['allowed_domains']
        self.threads = self.config['logic'].get('threads', 1)
        self.db_lock = threading.Lock()
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        cur = conn.cursor()
        # Включаем WAL режим для лучшей поддержки многопоточности
        cur.execute('PRAGMA journal_mode=WAL')
        cur.execute('CREATE TABLE IF NOT EXISTS queue (url TEXT PRIMARY KEY, status TEXT)')
        cur.execute('CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY, url TEXT, source TEXT, raw_html BLOB, crawled_at REAL)')
        cur.execute("SELECT count(*) FROM queue")
        if cur.fetchone()[0] == 0:
            for url in self.config['logic']['seed_urls']:
                cur.execute("INSERT OR IGNORE INTO queue VALUES (?, 'new')", (url,))
        conn.commit()
        conn.close()

    def is_valid(self, url):
        if not any(d in url for d in self.allowed): return False
        if any(x in url for x in ['.jpg', '.png', '#', 'search', 'Special:', 'Служебная:']): return False
        return True

    def process_url(self, url):
        """Обрабатывает один URL"""
        try:
            resp = requests.get(url, headers={'User-Agent': 'Bot/1.0'}, timeout=5)
            if resp.status_code == 200 and 'text/html' in resp.headers.get('Content-Type',''):
                # Парсим HTML вне блокировки БД
                soup = BeautifulSoup(resp.content, 'html.parser')
                new_links = []
                for a in soup.find_all('a', href=True):
                    link = urljoin(url, a['href']).split('#')[0]
                    if self.is_valid(link):
                        new_links.append(link)
                
                # Сохраняем в БД с блокировкой
                with self.db_lock:
                    conn = sqlite3.connect(self.db_path, timeout=30.0)
                    try:
                        cur = conn.cursor()
                        cur.execute("INSERT INTO documents (url, source, raw_html, crawled_at) VALUES (?, ?, ?, ?)",
                                    (url, 'wiki' if 'wiki' in url else 'habr', resp.content, time.time()))
                        for link in new_links:
                            cur.execute("INSERT OR IGNORE INTO queue VALUES (?, 'new')", (link,))
                        conn.commit()
                    finally:
                        conn.close()
                print(f"Saved: {url}")
                return True
        except Exception as e:
            print(f"Err {url}: {e}")
        return False

    def run(self):
        print(f"Робот запущен с {self.threads} потоками...")
        try:
            with ThreadPoolExecutor(max_workers=self.threads) as executor:
                while True:
                    # Проверяем количество документов
                    with self.db_lock:
                        conn = sqlite3.connect(self.db_path, timeout=30.0)
                        try:
                            cur = conn.cursor()
                            cur.execute("SELECT count(*) FROM documents")
                            if cur.fetchone()[0] >= self.max_docs:
                                conn.close()
                                break
                        finally:
                            conn.close()
                    
                    # Получаем батч URL для обработки
                    urls_to_process = []
                    with self.db_lock:
                        conn = sqlite3.connect(self.db_path, timeout=30.0)
                        try:
                            cur = conn.cursor()
                            cur.execute("SELECT url FROM queue WHERE status='new' LIMIT ?", (self.threads * 2,))
                            rows = cur.fetchall()
                            if not rows:
                                time.sleep(0.1)
                                continue
                            for row in rows:
                                url = row[0]
                                cur.execute("UPDATE queue SET status='processing' WHERE url=?", (url,))
                                urls_to_process.append(url)
                            conn.commit()
                        finally:
                            conn.close()
                    
                    # Запускаем обработку в потоках
                    futures = {executor.submit(self.process_url, url): url for url in urls_to_process}
                    
                    for future in as_completed(futures):
                        url = futures[future]
                        try:
                            future.result()
                            with self.db_lock:
                                conn = sqlite3.connect(self.db_path, timeout=30.0)
                                try:
                                    cur = conn.cursor()
                                    cur.execute("UPDATE queue SET status='processed' WHERE url=?", (url,))
                                    conn.commit()
                                finally:
                                    conn.close()
                        except Exception as e:
                            print(f"Ошибка при обработке {url}: {e}")
                            with self.db_lock:
                                conn = sqlite3.connect(self.db_path, timeout=30.0)
                                try:
                                    cur = conn.cursor()
                                    cur.execute("UPDATE queue SET status='new' WHERE url=?", (url,))
                                    conn.commit()
                                finally:
                                    conn.close()
                    
                    time.sleep(self.delay)
        except KeyboardInterrupt:
            print("Stopped.")

if __name__ == "__main__":
    SearchRobot(sys.argv[1]).run()
