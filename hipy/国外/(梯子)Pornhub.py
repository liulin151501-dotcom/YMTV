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
        return 'Pornhub'

    def init(self, extend=''):
        self.host = 'https://cn.pornhub.com'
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
        # 卡片是 <li ... data-video-vkey="...">，块内嵌一段转义的 JSON
        # （含 videoTitle），封面是 ei.phncdn 的 img，时长在 span.time
        parts = re.split(r'<li[^>]*data-video-vkey="', html or '')[1:]
        for seg in parts:
            seg = seg[:6000]
            km = re.match(r'([a-z0-9]+)"', seg)
            if not km:
                continue
            vkey = km.group(1)
            if vkey in seen:
                continue
            seen.add(vkey)
            title = ''
            tm = re.search(r'"videoTitle":"((?:[^"\\]|\\.)*)"', html_mod.unescape(seg))
            if tm:
                title = self._decode_u(tm.group(1))
            pm = re.search(r'src="(https://ei\.phncdn\.com/videos/[^"]+?\.jpg)"', seg)
            if not pm:
                pm = re.search(r'src="(https://[^"]*phncdn[^"]+?\.jpg)"', seg)
            if not pm:
                pm = re.search(r'data-poster="(https://[^"]+)"', seg)
            dm = re.search(r'class="bgEffect time">([0-9:]+)</span>', seg)
            videos.append({
                'vod_id': vkey,
                'vod_name': self._clean(title),
                'vod_pic': self._fix_pic(self._unescape(pm.group(1))) if pm else '',
                'vod_remarks': dm.group(1) if dm else '',
            })
        return videos

    def _decode_u(self, s):
        # 只解 \uXXXX 与常见转义，不动已有的中文字符
        s = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), s)
        return s.replace('\\"', '"').replace('\\/', '/')

    def _fix_pic(self, url):
        # pix-cdn77 的图查 Referer：无 Referer 回 403，有则 200。
        # TVBox 封面用 @Referer= 后缀让图片加载时带上（与 YouPorn 同坑）。
        if url and 'pix-cdn77.phncdn.com' in url and '@Referer=' not in url:
            return url + '@Referer=' + self.host + '/'
        return url

    def _pagecount(self, videos, pg):
        return pg + 1 if len(videos) >= 24 else pg

    # ---------- 接口 ----------
    def _classes(self):
        if self.classes_cache is not None:
            return self.classes_cache
        classes = []
        seen = set()
        html = self.fetch(self.host + '/categories')
        for m in re.finditer(r'href="/video\?c=(\d+)" alt="([^"]+)"', html or ''):
            cid, name = m.group(1), self._clean(m.group(2))
            if cid in seen or not name:
                continue
            seen.add(cid)
            classes.append({'type_id': cid, 'type_name': name})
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
        url = '%s/video?c=%s&page=%d' % (self.host, tid, pg)
        videos = self._parse_cards(self.fetch(url))
        return {'list': videos, 'page': pg, 'pagecount': self._pagecount(videos, pg),
                'limit': 40, 'total': self._pagecount(videos, pg) * 40}

    def searchContent(self, key, quick, pg='1'):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        url = '%s/video/search?search=%s&page=%d' % (
            self.host, urllib.parse.quote(key), pg)
        videos = self._parse_cards(self.fetch(url))
        return {'list': videos, 'page': pg, 'pagecount': self._pagecount(videos, pg),
                'limit': 40, 'total': self._pagecount(videos, pg) * 40}

    def _media_defs(self, html):
        # flashvars 里的 "mediaDefinitions":[...]，括号配平截取后 json 解析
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
                # get_media 是站内解析端点，裸请求只回空数组，不是媒体地址
                continue
            q = str(it.get('quality') or '')
            out.append({'q': (q + 'p') if q.isdigit() else (q or '默认'),
                        'url': u,
                        'type': 'hls' if (it.get('format') == 'hls' or 'm3u8' in u) else 'mp4'})
        return out

    def detailContent(self, ids):
        vkey = str(ids[0])
        page_url = '%s/view_video.php?viewkey=%s' % (self.host, vkey)
        html = self.fetch(page_url)
        name, pic = '', ''
        if html:
            tm = re.search(r'og:title" content="([^"]+)"', html)
            if not tm:
                tm = re.search(r'<title>([^<]+)</title>', html)
            name = self._clean(tm.group(1)) if tm else ''
            name = re.sub(r'^(完整视频|Watch|Full Video)\s*-\s*', '', name)
            pm = re.search(r'og:image" content="([^"]+)"', html)
            pic = self._fix_pic(self._unescape(pm.group(1))) if pm else ''
        defs = self._media_defs(html) if html else []
        order = ['2160p', '1440p', '1080p', '720p', '480p', '360p', '240p']
        froms, urls = [], []
        for typ, label in (('mp4', 'MP4'), ('hls', 'HLS')):
            group = [d for d in defs if d['type'] == typ]
            group.sort(key=lambda d: order.index(d['q']) if d['q'] in order else 99)
            if group:
                froms.append(label)
                urls.append('#'.join(
                    '%s$%s@q=%s@t=%s' % (d['q'], page_url, d['q'], typ) for d in group))
        if not froms:
            froms, urls = ['播放'], [page_url]
        vod = {
            'vod_id': vkey,
            'vod_name': name,
            'vod_pic': pic,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    def _probe(self, url, page_url, typ):
        # 轻量探活：只读开头几个字节判生死（整套签名作废时由上层换一套）
        try:
            req = urllib.request.Request(
                url, headers={'User-Agent': self.ua, 'Referer': page_url})
            r = urllib.request.urlopen(req, timeout=15)
            try:
                head = r.read(64)
            finally:
                r.close()
            if typ == 'hls':
                return head.startswith(b'#EXTM3U')
            return True
        except Exception:
            return False

    def playerContent(self, flag, id, vipFlags):
        page_url = id
        want_q, want_t = '', 'hls'
        if '@q=' in id:
            parts = id.split('@')
            page_url = parts[0]
            for p in parts[1:]:
                if p.startswith('q='):
                    want_q = p[2:]
                elif p.startswith('t='):
                    want_t = p[2:]
        # 每抓一次播放页都是一套新签名，整套偶发「未出生就 410」；
        # 一套全探不活就重抓页面换一套，最多三套。
        order = ['2160p', '1440p', '1080p', '720p', '480p', '360p', '240p']
        url = ''
        last_cands = []
        for _round in range(3):
            html = self.fetch(page_url)
            defs = self._media_defs(html) if html else []
            cands = [d for d in defs if d['type'] == want_t] or defs
            cands.sort(key=lambda d: (0 if d['q'] == want_q else 1,
                                      order.index(d['q']) if d['q'] in order else 99))
            last_cands = cands
            for d in cands:
                if self._probe(d['url'], page_url, d['type']):
                    url = d['url']
                    break
            if url:
                break
        if not url and last_cands:
            url = last_cands[0]['url']
        if url:
            return {'parse': 0, 'jx': 0, 'url': url,
                    'header': {'User-Agent': self.ua, 'Referer': page_url}}
        return {'parse': 1, 'jx': 1, 'url': page_url,
                'header': {'User-Agent': self.ua, 'Referer': self.host + '/'}}
