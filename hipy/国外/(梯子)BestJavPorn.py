# -*- coding: utf-8 -*-
import re
import sys
import json
import gzip
import base64
import html as html_mod
import http.cookiejar
import urllib.request
import urllib.parse
import urllib.error

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider:
        def __init__(self):
            pass


# 播放链（2026-10-23 逆向，cast.js ver 8.2.0 / 播放页 main.js）：
# 帖子页 data-mpu --RC4(每片密钥)--> base64 --> 解码 = sources token
# POST /api/play/ 得 data/reserve --同样 unwrap--> 播放页地址
# 播放页 data-config --RC4(反转 base64(base64(片码)+盐))--> 播放列表 JSON
# 每片密钥 = 反转 base64("{video_id}_0x58fe15")，与片码密钥同构
PLAY_SALT = '0x58fe15'
CONFIG_SALT = '_0x59a0e4'


def _play_key(video_id):
    raw = base64.b64encode(
        ('%s_%s' % (video_id, PLAY_SALT)).encode()).decode()
    return raw[::-1]


def _rc4(key, data):
    kb = [ord(c) for c in key] if isinstance(key, str) else list(key)
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + kb[i % len(kb)]) & 0xff
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for b in data:
        i = (i + 1) & 0xff
        j = (j + s[i]) & 0xff
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) & 0xff])
    return bytes(out)


def _unwrap(b64data, key):
    """cast.js 的包装格式：base64( RC4(每片密钥, base64(载荷)) )。"""
    return base64.b64decode(_rc4(key, base64.b64decode(b64data)))


class Spider(BaseSpider):
    def getName(self):
        return 'BestJavPorn'

    def init(self, extend=''):
        self.host = 'https://www.bestjavporn.com'
        self.ua = ('Mozilla/5.0 (Linux; Android 13; Redmi K70) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0 Mobile Safari/537.36')
        self.headers = {'User-Agent': self.ua, 'Referer': self.host + '/'}
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj))
        self.classes_cache = None

    # ---------- 基础工具 ----------
    def _clean(self, s):
        s = html_mod.unescape(s or '')
        s = re.sub(r'<[^>]+>', '', s)
        return re.sub(r'\s+', ' ', s).strip()

    def fetch(self, url, referer='', timeout=20):
        headers = dict(self.headers)
        if referer:
            headers['Referer'] = referer
        data = b''
        try:
            req = urllib.request.Request(url, headers=headers)
            r = self.opener.open(req, timeout=timeout)
            try:
                data = r.read()
            finally:
                r.close()
        except urllib.error.HTTPError as e:
            try:
                data = e.read()
            except Exception:
                data = b''
        except Exception:
            return ''
        try:
            if data[:2] == b'\x1f\x8b':
                data = gzip.decompress(data)
            return data.decode('utf-8', 'ignore')
        except Exception:
            return ''

    def post_form(self, url, fields, referer=''):
        headers = dict(self.headers)
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        if referer:
            headers['Referer'] = referer
        try:
            body = urllib.parse.urlencode(fields).encode('utf-8')
            req = urllib.request.Request(url, data=body, headers=headers)
            r = self.opener.open(req, timeout=20)
            try:
                data = r.read()
            finally:
                r.close()
            if data[:2] == b'\x1f\x8b':
                data = gzip.decompress(data)
            return data.decode('utf-8', 'ignore')
        except Exception:
            return ''

    def _probe_media(self, url, referer=''):
        """parse=0 前实测：普通 GET 取首段字节验真身（不用 HEAD/Range）。"""
        headers = {'User-Agent': self.ua}
        if referer:
            headers['Referer'] = referer
        try:
            req = urllib.request.Request(url, headers=headers)
            r = self.opener.open(req, timeout=12)
            try:
                head = r.read(512) or b''
            finally:
                r.close()
        except Exception:
            return False
        low = url.lower().split('?')[0]
        if low.endswith('.m3u8') or low.endswith('.txt'):
            # 有的 CDN 把 HLS 播放列表命名为 master.txt
            return head.lstrip().startswith(b'#EXTM3U')
        if low.endswith('.mp4'):
            return b'ftyp' in head[:16]
        return bool(head) and not head.lstrip().startswith(b'<')

    def _parse_cards(self, html):
        videos = []
        seen = set()
        for block in (html or '').split('<article')[1:]:
            im = re.match(r'\s+id="post-(\d+)"', block)
            if not im:
                continue  # 广告位 article 没有 post-id
            pid = im.group(1)
            if pid in seen:
                continue
            am = re.search(
                r'<a href="(https://www\.bestjavporn\.com/(?:v\d+/)?video/'
                r'([^"/]+)/)"\s+title="([^"]*)"', block)
            if not am:
                continue
            seen.add(pid)
            slug = am.group(2)
            title = self._clean(am.group(3))
            pic = ''
            pm = re.search(r'data-lazy-src="([^"]+)"', block)
            if pm:
                pic = pm.group(1)
            else:
                pm = re.search(r'data-wpsrc="([^"]+)"', block)
                if pm:
                    pic = pm.group(1)
            pic = html_mod.unescape(pic)
            dm = re.search(r'class="duration"[^>]*>(?:<[^>]+>\s*)*'
                           r'([0-9:]+)', block)
            videos.append({
                'vod_id': slug,
                'vod_name': title,
                'vod_pic': pic,
                'vod_remarks': dm.group(1) if dm else '',
            })
        return videos

    def _result(self, html, pg, next_marker):
        has_next = next_marker in (html or '')
        pc = pg + 1 if has_next else pg
        lst = self._parse_cards(html)
        return {'list': lst, 'page': pg, 'pagecount': pc,
                'limit': max(len(lst), 1), 'total': pc * max(len(lst), 1)}

    # ---------- 接口 ----------
    def _classes(self):
        if self.classes_cache is not None:
            return self.classes_cache
        classes = []
        seen = set()
        html = self.fetch(self.host + '/categories/')
        for m in re.finditer(
                r'href="https://www\.bestjavporn\.com/(v\d+/category/'
                r'[a-z0-9\-/]+?)/?"[^>]*>([^<]{1,40})</a>', html or ''):
            tid, name = m.group(1).rstrip('/'), self._clean(m.group(2))
            if tid in seen or not name:
                continue
            seen.add(tid)
            classes.append({'type_id': tid, 'type_name': name})
        if not classes:
            classes = [
                {'type_id': 'v43/category/censored', 'type_name': 'Censored'},
                {'type_id': 'v12/category/censored',
                 'type_name': 'Uncensored'},
                {'type_id': 'v26/category/amateur', 'type_name': 'Amateur'},
                {'type_id': 'v26/category/decensored',
                 'type_name': 'Decensored'},
                {'type_id': 'v10/category/censored/english-subtitle',
                 'type_name': 'English Sub'},
                {'type_id': 'v14/category/chinese-subtitle',
                 'type_name': 'Chinese Sub'},
                {'type_id': 'v2/category/subtitle-indonesia',
                 'type_name': 'SUB Indo'},
            ]
        self.classes_cache = classes
        return classes

    def homeContent(self, filter):
        html = self.fetch(self.host + '/')
        try:
            classes = self._classes()
        except Exception:
            classes = []
        return {'class': classes, 'list': self._parse_cards(html)}

    def homeVideoContent(self):
        html = self.fetch(self.host + '/')
        return {'list': self._parse_cards(html)}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg)
        base = '%s/%s/' % (self.host, str(tid).strip('/'))
        url = base if pg == 1 else '%spage/%d/' % (base, pg)
        html = self.fetch(url)
        return self._result(html, pg, 'page/%d/' % (pg + 1))

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        q = urllib.parse.quote(str(key))
        base = '%s/search/%s/' % (self.host, q)
        url = base if pg == 1 else '%spage/%d/' % (base, pg)
        html = self.fetch(url)
        return self._result(html, pg, 'page/%d/' % (pg + 1))

    # ---------- 详情与播放 ----------
    def detailContent(self, ids):
        slug = str(ids[0]).strip().strip('/')
        if '/video/' in slug:
            slug = slug.split('/video/')[-1].strip('/')
        page_url = '%s/video/%s/' % (self.host, slug)
        html = self.fetch(page_url)
        name, pic = '', ''
        if html:
            tm = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
            if tm:
                name = self._clean(tm.group(1))
            if not name:
                tm = re.search(r'og:title" content="([^"]+)"', html)
                if tm:
                    name = self._clean(tm.group(1))
            pm = re.search(r'itemprop="thumbnailUrl" content="([^"]+)"',
                           html)
            if pm:
                pic = pm.group(1)
            else:
                pm = re.search(r'og:image" content="([^"]+)"', html)
                if pm:
                    pic = pm.group(1)
        vod = {
            'vod_id': slug,
            'vod_name': name,
            'vod_pic': pic,
            'vod_play_from': '正片',
            'vod_play_url': '播放$%s' % page_url,
        }
        return {'list': [vod]}

    def _embed_stream(self, embed_url, page_url):
        """播放页 data-config 解密 -> 播放列表（字符串列表）。"""
        code_m = re.search(r'/p/([A-Za-z0-9]+)', embed_url)
        if not code_m:
            return []
        epage = self.fetch(embed_url, referer=page_url, timeout=15)
        cm = re.search(r'data-config="([^"]+)"', epage or '')
        if not cm:
            return []
        inner = base64.b64encode(
            code_m.group(1).encode()).decode() + CONFIG_SALT
        key2 = base64.b64encode(inner.encode()).decode()[::-1]
        try:
            obj = json.loads(base64.b64decode(
                _rc4(key2, base64.b64decode(cm.group(1)))))
            srcs = json.loads(base64.b64decode(obj['src']))
        except Exception:
            return []
        files = []
        for s in srcs if isinstance(srcs, list) else []:
            f = s.get('file') if isinstance(s, dict) else ''
            if f:
                files.append(f)
        return files

    def _resolve_play(self, page_url):
        """帖子页 -> /api/play/ -> 各候选播放页 -> 探活选址。

        返回 (探活通过的直链, 首个播放页, 首个直链)；缺项为空串。
        """
        html = self.fetch(page_url)
        mm = re.search(r'data-mpu="([^"]+)"', html or '')
        vm = re.search(r'video_ver="(\d+)"', html or '')
        im = re.search(r'video-id="(\d+)"', html or '')
        if not mm or not im:
            return '', '', ('', '')
        key = _play_key(im.group(1))
        try:
            token = _unwrap(mm.group(1), key).decode('latin1')
        except Exception:
            return '', '', ('', '')
        raw = self.post_form(
            self.host + '/api/play/',
            {'sources': token, 'ver': vm.group(1) if vm else '2'},
            referer=page_url)
        try:
            resp = json.loads(raw)
        except Exception:
            return '', '', ('', '')
        if not resp.get('status'):
            return '', '', ('', '')
        payloads = [resp.get('data')]
        try:
            reserve = json.loads(_unwrap(resp.get('reserve') or b'', key))
            if isinstance(reserve, list):
                payloads += [e.get('data') for e in reserve
                             if isinstance(e, dict)]
        except Exception:
            pass
        first_stream, first_embed, first_stream_embed = '', '', ''
        tried = 0
        for payload in payloads:
            if not payload or tried >= 5:
                continue
            tried += 1
            try:
                embed = _unwrap(payload, key).decode('latin1').strip()
            except Exception:
                continue
            if embed.startswith('//'):
                embed = 'https:' + embed
            if not embed.startswith('http'):
                continue
            if not first_embed:
                first_embed = embed
            for f in self._embed_stream(embed, page_url):
                if not first_stream:
                    first_stream, first_stream_embed = f, embed
                if self._probe_media(f, referer=embed):
                    return f, embed, (first_stream, first_stream_embed)
        return '', first_embed, (first_stream, first_stream_embed)

    def playerContent(self, flag, id, vipFlags):
        url = str(id)
        header = {'User-Agent': self.ua, 'Referer': self.host + '/'}
        if '.m3u8' in url or '.mp4' in url:
            return {'parse': 0, 'jx': 0, 'url': url, 'header': header}
        probed, embed, (any_stream, any_embed) = self._resolve_play(url)
        if probed:
            return {'parse': 0, 'jx': 0, 'url': probed,
                    'header': {'User-Agent': self.ua,
                               'Referer': embed or self.host + '/'}}
        if embed:
            # 直链都探不活：退回真实播放页让壳嗅探
            return {'parse': 1, 'jx': 1, 'url': embed, 'header': header}
        if any_stream:
            return {'parse': 0, 'jx': 0, 'url': any_stream,
                    'header': {'User-Agent': self.ua,
                               'Referer': any_embed or self.host + '/'}}
        return {'parse': 1, 'jx': 1, 'url': url, 'header': header}
