# -*- coding: utf-8 -*-
# Eporner 视频源（py / T4 Python Spider）
# 站点：https://www.eporner.com/（HD tube 站）
# 实测（2026-10-30，我侧网络）：首页/分类列表/搜索可直接抓；
#   详情页在我侧 IP 下是年龄验证墙（用户侧无需登录可直接看），
#   故 detailContent/playerContent 按通用模板写，未在我侧验证，需真机复核。
# 分类：首页导航实测 42 个（写死，已核对）
# 卡片：div.mb > a[href=/video-{id}/{slug}/] > img[src]；标题 p.mbtit a；时长 span.mbtim
# 分类翻页：/cat/{slug}/{页}/（第 2 页起）；搜索：GET /search/{词}/

import re
import sys
import urllib.parse

sys.path.append('..')
from base.spider import Spider


class Spider(Spider):

    def getName(self):
        return 'Eporner'

    def init(self, extend=""):
        self.site = 'https://www.eporner.com'
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
        }
        # 首页导航实测 42 个分类（2026-10-30）
        self.cats = [
            ('japanese', 'Japanese'), ('anal', 'Anal'), ('pov-porn', 'POV'),
            ('indian', 'Indian'), ('milf', 'MILF'), ('hentai', 'Hentai'),
            ('bbw', 'BBW'), ('pinay', 'Pinay'), ('amateur', 'Amateur'),
            ('asian', 'Asian'), ('asmr', 'ASMR'), ('bdsm', 'BDSM'),
            ('big-ass', 'Big Ass'), ('big-dick', 'Big Dick'),
            ('big-tits', 'Big Tits'), ('cosplay', 'Cosplay'),
            ('creampie', 'Creampie'), ('cuckold', 'Cuckold'),
            ('ebony', 'Ebony'), ('footjob', 'Footjob'),
            ('group-sex', 'Group Sex'), ('hardcore', 'Hardcore'),
            ('homemade', 'Homemade'), ('indonesia', 'Indonesia'),
            ('interracial', 'Interracial'), ('latina', 'Latina'),
            ('massage', 'Massage'), ('mature', 'Mature'),
            ('orgy', 'Orgy'), ('redhead', 'Redhead'),
            ('stepmom', 'Stepmom'), ('stepsister', 'Stepsister'),
            ('teens', 'Teen'), ('threesome', 'Threesome'),
            ('vintage', 'Vintage'), ('gay', 'Gay'),
            ('lesbians', 'Lesbian'), ('shemale', 'Transgender'),
            ('hd-sex', 'HD Sex'), ('4k-porn', '4K'),
            ('60fps', '60FPS'), ('vr-porn', 'VR'),
        ]
        pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # ---------------- 通用 ----------------
    def _get(self, url):
        rsp = self.fetch(url, headers=self.headers)
        if rsp.status_code != 200:
            return ''
        return rsp.text

    def _parse_cards(self, html):
        """解析 div.mb 卡片，返回 vod 列表"""
        vods = []
        # 按卡片块切分，避免正则跨卡
        blocks = re.split(r'<div class="mb"[^>]*>', html)
        for blk in blocks[1:]:
            seg = blk[:2500]
            m = re.search(r'<a href="(/video-[A-Za-z0-9]+/[^"]+/)"', seg)
            if not m:
                continue
            vurl = self.site + m.group(1)
            im = re.search(r'<img[^>]+src="([^"]+)"', seg)
            pic = im.group(1) if im else ''
            if pic.startswith('//'):
                pic = 'https:' + pic
            tm = re.search(r'<p class="mbtit">\s*<a[^>]*>([^<]+)</a>', seg)
            title = self.cleanText(tm.group(1)) if tm else ''
            if not title:
                am = re.search(r'alt="([^"]+)"', seg)
                title = self.cleanText(am.group(1)) if am else ''
            dm = re.search(r'<span class="mbtim"[^>]*>([^<]+)</span>', seg)
            remark = dm.group(1).strip() if dm else ''
            vods.append({
                'vod_id': vurl,
                'vod_name': title,
                'vod_pic': pic,
                'vod_remarks': remark,
            })
        return vods

    # ---------------- 分类 ----------------
    def homeContent(self, filter):
        return {
            'class': [{'type_id': tid, 'type_name': name} for tid, name in self.cats],
            'filters': {},
        }

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg)
        if pg <= 1:
            url = '{0}/cat/{1}/'.format(self.site, tid)
        else:
            url = '{0}/cat/{1}/{2}/'.format(self.site, tid, pg)
        html = self._get(url)
        vods = self._parse_cards(html)
        # 有卡片即认为还有下一页（站方未给明确总页数）
        pagecount = pg + 1 if vods else pg
        return {
            'list': vods,
            'page': pg,
            'pagecount': pagecount,
            'limit': 90,
            'total': 999999,
        }

    # ---------------- 详情 ----------------
    def detailContent(self, array):
        url = array[0]
        html = self._get(url)
        vod = {'vod_id': url, 'vod_name': '', 'vod_pic': '', 'vod_content': '', 'vod_play_from': 'Eporner', 'vod_play_url': ''}
        m = re.search(r'<title>([^<]+)</title>', html)
        if m:
            title = self.cleanText(m.group(1))
            title = re.sub(r'\s*-\s*EPORNER\s*$', '', title, flags=re.I)
            vod['vod_name'] = title
        m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        if m:
            vod['vod_pic'] = m.group(1)
        m = re.search(r'<meta (?:name|property)="description" content="([^"]+)"', html)
        if m:
            vod['vod_content'] = self.cleanText(m.group(1))
        vod['vod_play_url'] = '播放$' + url
        return {'list': [vod]}

    # ---------------- 播放 ----------------
    # 实测链路（2026-10-30）：详情页 EP.video.player.hash（32 位 hex）→
    # base36（4 段各 8 hex 转 base36 拼接）→ GET /xhr/video/{vid}?hash={b36}
    # → JSON sources.mp4.{清晰度}.src 即真 CDN 直链（206 video/mp4 已验）
    # 注意：页面里 <video data-vid> 的 gvideo 直链是幌子，直接请求 403
    def _base36_hash(self, h):
        if not h or len(h) < 32:
            return h or ''
        out = []
        for i in range(0, 32, 8):
            n = int(h[i:i + 8], 16)
            chars = '0123456789abcdefghijklmnopqrstuvwxyz'
            s = ''
            while n > 0:
                n, r = divmod(n, 36)
                s = chars[r] + s
            out.append(s or '0')
        return ''.join(out)

    def _api_sources(self, vid, hash_hex):
        b36 = self._base36_hash(hash_hex)
        api = '{0}/xhr/video/{1}?hash={2}'.format(self.site, vid, b36)
        rsp = self.fetch(api, headers=dict(self.headers, Referer=self.site + '/'))
        try:
            data = rsp.json() if hasattr(rsp, 'json') else __import__('json').loads(rsp.text)
        except Exception:
            return {}
        return (data.get('sources') or {}).get('mp4') or {}

    def playerContent(self, flag, id, vipFlags):
        m = re.search(r'/video-([A-Za-z0-9]+)/', id)
        vid = m.group(1) if m else ''
        mp4s = {}
        if vid:
            try:
                html = self._get(id)
                hm = re.search(r"EP\.video\.player\.hash\s*=\s*'([^']+)'", html)
                if hm:
                    mp4s = self._api_sources(vid, hm.group(1))
            except Exception:
                mp4s = {}
        # 按清晰度从高到低取
        for q in ['2160p', '1440p', '1080p', '720p HD', '720p', '480p', '360p', '240p']:
            obj = mp4s.get(q)
            if obj and obj.get('src'):
                return {'parse': 0, 'playUrl': '', 'url': obj['src'],
                        'header': {'Referer': self.site + '/',
                                   'User-Agent': self.headers['User-Agent']}}
        # 兜底：其他清晰度 key
        for q, obj in mp4s.items():
            if obj and obj.get('src'):
                return {'parse': 0, 'playUrl': '', 'url': obj['src'],
                        'header': {'Referer': self.site + '/',
                                   'User-Agent': self.headers['User-Agent']}}
        # 最后兜底：旧的 gvideo 拼法 + 嗅探
        if vid:
            url = 'https://gvideo.eporner.com/{0}/{0}.mp4'.format(vid)
            return {'parse': 0, 'playUrl': '', 'url': url,
                    'header': {'Referer': id, 'User-Agent': self.headers['User-Agent']}}
        return {'parse': 1, 'playUrl': '', 'url': id}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg="1"):
        pg = int(pg)
        wd = urllib.parse.quote(key)
        if pg <= 1:
            url = '{0}/search/{1}/'.format(self.site, wd)
        else:
            url = '{0}/search/{1}/{2}/'.format(self.site, wd, pg)
        html = self._get(url)
        vods = self._parse_cards(html)
        pagecount = pg + 1 if vods else pg
        return {
            'list': vods,
            'page': pg,
            'pagecount': pagecount,
            'limit': 90,
            'total': 999999,
        }

    def cleanText(self, text):
        import html as _html
        text = re.sub(r'<[^>]+>', '', text or '')
        text = _html.unescape(text)
        text = re.sub(r'\s+', ' ', text).strip()
        return text

    def localProxy(self, param):
        return [200, 'video/mp2t', None, b'']
