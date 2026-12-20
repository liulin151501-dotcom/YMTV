# -*- coding: utf-8 -*-
import re
import sys
import gzip
import urllib.request
import urllib.parse
import urllib.error
import http.cookiejar

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider:
        def __init__(self):
            pass


class Spider(BaseSpider):
    def getName(self):
        return 'SweetPorno'

    def init(self, extend=''):
        self.host = 'https://so.sweetpornos.com'
        self.ua = ('Mozilla/5.0 (Linux; Android 13; Redmi K70) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0 Mobile Safari/537.36')
        self.headers = {'User-Agent': self.ua, 'Referer': self.host + '/'}
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj))
        self.classes_cache = None

    # ---------- 基础工具 ----------
    def _unescape(self, s):
        if not s:
            return ''
        s = (s.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
             .replace('&quot;', '"').replace('&#039;', "'").replace('&apos;', "'")
             .replace('&nbsp;', ' '))
        return re.sub(r'&#(\d+);', lambda m: chr(int(m.group(1))), s)

    def _clean(self, s):
        s = self._unescape(s or '')
        s = re.sub(r'<[^>]+>', '', s)
        return re.sub(r'\s+', ' ', s).strip()

    def fetch(self, url):
        try:
            req = urllib.request.Request(url, headers=self.headers)
            with self.opener.open(req, timeout=20) as r:
                data = r.read()
            if data[:2] == b'\x1f\x8b':
                data = gzip.decompress(data)
            return data.decode('utf-8', 'ignore')
        except Exception:
            return ''

    def _parse_cards(self, html):
        videos = []
        seen = set()
        pat = re.compile(
            r'href="(?:https://so\.sweetpornos\.com)?/video/(\d+/[^"]+?)/"\s+'
            r'title="([^"]*)"\s+class="thumb-link"')
        for m in pat.finditer(html or ''):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            tail = html[m.end():m.end() + 1800]
            pm = re.search(r'<img class="thumb-img[^"]*"[^>]*src="([^"]+)"', tail)
            if not pm:
                pm = re.search(r'(https://so\.sweetpornos\.com/contents/videos_screenshots/[^"]+\.jpg)', tail)
            dm = re.search(r'#icon-clock"></use>\s*</svg>\s*<span class="value">([^<]+)</span>', tail)
            videos.append({
                'vod_id': vid,
                'vod_name': self._clean(m.group(2)),
                'vod_pic': self._unescape(pm.group(1)) if pm else '',
                'vod_remarks': self._clean(dm.group(1)) if dm else '',
            })
        return videos

    def _max_page(self, html):
        pages = [int(x) for x in re.findall(r'from:(\d+)', html or '')]
        pages += [int(x) for x in re.findall(r'from_videos\+from_albums:(\d+)', html or '')]
        return max(pages) if pages else 0

    def _async_page(self, base_url, block_id, pg, extra=''):
        # KVS 列表块的 ajax 翻页：from=页码
        url = ('%s?mode=async&function=get_block&block_id=%s&from=%d%s'
               % (base_url, block_id, pg, extra))
        return self.fetch(url)

    # ---------- 接口 ----------
    def _classes(self):
        if self.classes_cache is not None:
            return self.classes_cache
        classes = []
        seen = set()
        html = self.fetch(self.host + '/categories/')
        for m in re.finditer(
                r'href="https://so\.sweetpornos\.com/categories/([a-z0-9-]+)/"\s+'
                r'title="([^"]+)"\s+class="thumb-link"', html or ''):
            slug, name = m.group(1), self._clean(m.group(2))
            if slug in seen or not name:
                continue
            seen.add(slug)
            classes.append({'type_id': slug, 'type_name': name})
        self.classes_cache = classes
        return classes

    def homeContent(self, filter):
        html = self.fetch(self.host + '/')
        return {'class': self._classes(), 'list': self._parse_cards(html)}

    def homeVideoContent(self):
        html = self.fetch(self.host + '/')
        return {'list': self._parse_cards(html)}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg)
        base = '%s/categories/%s/' % (self.host, tid)
        if pg <= 1:
            html = self.fetch(base)
        else:
            html = self._async_page(
                base, 'list_videos_common_videos_list', pg, '&sort_by=post_date')
        videos = self._parse_cards(html)
        pagecount = self._max_page(html) or pg
        return {'list': videos, 'page': pg, 'pagecount': pagecount,
                'limit': 24, 'total': pagecount * 24}

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        base = '%s/search/%s/' % (self.host, urllib.parse.quote(key))
        if pg <= 1:
            html = self.fetch(base)
        else:
            # 搜索块翻页：data-parameters 里的 from_videos+from_albums 是合并写法，
            # 站方 JS 会把它拆成 from_videos=N&from_albums=N 两个参数，且必须带 q
            url = ('%s?mode=async&function=get_block'
                   '&block_id=list_videos_videos_list_search_result'
                   '&q=%s&category_ids=&sort_by=&from_videos=%d&from_albums=%d'
                   % (base, urllib.parse.quote(key), pg, pg))
            html = self.fetch(url)
        videos = self._parse_cards(html)
        pagecount = self._max_page(html) or (pg + 1 if len(videos) >= 24 else pg)
        return {'list': videos, 'page': pg, 'pagecount': pagecount,
                'limit': 24, 'total': pagecount * 24}

    def detailContent(self, ids):
        vid = str(ids[0])
        num = vid.split('/')[0]
        # 播放页地址带 slug 且无 slug 会 404，vod_id 里存的是「数字/slug」全路径
        page_url = '%s/video/%s/' % (self.host, vid)
        html = self.fetch(page_url)
        name, pic = '', ''
        if html:
            tm = re.search(r'og:title" content="([^"]+)"', html)
            name = self._clean(tm.group(1)) if tm else ''
            pm = re.search(r'og:image" content="([^"]+)"', html)
            pic = self._unescape(pm.group(1)) if pm else ''
        quals = self._qualities(html, num) if html else []
        froms, urls = [], []
        if quals:
            froms.append('播放')
            eps = []
            for qname, _qurl in quals:
                eps.append('%s$%s@q=%s' % (qname, page_url, qname))
            urls.append('#'.join(eps))
        else:
            froms.append('播放')
            urls.append('默认$%s' % page_url)
        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    def _qualities(self, html, vid):
        # 各清晰度的 get_file 地址只认「下载菜单」里的那批 hash：
        # flashvars(video_url/video_alt_url) 的 hash 直请求会 404，
        # 下载菜单的 hash 才会 302 到签名地址（浏览器与本机均实测）。
        found = {}
        for m in re.finditer(r'href="([^"]*download_filename[^"]*)"', html or ''):
            href = m.group(1).split('?')[0]
            qm = re.match(
                r'https://so\.sweetpornos\.com/get_file/1/[a-f0-9]+/\d+/%s/%s(?:_(\d+)p)?\.mp4/$'
                % (re.escape(vid), re.escape(vid)), href)
            if qm:
                q = ('%sp' % qm.group(1)) if qm.group(1) else '原始'
                found.setdefault(q, href)
        if not found:
            pat2 = re.compile(
                r'(https://so\.sweetpornos\.com/get_file/1/[a-f0-9]+/\d+/%s/%s(?:_(\d+)p)?\.mp4/)'
                % (re.escape(vid), re.escape(vid)))
            for m in pat2.finditer(html or ''):
                q = ('%sp' % m.group(2)) if m.group(2) else '原始'
                found.setdefault(q, m.group(1))
        order = ['720p', '1080p', '480p', '原始', '360p', '240p']
        return [(q, found[q]) for q in order if q in found]

    def playerContent(self, flag, id, vipFlags):
        page_url = id
        want = ''
        if '@q=' in id:
            page_url, want = id.split('@q=', 1)
        html = self.fetch(page_url)
        vidm = re.search(r'/video/(\d+)/', page_url)
        quals = self._qualities(html, vidm.group(1)) if (html and vidm) else []
        url = ''
        if quals:
            picked = dict(quals)
            url = picked.get(want) or quals[0][1]
        if url:
            return {'parse': 0, 'jx': 0, 'url': url,
                    'header': {'User-Agent': self.ua, 'Referer': page_url}}
        return {'parse': 1, 'jx': 1, 'url': page_url,
                'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
