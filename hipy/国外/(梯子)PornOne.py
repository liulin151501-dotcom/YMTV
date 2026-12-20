# -*- coding: utf-8 -*-
import re
import sys
import gzip
import html as html_mod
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


class Spider(BaseSpider):
    def getName(self):
        return 'PornOne'

    def init(self, extend=''):
        self.host = 'https://pornone.com'
        self.ua = ('Mozilla/5.0 (Linux; Android 13; Redmi K70) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0 Mobile Safari/537.36')
        self.headers = {'User-Agent': self.ua, 'Referer': self.host + '/'}
        self.classes_cache = None

    # ---------- 基础工具 ----------
    def _unescape(self, s):
        if not s:
            return ''
        return html_mod.unescape(s).replace('\xa0', ' ')

    def _clean(self, s):
        s = self._unescape(s or '')
        s = re.sub(r'<[^>]+>', '', s)
        return re.sub(r'\s+', ' ', s).strip()

    def fetch(self, url):
        data = b''
        try:
            req = urllib.request.Request(url, headers=self.headers)
            r = urllib.request.urlopen(req, timeout=25)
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

    def _parse_cards(self, html):
        videos = []
        seen = set()
        # 卡片：<a href="https://pornone.com/{分区}/{slug}/{id}/#r{n}" class="... videocard ...">
        pat = re.compile(
            r'<a href="https://pornone\.com/([^"]+?)/(\d+)/(?:#r\d+)?" '
            r'class="[^"]*videocard[^"]*">')
        pos = [m for m in pat.finditer(html or '')]
        for idx, m in enumerate(pos):
            vid = m.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            end = pos[idx + 1].start() if idx + 1 < len(pos) else m.start() + 4500
            seg = html[m.start():min(end, m.start() + 4500)]
            im = re.search(r'<img[^>]+class="[^"]*thumbimg[^"]*"[^>]*>', seg)
            pic, title = '', ''
            if im:
                tag = im.group(0)
                sm = re.search(r'src="(https://th-[^"]+?\.jpg)"', tag)
                pic = sm.group(1) if sm else ''
                am = re.search(r'alt="([^"]*)"', tag)
                title = am.group(1) if am else ''
            if not title:
                tm = re.search(r'videotitle[^>]*>([^<]+)', seg)
                title = tm.group(1) if tm else ''
            dm = re.search(r'durlabel">(?:<[^>]+>)?\s*([0-9]+:[0-9]{2}(?::[0-9]{2})?)', seg)
            videos.append({
                'vod_id': '%s/%s' % (m.group(1), vid),
                'vod_name': self._clean(title),
                'vod_pic': pic,
                'vod_remarks': dm.group(1) if dm else '',
            })
        return videos

    def _has_next(self, html, pg):
        return ('/%d/' % (pg + 1)) in (html or '') and 'rel="next"' in (html or '')

    def _result(self, html, pg):
        videos = self._parse_cards(html)
        pagecount = pg + 1 if self._has_next(html, pg) else pg
        return {'list': videos, 'page': pg, 'pagecount': pagecount,
                'limit': 12, 'total': pagecount * 12}

    # ---------- 接口 ----------
    def _classes(self):
        if self.classes_cache is not None:
            return self.classes_cache
        classes = []
        seen = set()
        html = self.fetch(self.host + '/categories/')
        for m in re.finditer(
                r'<a href="(/[a-z0-9-]+/)" class="popbop relative[^"]*">(.*?)</a>',
                html or '', re.S):
            slug = m.group(1).strip('/')
            nm = re.search(r'<p[^>]*>([^<]+)</p>', m.group(2))
            name = self._clean(nm.group(1)) if nm else ''
            if not name or slug in seen:
                continue
            if re.fullmatch(r'\d+p|4k|18usc2257', slug):
                continue
            seen.add(slug)
            classes.append({'type_id': slug, 'type_name': name})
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
        url = '%s/%s/' % (self.host, tid) if pg == 1 else \
            '%s/%s/%d/' % (self.host, tid, pg)
        return self._result(self.fetch(url), pg)

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        q = urllib.parse.quote(key)
        url = '%s/search?q=%s' % (self.host, q) if pg == 1 else \
            '%s/search/%d?q=%s' % (self.host, pg, q)
        return self._result(self.fetch(url), pg)

    def _mp4s(self, html):
        # 播放页里的 vid2 直链 mp4（签名约 2 小时），按高度从高到低
        found = {}
        for u in re.findall(r'https://s\d+\.pornone\.com/vid2/[^"\']+?\.mp4\?lang=en',
                            html or ''):
            hm = re.search(r'_(\d+)x(\d+)_(\d+)k\.mp4', u)
            h = int(hm.group(2)) if hm else 0
            label = ('%sx%s' % (hm.group(1), hm.group(2))) if hm else '默认'
            if h not in found:
                found[h] = (label, u)
        return [{'q': found[h][0], 'url': found[h][1]}
                for h in sorted(found, reverse=True)]

    def detailContent(self, ids):
        path = str(ids[0]).strip('/')
        page_url = '%s/%s/' % (self.host, path)
        html = self.fetch(page_url)
        name, pic = '', ''
        if html:
            tm = re.search(r'og:title" content="([^"]+)"', html)
            if not tm:
                tm = re.search(r'<title>([^<]+)</title>', html)
            name = self._clean(tm.group(1)) if tm else ''
            name = re.sub(r'\s*[—–-]\s*PornOne.*$', '', name).strip()
            pm = re.search(r'og:image" content="([^"]+)"', html)
            pic = pm.group(1) if pm else ''
        mp4s = self._mp4s(html) if html else []
        if mp4s:
            froms = ['MP4']
            urls = ['#'.join('%s$%s@q=%s' % (v['q'], page_url, v['q'])
                             for v in mp4s)]
        else:
            froms, urls = ['播放'], [page_url]
        vod = {
            'vod_id': path,
            'vod_name': name,
            'vod_pic': pic,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    def playerContent(self, flag, id, vipFlags):
        page_url, want_q = id, ''
        if '@q=' in id:
            page_url, want_q = id.rsplit('@q=', 1)
        html = self.fetch(page_url)
        mp4s = self._mp4s(html) if html else []
        url = ''
        for v in mp4s:
            if v['q'] == want_q:
                url = v['url']
                break
        if not url and mp4s:
            url = mp4s[0]['url']
        if url:
            return {'parse': 0, 'jx': 0, 'url': url,
                    'header': {'User-Agent': self.ua, 'Referer': page_url}}
        return {'parse': 1, 'jx': 1, 'url': page_url,
                'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
