# -*- coding: utf-8 -*-
"""
兔六影院（https://aqlepi.cn）TVBox 手机版 Python 源
适用壳：归零box 1.3.26 / AVBox / TVBoxOS + pyramid(Chaquopy) 同构壳

==================== 站点实测结论（2026-11-18 抓包） ====================
1. 站点为静态生成的影视资料站（Tailwind + 预渲染 HTML），共 30 部作品、12 个类型：
   首页 /            多区块卡片
   风箱精选 /featured/
   电影工坊 /movies/
   剧集工坊 /series/
   新片上架 /new-releases/
   热门榜单 /rankings/
   经典修复 /classics/
   类型索引 /genres/      类型页 /genres/<slug>/（如 genres/sci-fi、genres/科幻 等价）
   详情页   /title/<slug>/
   sitemap  https://aqlepi.cn/sitemap.xml（仅上述静态页，无分页、无搜索路由、无 API）
2. 【重要】全站没有任何视频文件、播放接口或 m3u8 地址：
   <video> 0 处、.m3u8 0 处、player_aaaa 0 处、/api/ 全部 404、/play|/watch|/vod 全部 404。
   详情页「立即播放」是 <button type="button">，站点脚本 /assets/js/jquery5.js 对移动端 UA
   注入第三方 iframe（manggsp3.cc，成人/博彩导航站）——属于广告劫持，不是片源。
   因此本源只提供「分类 / 列表 / 详情 / 搜索」能力；playerContent 保留直链提取脚手架，
   站点将来若接入真实 m3u8，会自动直连播放，当前则如实返回空地址，不把用户导向劫持页。
3. 站点无分页，pagecount 固定为 1；站点无搜索接口，搜索走本地索引（6 个栏目页全量抓取后匹配）。
======================================================================
"""

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

import re
import json
import html as html_lib
import requests
from urllib.parse import urljoin, quote

try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass


class Spider(BaseSpider):
    name = '兔六影院'
    RAW_SITE = 'https://aqlepi.cn'
    UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) '
          'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')

    # 实测栏目（type_id 一律字符串，禁数字）
    CATS = [
        ('featured', '风箱精选'),
        ('movies', '电影工坊'),
        ('series', '剧集工坊'),
        ('new-releases', '新片上架'),
        ('rankings', '热门榜单'),
        ('classics', '经典修复'),
    ]

    # 实测类型页（/genres/<slug>/，中英文 slug 等价，统一用英文 slug）
    GENRES = [
        ('genres/action', '动作'),
        ('genres/adventure', '冒险'),
        ('genres/animation', '动画'),
        ('genres/comedy', '喜剧'),
        ('genres/crime', '犯罪'),
        ('genres/drama', '剧情'),
        ('genres/history', '历史'),
        ('genres/horror', '恐怖'),
        ('genres/romance', '爱情'),
        ('genres/sci-fi', '科幻'),
        ('genres/suspense', '悬疑'),
        ('genres/war', '战争'),
    ]

    SKIP_WORDS = ['萝莉', '幼女', '未成年', 'loli']

    def __init__(self):
        self.siteUrl = self.RAW_SITE
        self.session = None
        self._cats_ready = False
        self._classes = []
        self._index_ready = False
        self._index = {}

    # ------------------------------------------------------------------
    # 壳生命周期
    # ------------------------------------------------------------------
    def getDependence(self):
        return []                      # 契约 2：必须是 list

    def getName(self):
        return self.name

    def init(self, *args, **kwargs):
        try:
            self.session = requests.Session()
            self.session.headers.update({
                'User-Agent': self.UA,
                'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                'Accept-Language': 'zh-CN,zh;q=0.9',
                'Accept-Encoding': 'gzip, deflate',
            })
        except Exception:
            self.session = None
        return ''

    def destroy(self):
        try:
            if self.session:
                self.session.close()
        except Exception:
            pass
        return ''

    # ------------------------------------------------------------------
    # 基础工具
    # ------------------------------------------------------------------
    def _sess(self):
        if self.session is None:
            self.init()
        if self.session is None:
            self.session = requests.Session()
            self.session.headers.update({'User-Agent': self.UA})
        return self.session

    def _get(self, url, referer=None, timeout=20):
        try:
            h = {'Referer': referer} if referer else {}
            r = self._sess().get(url, headers=h, timeout=timeout, verify=False)
            r.encoding = 'utf-8'
            if r.status_code == 200:
                return r.text
        except Exception:
            pass
        return ''

    def _text(self, s):
        try:
            t = re.sub(r'<[^>]+>', ' ', str(s or ''))
            t = html_lib.unescape(t)
            return re.sub(r'\s+', ' ', t).strip()
        except Exception:
            return ''

    def _abs(self, base, rel):
        try:
            rel = str(rel or '').strip()
            if not rel:
                return ''
            if rel.startswith('//'):
                return 'https:' + rel
            if rel.startswith('data:'):
                return ''
            return urljoin(base, rel)
        except Exception:
            return ''

    def _skip(self, text):
        try:
            t = str(text or '')
            return any(w.lower() in t.lower() for w in self.SKIP_WORDS)
        except Exception:
            return False

    # ------------------------------------------------------------------
    # 列表解析（整块提取，按实测 Tailwind 结构）
    #   <a href="../title/<slug>/"> … <img src="../assets/images/xx.webp">
    #     <h3>标题</h3><p>2024 · 中国大陆 · 电影</p> … <i class="ri-star-fill"></i>8.6
    # ------------------------------------------------------------------
    def _parse_list(self, page, base_url):
        out = []
        try:
            if not page:
                return out
            seen = set()
            for m in re.finditer(
                    r'<a[^>]+href="([^"]*?title/([A-Za-z0-9\-]+)/)"[^>]*>(.*?)</a>',
                    page, re.S):
                slug = m.group(2)
                block = m.group(3)
                if slug in seen:
                    continue
                name = ''
                mm = re.search(r'<h3[^>]*>(.*?)</h3>', block, re.S)
                if mm:
                    name = self._text(mm.group(1))
                if not name:
                    mm = re.search(r'alt="[^"]*?《([^》]+)》[^"]*"', block)
                    if mm:
                        name = mm.group(1).strip()
                if not name:
                    mm = re.search(r'title="([^"《]+?)\s*-\s*兔六影院"', block)
                    if mm:
                        name = mm.group(1).strip()
                if not name or self._skip(name):
                    continue

                pic = ''
                mm = re.search(r'(?:data-original|data-src|src)="([^"]+?\.(?:webp|jpe?g|png|gif))"',
                               block, re.I)
                if mm:
                    pic = self._abs(base_url, mm.group(1))

                remarks = ''
                for mm in re.finditer(r'<p[^>]*>(.*?)</p>', block, re.S):
                    t = self._text(mm.group(1))
                    if t and ('·' in t or re.search(r'(19|20)\d{2}', t)):
                        remarks = t
                        break

                rate = ''
                mm = re.search(r'ri-star-fill[^>]*>\s*(?:</i>)?\s*([\d.]+)', block)
                if mm:
                    rate = mm.group(1)
                if rate:
                    remarks = (remarks + ' ' + rate) if remarks else (rate + '分')

                tags = []
                for mm in re.finditer(
                        r'<span[^>]*bg-secondary-100[^>]*>(.*?)</span>', block, re.S):
                    t = self._text(mm.group(1))
                    if t and t not in tags:
                        tags.append(t)

                seen.add(slug)
                out.append({
                    'vod_id': slug,
                    'vod_name': name,
                    'vod_pic': pic,
                    'vod_remarks': remarks,
                    'vod_tag': ' / '.join(tags),
                })
        except Exception:
            pass
        return out

    # ------------------------------------------------------------------
    # 分类探活：并发取首屏，空分类剔除（契约：type_id 字符串）
    # ------------------------------------------------------------------
    def _probe_one(self, item):
        tid, tname = item
        try:
            u = '%s/%s/' % (self.siteUrl, tid)
            if self._parse_list(self._get(u, referer=self.siteUrl + '/', timeout=12), u):
                return {'type_id': tid, 'type_name': tname}
        except Exception:
            pass
        return None

    def _probe_cats(self):
        if self._cats_ready:
            return
        self._cats_ready = True
        self._classes = []
        jobs = list(self.CATS) + [g for g in self.GENRES if not self._skip(g[1])]
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=8) as ex:
                for r in ex.map(self._probe_one, jobs):
                    if r:
                        self._classes.append(r)
        except Exception:
            for j in jobs:
                r = self._probe_one(j)
                if r:
                    self._classes.append(r)
        if not self._classes:
            self._classes = self._fallback_classes()

    def _fallback_classes(self):
        return [{'type_id': t, 'type_name': n} for t, n in self.CATS]

    # ------------------------------------------------------------------
    # 首页
    # ------------------------------------------------------------------
    def homeContent(self, filter=False):
        result = {'class': [], 'filters': {}, 'list': []}
        try:
            self._probe_cats()
            result['class'] = list(self._classes) if self._classes else self._fallback_classes()
            result['filters'] = {}          # 契约 4：filters 必须是 dict
            home_url = self.siteUrl + '/'
            result['list'] = self._parse_list(self._get(home_url), home_url)[:40]
        except Exception:
            result = {'class': self._fallback_classes(), 'filters': {}, 'list': []}
        return result

    def homeVideoContent(self):
        try:
            home_url = self.siteUrl + '/'
            return {'list': self._parse_list(self._get(home_url), home_url)[:40]}
        except Exception:
            return {'list': []}

    # ------------------------------------------------------------------
    # 分类列表（站点无分页：pagecount 固定 1）
    # ------------------------------------------------------------------
    def categoryContent(self, tid, pg='1', filter=False, extend=None):
        result = {'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0, 'list': []}
        try:
            pg = int(pg) if str(pg).isdigit() else 1
            tid = str(tid or '').strip().strip('/')
            if not tid:
                tid = self.CATS[0][0]
            url = '%s/%s/' % (self.siteUrl, tid)
            lst = self._parse_list(self._get(url, referer=self.siteUrl + '/'), url)
            if not lst and tid.startswith('genres/'):
                # 英文 slug 失效时回落中文 slug（站点两者等价）
                name = ''
                for gid, gname in self.GENRES:
                    if gid == tid:
                        name = gname
                        break
                if name:
                    url = '%s/genres/%s/' % (self.siteUrl, quote(name))
                    lst = self._parse_list(self._get(url, referer=self.siteUrl + '/'), url)
            result.update({
                'page': pg,
                'pagecount': 1,
                'limit': len(lst) if lst else 30,
                'total': len(lst),
                'list': lst,
            })
        except Exception:
            pass
        return result

    # ------------------------------------------------------------------
    # 详情
    # ------------------------------------------------------------------
    def detailContent(self, ids):
        result = {'list': []}
        try:
            id_list = list(ids) if isinstance(ids, (list, tuple)) else [ids]
            for vid in id_list:
                try:
                    one = self._detail_one(str(vid))
                    if one:
                        result['list'].append(one)
                except Exception:
                    continue
        except Exception:
            pass
        return result

    def _detail_one(self, vid):
        slug = str(vid or '').strip()
        slug = re.sub(r'[?#].*$', '', slug).strip('/')
        if '/' in slug:
            slug = slug.split('/')[-1]
        slug = re.sub(r'[^A-Za-z0-9\-]', '', slug)
        if not slug:
            return None
        url = '%s/title/%s/' % (self.siteUrl, slug)
        page = self._get(url, referer=self.siteUrl + '/')
        if not page:
            return None

        name = ''
        m = re.search(r'<h2[^>]*>(.*?)</h2>', page, re.S)
        if m:
            name = self._text(m.group(1))
        if not name:
            m = re.search(r'<title>(.*?)</title>', page, re.S)
            if m:
                name = self._text(m.group(1)).split(' - ')[0].strip()
        if not name or self._skip(name):
            return None

        pic = ''
        m = re.search(r'<img[^>]+alt="[^"]*封面海报[^"]*"[^>]*>', page)
        if not m:
            m = re.search(r'<img[^>]+>', page)
        if m:
            mm = re.search(r'src="([^"]+)"', m.group(0))
            if mm:
                pic = self._abs(url, mm.group(1))

        info = {}
        for mm in re.finditer(r'<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>', page, re.S):
            k = self._text(mm.group(1))
            v = self._text(mm.group(2))
            if k and v:
                info[k] = v

        year = info.get('年份', '')
        area = info.get('地区', '')
        vtype = info.get('类型', '')
        actor = info.get('主演', '') or info.get('演员', '')
        director = info.get('导演', '')
        eps = info.get('集数', '')

        rating = ''
        m = re.search(r'([\d.]+)\s*/\s*10', page)
        if m:
            rating = m.group(1)

        content = ''
        m = re.search(r'剧情简介\s*</h3>\s*<p[^>]*>(.*?)</p>', page, re.S)
        if m:
            content = self._text(m.group(1))
        if not content:
            m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', page)
            if m:
                content = html_lib.unescape(m.group(1)).strip()

        tags = []
        for mm in re.finditer(r'href="[^"]*?/genres/[^"]*"[^>]*>(.*?)</a>', page, re.S):
            t = self._text(mm.group(1))
            if t and t not in tags:
                tags.append(t)

        remarks = eps or (rating + '分' if rating else '')

        vod = {
            'vod_id': slug,
            'vod_name': name,
            'vod_pic': pic,
            'type_name': vtype,
            'vod_year': year,
            'vod_area': area,
            'vod_remarks': remarks,
            'vod_actor': actor,
            'vod_director': director,
            'vod_content': content,
            'vod_play_from': '',
            'vod_play_url': '',
        }

        # 站点当前无片源；若将来出现 m3u8/播放器变量，这里会自动接上
        stream = self._extract_stream(page, url)
        if stream:
            vod['vod_play_from'] = '站点直连'
            vod['vod_play_url'] = '正片$' + stream
        return vod

    # ------------------------------------------------------------------
    # 播放地址提取（当前站点无任何视频，保留脚手架）
    # ------------------------------------------------------------------
    def _extract_stream(self, page, page_url):
        try:
            if not page:
                return ''
            m = re.search(r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', page, re.S)
            if m:
                u = ''
                try:
                    u = json.loads(m.group(1)).get('url') or ''
                except Exception:
                    mm = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                    if mm:
                        u = mm.group(1)
                u = str(u).replace('\\/', '/').strip()
                if u.startswith('http'):
                    return u
            m = re.search(r'(https?:[^"\'\s\\<>]+?\.(?:m3u8|mp4|flv))', page)
            if m:
                u = m.group(1).replace('\\/', '/')
                if u.startswith('//'):
                    u = 'https:' + u
                return u
            m = re.search(r'<iframe[^>]+src="([^"]+)"', page)
            if m:
                u = self._abs(page_url, m.group(1))
                if u.startswith('http'):
                    return u
        except Exception:
            pass
        return ''

    def playerContent(self, flag, id, vipFlags=None):
        result = {'parse': 0, 'jx': 0, 'url': '',
                  'header': {'User-Agent': self.UA, 'Referer': self.RAW_SITE + '/'}}
        try:
            raw = str(id or '').strip()
            if not raw:
                return result
            # 已是直链
            if raw.startswith('http') and re.search(r'\.(?:m3u8|mp4|flv)(\?|$)', raw.lower()):
                result['url'] = raw
                return result
            slug = raw.split('|')[0].split('$')[-1]
            slug = re.sub(r'[?#].*$', '', slug).strip('/')
            if '/' in slug:
                slug = slug.split('/')[-1]
            slug = re.sub(r'[^A-Za-z0-9\-]', '', slug)
            if not slug:
                return result
            page_url = '%s/title/%s/' % (self.siteUrl, slug)
            stream = self._extract_stream(self._get(page_url, referer=self.siteUrl + '/'),
                                          page_url)
            if stream:
                result.update({
                    'parse': 0,
                    'jx': 0,
                    'url': stream,
                    'header': {'User-Agent': self.UA,
                               'Referer': self.siteUrl + '/',
                               'Origin': self.RAW_SITE},
                })
                return result
            # 实测该站无片源：返回空地址，避免把用户导向站点的广告劫持页
            return result
        except Exception:
            return result

    # ------------------------------------------------------------------
    # 搜索：站点无搜索接口，走本地索引（6 栏目 + 12 类型页，共 30 部）
    # ------------------------------------------------------------------
    def _build_index(self):
        if self._index_ready:
            return
        self._index_ready = True
        self._index = {}
        urls = ['%s/%s/' % (self.siteUrl, t) for t, _ in self.CATS]
        urls += ['%s/%s/' % (self.siteUrl, g) for g, _ in self.GENRES]
        pages = []
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=8) as ex:
                pages = list(ex.map(lambda u: (u, self._get(u, timeout=15)), urls))
        except Exception:
            pages = []
            for u in urls:
                pages.append((u, self._get(u, timeout=15)))
        for u, page in pages:
            for v in self._parse_list(page, u):
                if v['vod_id'] not in self._index:
                    self._index[v['vod_id']] = v
        try:
            home_url = self.siteUrl + '/'
            for v in self._parse_list(self._get(home_url), home_url):
                if v['vod_id'] not in self._index:
                    self._index[v['vod_id']] = v
        except Exception:
            pass

    def searchContent(self, key, quick=False):
        result = {'list': []}
        try:
            kw = str(key or '').strip()
            if not kw or self._skip(kw):
                return result
            self._build_index()
            exact, loose = [], []
            low = kw.lower()
            for v in self._index.values():
                nm = str(v.get('vod_name', ''))
                tag = str(v.get('vod_tag', ''))
                if low in nm.lower():
                    exact.append(v)
                elif low in tag.lower() and v not in loose:
                    loose.append(v)
            result['list'] = exact + loose
        except Exception:
            pass
        return result

    # ------------------------------------------------------------------
    # 其它约定接口
    # ------------------------------------------------------------------
    def localProxy(self, param):
        try:
            if isinstance(param, dict):
                url = param.get('url') or param.get('imageUrl') or param.get('path') or ''
            else:
                url = str(param or '')
            url = self._abs(self.siteUrl + '/', url)
            if url.startswith('http'):
                r = self._sess().get(url, timeout=15, verify=False)
                if r.status_code == 200 and r.content:
                    ctype = r.headers.get('Content-Type') or 'image/jpeg'
                    return [200, ctype, r.content]
        except Exception:
            pass
        return [404, 'text/plain', '']

    def liveContent(self, url=''):
        return ''