# -*- coding: utf-8 -*-
import re
import sys
import json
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
        return '色情探针'

    def init(self, extend=''):
        self.host = 'https://pornprobe.com'
        self.ph = 'https://www.pornhub.com'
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

    def fetch(self, url, referer=None):
        data = b''
        try:
            headers = dict(self.headers)
            if referer:
                headers['Referer'] = referer
            req = urllib.request.Request(url, headers=headers)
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

    def _main_seg(self, html):
        # 页面里混着侧栏小部件的同款卡片，只认正文区：
        # 从 id="content" 起、到分页块为止
        html = html or ''
        i = html.find('id="content"')
        if i < 0:
            i = html.find('<main')
        seg = html[i:] if i >= 0 else html
        j = seg.find('class="pagination')
        if j > 0:
            seg = seg[:j]
        return seg

    def _parse_cards(self, html):
        videos = []
        seen = set()
        seg = self._main_seg(html)
        for block in seg.split('<article')[1:]:
            pm = re.search(r'href="(https://pornprobe\.com/[^"]+?\.html/)"', block)
            tm = re.search(r'entry-header">\s*<span>([^<]+)</span>', block)
            if not pm or not tm:
                continue
            path = pm.group(1)[len('https://pornprobe.com/'):-1]
            if path in seen:
                continue
            seen.add(path)
            im = re.search(r'data-main-thumb="([^"]+)"', block)
            dm = re.search(r'class="duration">(?:<[^>]+>)*\s*([0-9:]+)', block)
            videos.append({
                'vod_id': path,
                'vod_name': self._clean(tm.group(1)),
                'vod_pic': self._unescape(im.group(1)) if im else '',
                'vod_remarks': dm.group(1) if dm else '',
            })
        return videos

    def _pagecount(self, html, pg):
        # 分页块里有下一页链接就还有下一页
        i = (html or '').find('class="pagination')
        tail = html[i:i + 3000] if i >= 0 else ''
        return pg + 1 if ('/page/%d/' % (pg + 1)) in tail else pg

    def _result(self, html, pg, limit):
        return {'list': self._parse_cards(html), 'page': pg,
                'pagecount': self._pagecount(html, pg),
                'limit': limit, 'total': self._pagecount(html, pg) * limit}

    # ---------- 接口 ----------
    def _classes(self):
        if self.classes_cache is not None:
            return self.classes_cache
        classes = []
        seen = set()
        html = self.fetch(self.host + '/%e8%a7%86%e9%a2%91%e7%b1%bb%e5%88%ab/')
        for m in re.finditer(
                r'href="https://pornprobe\.com/category/([a-z0-9-]+)/"[^>]*>([^<]*)</a>',
                html or ''):
            slug, name = m.group(1), self._clean(m.group(2))
            if slug in seen or not name:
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
        url = '%s/category/%s/' % (self.host, tid) if pg == 1 else \
            '%s/category/%s/page/%d/' % (self.host, tid, pg)
        return self._result(self.fetch(url), pg, 40)

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        q = urllib.parse.quote(key)
        url = '%s/?s=%s' % (self.host, q) if pg == 1 else \
            '%s/page/%d/?s=%s' % (self.host, pg, q)
        return self._result(self.fetch(url), pg, 20)

    # ---------- 详情与播放（内嵌 PornHub 播放器） ----------
    def _media_defs(self, html):
        i = (html or '').find('"mediaDefinitions"')
        if i < 0:
            return []
        j = html.find('[', i)
        if j < 0:
            return []
        depth = 0
        end = None
        in_str = False
        esc = False
        for k in range(j, len(html)):
            ch = html[k]
            if in_str:
                if esc:
                    esc = False
                elif ch == '\\':
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    end = k + 1
                    break
        if not end:
            return []
        try:
            items = json.loads(html[j:end])
        except Exception:
            return []
        out = []
        for it in items:
            u = it.get('videoUrl') or ''
            if not u or '/video/get_media' in u:
                continue
            q = str(it.get('quality') or '')
            out.append({'q': (q + 'p') if q.isdigit() else (q or '默认'),
                        'url': u,
                        'type': 'hls' if (it.get('format') == 'hls' or 'm3u8' in u) else 'mp4'})
        return out

    def _embed_of(self, html):
        # 播放器 iframe：站内帖子分别内嵌 PornHub / XVideos
        m = re.search(r'<iframe[^>]+src="(https://www\.pornhub\.com/embed/[^"]+)"',
                      html or '')
        if m:
            return 'ph', m.group(1)
        m = re.search(r'<iframe[^>]+src="(https://www\.xvideos\.com/embedframe/[^"]+)"',
                      html or '')
        if m:
            return 'xv', m.group(1)
        m = re.search(r'video-player">.*?<iframe[^>]+src="([^"]+)"',
                      html or '', re.S)
        if m:
            return 'web', m.group(1)
        return '', ''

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
            name = re.sub(r'\s*[–—-]\s*色情探针.*$', '', name).strip()
            pm = re.search(r'og:image" content="([^"]+)"', html)
            pic = self._unescape(pm.group(1)) if pm else ''
        kind, embed = self._embed_of(html) if html else ('', '')
        froms, urls = [], []
        if kind == 'ph':
            defs = self._media_defs(self.fetch(embed, referer=page_url))
            order = ['2160p', '1440p', '1080p', '720p', '480p', '360p', '240p']
            for typ, label in (('mp4', 'MP4'), ('hls', 'HLS')):
                group = [d for d in defs if d['type'] == typ]
                group.sort(key=lambda d: order.index(d['q']) if d['q'] in order else 99)
                if group:
                    froms.append(label)
                    urls.append('#'.join(
                        '%s$%s@q=%s@t=%s' % (d['q'], embed, d['q'], typ)
                        for d in group))
            if not froms:
                froms, urls = ['播放'], [embed]
        elif kind == 'xv':
            xv = self._xv_urls(self.fetch(embed, referer=page_url))
            if xv.get('hls'):
                froms.append('HLS')
                urls.append('默认$%s@q=默认@t=hls' % embed)
            mp4_eps = []
            if xv.get('high'):
                mp4_eps.append('高清$%s@q=高清@t=mp4' % embed)
            if xv.get('low') and xv.get('low') != xv.get('high'):
                mp4_eps.append('标清$%s@q=标清@t=mp4' % embed)
            if mp4_eps:
                froms.append('MP4')
                urls.append('#'.join(mp4_eps))
            if not froms:
                froms, urls = ['播放'], [embed]
        elif embed:
            froms, urls = ['播放'], [embed]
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

    def _xv_urls(self, html):
        # XVideos 嵌入页里的播放器配置：HLS + 高/标清 mp4
        out = {}
        m = re.search(r"setVideoHLS\('([^']+)'\)", html or '')
        if m:
            out['hls'] = m.group(1)
        m = re.search(r"setVideoUrlHigh\('([^']+)'\)", html or '')
        if m:
            out['high'] = m.group(1)
        m = re.search(r"setVideoUrlLow\('([^']+)'\)", html or '')
        if m:
            out['low'] = m.group(1)
        return out

    def _probe(self, url, referer):
        try:
            req = urllib.request.Request(
                url, headers={'User-Agent': self.ua, 'Referer': referer})
            r = urllib.request.urlopen(req, timeout=15)
            try:
                head = r.read(64)
            finally:
                r.close()
            return head.startswith(b'#EXTM3U') or b'ftyp' in head
        except Exception:
            return False

    def playerContent(self, flag, id, vipFlags):
        embed = id
        want_q, want_t = '', 'hls'
        if '@q=' in id:
            parts = id.split('@')
            embed = parts[0]
            for p in parts[1:]:
                if p.startswith('q='):
                    want_q = p[2:]
                elif p.startswith('t='):
                    want_t = p[2:]
        if 'xvideos.com/embedframe/' in embed:
            xv = self._xv_urls(self.fetch(embed, referer=self.host + '/'))
            url = ''
            if want_t == 'mp4':
                url = xv.get('high') if want_q != '标清' else xv.get('low')
                url = url or xv.get('high') or xv.get('low') or ''
            else:
                url = xv.get('hls') or xv.get('high') or ''
            if url and self._probe(url, embed):
                return {'parse': 0, 'jx': 0, 'url': url,
                        'header': {'User-Agent': self.ua, 'Referer': embed}}
            if url:
                return {'parse': 0, 'jx': 0, 'url': url,
                        'header': {'User-Agent': self.ua, 'Referer': embed}}
            return {'parse': 1, 'jx': 1, 'url': embed,
                    'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
        if 'pornhub.com/embed/' not in embed:
            return {'parse': 1, 'jx': 1, 'url': embed,
                    'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
        # 每抓一次都是一套新签名，整套偶发全灭；全灭就重抓换一套，最多三套
        order = ['2160p', '1440p', '1080p', '720p', '480p', '360p', '240p']
        url = ''
        last = []
        for _round in range(3):
            defs = self._media_defs(self.fetch(embed, referer=self.host + '/'))
            cands = [d for d in defs if d['type'] == want_t] or defs
            cands.sort(key=lambda d: (0 if d['q'] == want_q else 1,
                                      order.index(d['q']) if d['q'] in order else 99))
            last = cands
            for d in cands:
                if self._probe(d['url'], embed):
                    url = d['url']
                    break
            if url:
                break
        if not url and last:
            url = last[0]['url']
        if url:
            return {'parse': 0, 'jx': 0, 'url': url,
                    'header': {'User-Agent': self.ua, 'Referer': embed}}
        return {'parse': 1, 'jx': 1, 'url': embed,
                'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
