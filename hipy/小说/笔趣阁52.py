# -*- coding: utf-8 -*-
"""笔趣阁52 · TVBox Python 源（小说）

站点：https://www.biquge5200.cc（GBK，笔趣阁模板）
链路：首页 → 分类（本地切页）→ 详情 → 正文 div#content → 站内搜索
封面：按书籍 ID 推导站点 /files/article/image/a/b/bs.jpg
加固：六个接口全部异常兜底，字段统一清洗，章节为空时给占位，避免壳端拿到异常数据崩退。
说明：仅抓站点公开免费章节。"""

import base64
import concurrent.futures
import threading
import gzip
import html as html_mod
import json
import re
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from base.spider import Spider

HOST = 'https://www.biquge5200.cc'
NAME = '笔趣阁52'
ENCODINGS = ('gb18030', 'utf-8')
COVER_BASE = 'https://r.m.bqg9.xyz'
BOOK_ABS = False
SEARCH_KIND = 'site'
SEARCH_PATH = '/modules/article/search.php?searchkey={q}'
CATS = [('/xuanhuanxiaoshuo/', '玄幻小说'), ('/xiuzhenxiaoshuo/', '修真小说'), ('/dushixiaoshuo/', '都市小说'), ('/chuanyuexiaoshuo/', '穿越小说'), ('/wangyouxiaoshuo/', '网游小说'), ('/kehuanxiaoshuo/', '科幻小说'), ('/yanqingxiaoshuo/', '言情小说'), ('/tongrenxiaoshuo/', '同人小说')]

PAGE_SIZE = 30
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

TAG_RE = re.compile(r'<[^>]+>')
SCRIPT_RE = re.compile(r'(?is)<(script|style)[^>]*>.*?</\1>')
BOOK_HREF_RE = re.compile(
    r'href=[\'"](?:(https?://[^\'"/]+))?(/\d+_\d+/)[\'"][^>]*>(.*?)</a>', re.S)
CHAPTER_RE = re.compile(r'<dd>\s*<a[^>]+href=[\'"]([^\'"]+)[\'"][^>]*>(.*?)</a>', re.S)
FMIMG_RE = re.compile(r'id=[\'"]fmimg[\'"][^>]*>\s*<img[^>]*?\ssrc=[\'"]([^\'"]+)[\'"]', re.S)
BAD_CHAR_RE = re.compile(r'[#$@\r\n\t\x00-\x1f]')
NOISE_RE = re.compile(
    r'(一秒记住|记住本站|本站地址|最新网址|手机版阅读|请记住|免费阅读|首发域名|'
    r'本章未完|加入书签|投推荐票|笔趣阁|爱笔楼|天才一秒)', re.I)


def _safe(text, limit=60):
    """统一清洗：去标签、解实体、压缩空白、去掉会破坏 名称$ID 分隔的字符"""
    raw = html_mod.unescape(TAG_RE.sub('', str(text or '')))
    raw = re.sub(r'[\s\u3000\xa0]+', ' ', raw).strip()
    return BAD_CHAR_RE.sub('', raw)[:limit]


_IMG_CACHE = {}


def _b64enc(text):
    return base64.urlsafe_b64encode(str(text).encode('utf-8')).decode().rstrip('=')


def _b64dec(text):
    text = str(text or '')
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4)).decode('utf-8', 'ignore')


def _is_image(raw):
    return bool(raw) and (raw[:2] == b'\xff\xd8' or raw[:4] == b'\x89PNG' or raw[8:12] == b'WEBP')


def _fetch_img(url):
    """带 Referer 代取第三方图床（sinaimg 等），壳端直连会 403"""
    if not url or not url.startswith('http'):
        return b''
    if url in _IMG_CACHE:
        return _IMG_CACHE[url]
    for referer in ('https://weibo.com/', 'https://www.biquge5200.cc/'):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': referer})
            raw = urllib.request.urlopen(req, timeout=12).read()
        except Exception:
            continue
        if _is_image(raw):
            if len(_IMG_CACHE) > 60:
                _IMG_CACHE.clear()
            _IMG_CACHE[url] = raw
            return raw
    return b''


class _ImgHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        data = b''
        try:
            key = self.path.split('/i/', 1)[-1].split('&')[0]
            if key:
                data = _fetch_img(_b64dec(key))
        except Exception:
            data = b''
        if not data:
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if data[:4] == b'\x89PNG':
            ctype = 'image/png'
        elif data[8:12] == b'WEBP':
            ctype = 'image/webp'
        else:
            ctype = 'image/jpeg'
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def _start_img_server():
    """在壳端进程内起一个 127.0.0.1 小服务，专门回封面字节；失败则退回直连"""
    try:
        srv = ThreadingHTTPServer(('127.0.0.1', 0), _ImgHandler)
    except Exception:
        return ''
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return 'http://127.0.0.1:%d/i/' % srv.server_address[1]


class Spider(Spider):
    headers = {
        'User-Agent': UA,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'Accept-Encoding': 'gzip',
    }

    def init(self, extend=''):
        self.extend = extend if isinstance(extend, str) else ''
        self._cover_cache = {}
        self.img_base = _start_img_server()
        return ''

    def getName(self):
        return NAME

    # ---------- 基础工具 ----------

    @staticmethod
    def _decompress(raw):
        """站点常直接回 gzip（少数回 deflate），不解压会把正文当乱码"""
        if not raw:
            return raw
        if raw[:2] == bytes((0x1f, 0x8b)):
            try:
                return gzip.decompress(raw)
            except Exception:
                return raw
        return raw

    def _get(self, url, referer=None, tries=2):
        last = None
        for _ in range(max(1, tries)):
            headers = dict(self.headers)
            headers['Referer'] = referer or (HOST + '/')
            try:
                raw = urllib.request.urlopen(
                    urllib.request.Request(url, headers=headers), timeout=20).read()
                raw = self._decompress(raw)
            except Exception as exc:
                last = exc
                time.sleep(0.25)
                continue
            for enc in ENCODINGS:
                try:
                    text = raw.decode(enc)
                except Exception:
                    continue
                if text and text.strip():
                    return text
            if raw:
                return raw.decode('utf-8', 'ignore')
        raise last if last else RuntimeError('request failed')

    @staticmethod
    def _url(href):
        href = str(href or '').strip()
        if href.startswith('//'):
            return HOST.split('://')[0] + ':' + href
        if href.startswith('http'):
            return href
        return urllib.parse.urljoin(HOST + '/', href)

    @staticmethod
    def _chap_no(url):
        m = re.search(r'/(\d+)\.html', str(url or ''))
        return int(m.group(1)) if m else 0

    @staticmethod
    def _content_block(page):
        """按 div 嵌套深度截取 div#content，避免内层标签提前截断"""
        m = re.search(r'<div[^>]+id=[\'"]content[\'"][^>]*>', page or '')
        if not m:
            return ''
        start, depth, i = m.end(), 1, m.end()
        while i < len(page):
            open_at = page.find('<div', i)
            close_at = page.find('</div>', i)
            if close_at < 0:
                break
            if 0 <= open_at < close_at:
                depth += 1
                i = open_at + 4
            else:
                depth -= 1
                if depth == 0:
                    return page[start:close_at][:60000]
                i = close_at + 6
        return page[start:start + 60000]

    def _format(self, body):
        body = SCRIPT_RE.sub('', body or '')
        body = re.sub(r'(?i)<br\s*/?>', '\n', body)
        body = re.sub(r'(?i)</p\s*>', '\n', body)
        body = html_mod.unescape(TAG_RE.sub('', body))
        out = []
        for line in body.split('\n'):
            line = re.sub(r'[\u3000\xa0\x00-\x1f]+', ' ', line).strip()
            if not line or len(line) <= 2:
                continue
            if line.startswith('http') or re.match(r'^www\.', line, re.I):
                continue
            if NOISE_RE.search(line) and len(line) < 60:
                continue
            out.append('\u3000\u3000' + line)
        return '\n'.join(out)

    # ---------- 封面 ----------

    def _cover(self, vod_id):
        """封面按站点固定规则由书籍 ID 推导，避免依赖列表页零散 img 标签"""
        vid = str(vod_id or '')
        if vid.startswith('http'):
            parts = urllib.parse.urlsplit(vid)
            base, path = '%s://%s' % (parts.scheme, parts.netloc), parts.path
        else:
            base, path = COVER_BASE, vid
        m = re.search(r'(\d+)_(\d+)', path)
        if not m:
            return ''
        a, b = m.group(1), m.group(2)
        return '%s/files/article/image/%s/%s/%ss.jpg' % (base, a, b, b)

    def _cover_url(self, url):
        """sinaimg 等第三方图床壳端直连 403，改走本地代理；其余保持直连"""
        url = str(url or '')
        if not url:
            return ''
        if self.img_base and ('sinaimg.cn' in url or '/cover/' in url):
            return self.img_base + _b64enc(url)
        return url

    @staticmethod
    def _prefer_direct(url):
        """站点 /cover/<base64> 是第三方图床的代理地址；阅文图床不带 Referer 也能取，直连更稳"""
        url = str(url or '')
        if '/cover/' not in url:
            return url
        b64 = url.split('/cover/')[-1]
        try:
            raw = base64.b64decode(b64 + '=' * (-len(b64) % 4)).decode('utf-8', 'ignore')
        except Exception:
            return url
        if raw.startswith('http') and re.match(r'^[\w.-]+\.[a-z]{2,}$', raw.split('/')[2], re.I):
            return raw.replace('http://', 'https://', 1)   # 原图交给本地图片代理代取
        return url

    def _book_cover(self, page, vod_id):
        m = FMIMG_RE.search(page or '')
        if m:
            return self._cover_url(self._prefer_direct(self._url(m.group(1))))
        return self._cover_url(self._cover(vod_id))

    # ---------- 列表与章节 ----------

    def _enrich_covers(self, items, limit=12):
        """列表封面补抓：老书可用推导地址，新书封面只在书页 #fmimg 里，按批并发取并缓存"""
        if not items:
            return items
        head = items[:min(limit, len(items))]
        pending = [it for it in head if it['vod_id'] not in self._cover_cache]

        def work(item):
            vod_id = item['vod_id']
            url = vod_id if vod_id.startswith('http') else HOST + vod_id
            cover = ''
            try:
                cover = self._book_cover(self._get(url, referer=HOST + '/'), vod_id)
            except Exception:
                cover = ''
            self._cover_cache[vod_id] = cover

        if pending:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(work, pending))
            # 失败项再补一次，站点偶尔对并发请求回 5xx
            retry = [it for it in pending if not self._cover_cache.get(it['vod_id'])]
            for item in retry:
                work(item)
        for item in head:
            cover = self._cover_cache.get(item['vod_id']) or ''
            if cover:
                item['vod_pic'] = cover
        return items

    def _books(self, page_html):
        out, seen = [], set()
        for host, path, name in BOOK_HREF_RE.findall(page_html or ''):
            title = _safe(name, 40)
            vod_id = (host + path) if (BOOK_ABS and host) else path
            if not title or vod_id in seen:
                continue
            seen.add(vod_id)
            out.append({'vod_id': vod_id, 'vod_name': title,
                        'vod_pic': self._cover(vod_id), 'vod_remarks': ''})
        return out

    def _chapters(self, page):
        """只取"正文"目录块，输出 (标题, 绝对地址)，跳过异常条目"""
        m = re.search(r'正文\s*</dt>', page or '') or re.search(r'>正文<', page or '')
        scope = page[m.end():] if m else (page or '')
        pairs = CHAPTER_RE.findall(scope)
        if not pairs:
            pairs = []
            for href in re.findall(r'href=[\'"]([^\'"]*/\d+\.html)[\'"]', scope):
                pairs.append((href, '章节%d' % (len(pairs) + 1)))
        chapters, seen = [], set()
        for href, name in pairs:
            href = str(href or '').strip()
            if not href or href.startswith('javascript'):
                continue
            url = self._url(href)
            if not url.startswith('http'):
                continue
            title = _safe(name, 40)
            if not title:
                title = '第%d章' % (len(chapters) + 1)
            if url in seen:
                continue
            seen.add(url)
            chapters.append((url, title))
        return chapters

    @staticmethod
    def _summary(page):
        info = {'author': '', 'intro': ''}
        m = re.search(r'作\s*者[:：]\s*(?:<[^>]+>)?\s*([^<\n]{1,20})', page or '')
        if m:
            info['author'] = _safe(m.group(1), 20)
        m = re.search(r'<div[^>]+id=[\'"]intro[\'"][^>]*>(.*?)</div>', page or '', re.S)
        if m:
            info['intro'] = _safe(m.group(1), 300)
        return info

    def _empty_vod(self, vod_id=''):
        return {'vod_id': str(vod_id or ''), 'vod_name': '', 'vod_pic': self._cover(vod_id),
                 'vod_play_from': '小说阅读', 'vod_play_url': '', 'vod_player': 'novel',
                 'vod_content': '', 'vod_remarks': ''}

    # ---------- 六接口 ----------

    def homeContent(self, filter):
        cls = [{'type_id': p, 'type_name': n} for p, n in CATS]
        books = []
        try:
            books = self._books(self._get(HOST + '/'))
        except Exception:
            books = []
        if not books:
            try:
                books = self._books(self._get(HOST + CATS[0][0], referer=HOST + '/'))
            except Exception:
                books = []
        return {'class': cls, 'list': self._enrich_covers(books), 'filters': {}}

    def homeVideoContent(self):
        try:
            books = self._books(self._get(HOST + '/'))
        except Exception:
            books = []
        if not books:
            try:
                books = self._books(self._get(HOST + CATS[0][0], referer=HOST + '/'))
            except Exception:
                books = []
        return {'list': self._enrich_covers(books[:24])}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page_no = int(str(pg))
            if page_no < 1:
                page_no = 1
        except Exception:
            page_no = 1
        path = str(tid or '').strip()
        if not path or path == 'None':
            path = CATS[0][0]
        if not path.startswith('/'):
            path = '/' + path
        m = re.match(r'^(.*?)\d+_\d+\.html$', path)   # 分类分页地址统一回落到裸分类页
        url = m.group(1) if m else path
        try:
            all_items = self._books(self._get(HOST + url, referer=HOST + '/'))
        except Exception:
            all_items = []
        if not all_items:
            try:
                all_items = self._books(self._get(HOST + url, referer=HOST + '/'))
            except Exception:
                all_items = []
        total = len(all_items)
        start = (page_no - 1) * PAGE_SIZE
        items = all_items[start:start + PAGE_SIZE]
        return {'page': page_no, 'pagecount': max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE),
                 'limit': len(items), 'total': total,
                 'list': self._enrich_covers(items)}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vod_id = str(raw or '').strip()
        if not vod_id or vod_id == 'None':
            return {'list': [self._empty_vod()]}
        book_url = vod_id if vod_id.startswith('http') else HOST + (
            vod_id if vod_id.startswith('/') else '/' + vod_id)
        try:
            page = self._get(book_url, referer=HOST + '/')
        except Exception:
            return {'list': [self._empty_vod(vod_id)]}
        try:
            info = self._empty_vod(vod_id)
            h1 = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
            if h1:
                info['vod_name'] = _safe(h1.group(1), 40)
            if not info['vod_name']:
                t = re.search(r'<title>(.*?)</title>', page, re.S)
                if t:
                    info['vod_name'] = _safe(re.sub(r'[_-].*$', '', t.group(1)), 40)
            summary = self._summary(page)
            info['vod_remarks'] = summary['author']
            info['vod_content'] = summary['intro']
            info['vod_pic'] = self._book_cover(page, vod_id)
            if info['vod_pic']:
                self._cover_cache[vod_id] = info['vod_pic']
            chapters = self._chapters(page)
            if chapters:
                info['vod_play_url'] = '#'.join('%s$%s' % (t, u) for u, t in chapters)
            else:
                # 没有任何章节时给一条占位，避免壳端拿到空播放列表
                info['vod_play_url'] = '暂无章节$' + book_url
            return {'list': [info]}
        except Exception:
            return {'list': [self._empty_vod(vod_id)]}

    def searchContent(self, key, quick=False, pg='1'):
        keyword = str(key or '').strip()
        items = []
        if not keyword:
            return {'page': 1, 'pagecount': 0, 'limit': 0, 'total': 0, 'list': []}
        try:
            if SEARCH_KIND == 'scan':
                needle = keyword.lower()
                seen = set()
                for path, _ in CATS:
                    try:
                        books = self._books(self._get(HOST + path, referer=HOST + '/'))
                    except Exception:
                        books = []
                    for item in books:
                        if item['vod_id'] in seen:
                            continue
                        if needle in item['vod_name'].lower():
                            seen.add(item['vod_id'])
                            items.append(item)
            else:
                url = HOST + SEARCH_PATH.format(q=urllib.parse.quote(keyword))
                items = self._books(self._get(url, referer=HOST + '/'))
        except Exception:
            items = []
        return {'page': 1, 'pagecount': max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE),
                 'limit': len(items), 'total': len(items),
                 'list': self._enrich_covers(items, limit=12)}

    def playerContent(self, flag, id, vipFlags=None):
        url = self._url(id)
        page = ''
        try:
            page = self._get(url, referer=HOST + '/')
        except Exception:
            page = ''
        title = ''
        try:
            m = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S) or \
                re.search(r'<title>(.*?)</title>', page, re.S)
            if m:
                title = _safe(re.sub(r'[_-].*$', '', m.group(1)), 40)
        except Exception:
            title = ''
        try:
            body = self._content_block(page)
            content = self._format(body) if body else ''
        except Exception:
            content = ''
        if len(content) < 20:
            content = '本章正文抓取失败：站点未返回正文，或该章节已下架。'
        payload = 'novel://' + json.dumps(
            {'title': title or '正文', 'content': content}, ensure_ascii=False)
        if not self._validate_media(payload):
            payload = 'novel://' + json.dumps(
                {'title': title or '正文', 'content': '本章正文解析校验未通过，请稍后重试。'},
                ensure_ascii=False)
        return {'parse': 0, 'playUrl': '', 'url': payload, 'header': json.dumps(self.headers)}

    @staticmethod
    def _validate_media(payload):
        """交付门禁：novel:// 必须是可解析 JSON 且含可读正文，等价于文本源的直链校验"""
        text = str(payload or '')
        if not text.startswith('novel://'):
            return False
        try:
            data = json.loads(text[len('novel://'):])
        except Exception:
            return False
        return len(str(data.get('content') or '').strip()) > 20

    def localProxy(self, param):
        return [404, 'text/plain', b'not supported']
