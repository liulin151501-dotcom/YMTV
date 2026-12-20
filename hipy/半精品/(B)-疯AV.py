# -*- coding: utf-8 -*-
# TVBox Python Spider: 疯AV (airav.io) —— 修复版
# ============================================================
# 修复记录（2026-11-15 真站实测）：
#   原文件实测坏了 4 处：
#   ① Cloudflare 拦请求（0 条的根因）：沙箱出口 curl / Python requests /
#      urllib / curl_cffi（Chrome 指纹）全部被拦——curl 回 403 "Just a
#      moment..."，curl_cffi 直接断连；站本身活着（browser 爬虫能过，
#      首页 47 条、列表页 60 条）。原文件 _fetch 拿不到任何 HTML，
#      homeVideoContent / categoryContent / searchContent 全回 0 条，
#      homeContent 只剩 20 个写死分类。修法：extend 支持填 cookie
#      {"cookie": "cf_clearance=..."}（Via 过验证后从黄鸟抓包抄），
#      请求随身带 Cookie；另补浏览器 Accept 头。用户家宽 IP 是否
#      不用 cookie 也能过，沙箱无法验证，需 TVBox 实测。
#   ② 翻页参数错：原文件拼 page=N，站内分页模板是 idx=N（实测：
#      列表页 <a href="?idx=1730&sort=2">上一页</a> / idx=1732 下一页，
#      tag 页 ?fid=101&idx=2&sort=1，搜索页 ?kw=COSH&idx=1/3；分页
#      表单 <input name="idx" min="1" max="5607" value="1731">）。
#      page 参数会被站方忽略，第 2 页起全是重复内容。改成 idx=N，
#      并从 max="N" 取真实 pagecount（列表 5607、tag 22、搜索 4）。
#   ③ 播放兜底接口不存在：原 detailContent 拿不到 m3u8 时调
#      /api/video/play?hid=…，实测回 404。删掉。真实播放链（Wayback
#      2026-10-20 详情页快照实测）：详情页 JSON-LD "contentUrl" 与
#      播放器 JS sourceEl.src 是同一条签名 m3u8
#      https://cdn-freemsall.iiooxx.rocks/hlsredirect/<token>/<过期时间戳>
#      /hls/newair148056/high.3gp/index.m3u8，fluidPlayer 直接播它。
#      链接带过期时间戳，每次进详情现取。改按 contentUrl → sourceEl.src
#      → 通用 m3u8/mp4 的顺序取。快照里的链接已过期（502），新鲜链接
#      的 #EXTM3U 需 TVBox 实测确认；playerContent 已加探针门禁。
#   ④ playerContent 无门禁：原文件 URL 含 .m3u8/.mp4 就直接 parse:0。
#      补 _probe_media：m3u8 跟随跳转验 #EXTM3U、mp4 HEAD 验 video，
#      验不过回 parse:1 网页兜底，不造假直链。
#   另：homeContent 补 3 个站内导航实测存在的标签（20=69体位、
#   30=骑乘位、47=個撮）与 2 个排序分类（sort=1 最近加入、sort=6
#   总浏览数；sort=2 最新发行、3 今日浏览数、4 本周浏览数、5 本月
#   浏览数均按站内下拉菜单核对）；/cn/tags 疑似 JS 渲染（现抓只剩
#   标题+版权），保留原抓取作补充，另从首页导航抓标签补全。
#   未动：_parse_cards（真实首页 HTML 实测 46/46 条，0 空图 0 空标题）、
#   详情标题/封面正则（快照实测 h1 与 og:image 均可取）、localProxy
#   （封面是明文 JPEG，按魔数回图即可）。

import re
import json
import time
import urllib.parse
import urllib.request

try:
    import requests
    _HAS_REQUESTS = True
except Exception:
    _HAS_REQUESTS = False
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from spider import Spider as BaseSpider
    except Exception:
        class BaseSpider(object):
            pass


class Spider(BaseSpider):
    def init(self, extend=""):
        # extend 支持 JSON：{"cookie": "cf_clearance=...; ..."}，
        # 站有 Cloudflare，TVBox 上若也 403，Via 过验证后把 cookie 抄进来。
        self._cookie_header = ""
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                ext = json.loads(extend)
            except Exception:
                ext = {}
        else:
            ext = {}
        if isinstance(ext, dict):
            self._cookie_header = (ext.get("cookie") or "").strip()
            ua = (ext.get("ua") or "").strip()
            if ua:
                self.headers["User-Agent"] = ua
        if self._cookie_header and self.session:
            self.session.headers.update({"Cookie": self._cookie_header})

    def __init__(self):
        super(Spider, self).__init__()
        self.site_name = "疯AV"
        self.site_url = "https://airav.io"
        self.entry_path = "/cn"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": self.site_url + "/cn",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        self._cookie_header = ""
        self.session = requests.Session() if _HAS_REQUESTS else None
        if self.session:
            self.session.headers.update(self.headers)

    def _fetch(self, url, timeout=15):
        headers = dict(self.headers)
        if self._cookie_header:
            headers["Cookie"] = self._cookie_header
        for _ in range(3):
            try:
                if self.session:
                    r = self.session.get(url, headers=headers, timeout=timeout)
                    if r.status_code == 200:
                        return r.text
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                    for cs in ("utf-8", "gbk"):
                        try:
                            return raw.decode(cs)
                        except Exception:
                            continue
                    return raw.decode("utf-8", errors="ignore")
            except Exception:
                time.sleep(0.5)
        return ""

    def _abs(self, path):
        if not path:
            return ""
        path = str(path).strip()
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if path.startswith("//"):
            return "https:" + path
        return urllib.parse.urljoin(self.site_url + "/", path)

    @staticmethod
    def _clean(s):
        if not s:
            return ""
        s = re.sub(r"<[^>]+>", "", s)
        for k, v in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&nbsp;", " "), ("&quot;", "\""), ("&#039;", "'")):
            s = s.replace(k, v)
        return re.sub(r"\s+", " ", s).strip()

    def _format_pic(self, pic_url):
        if not pic_url:
            return ""
        pic_url = self._abs(pic_url)
        if pic_url.startswith("data:") or "video-icon.svg" in pic_url or "idol-icon.svg" in pic_url:
            return ""
        if "@Referer=" not in pic_url:
            return "%s@Referer=%s/" % (pic_url, self.site_url)
        return pic_url

    def getName(self):
        return self.site_name

    @staticmethod
    def _tag_name(raw_name):
        name = Spider._clean(raw_name)
        name = re.sub(r"\d+\+?\s*部视频$", "", name).lstrip("#").strip()
        return name

    def _collect_tags(self, html, classes, seen):
        # 站内标签链接：/cn/tag?id=N（导航下拉与 /cn/tags 页同模板）
        if not html:
            return
        for m in re.finditer(r"href=[\x22\x27](/cn/tag\?(?:id|tid|fid)=\d+)[\x22\x27][^>]*>(.*?)</a>", html, re.S | re.I):
            href, raw_name = m.group(1).strip(), m.group(2)
            name = self._tag_name(raw_name)
            if name and len(name) <= 15 and href not in seen:
                seen.add(href)
                classes.append({"type_id": href, "type_name": name})

    def homeContent(self, filter):
        # 排序分类按站内下拉菜单核对：1 最近加入、2 最新发行、3 今日浏览数、
        # 4 本周浏览数、5 本月浏览数、6 总浏览数；标签 id 按站内导航核对。
        classes = [
            {"type_id": "/cn/list?sort=2", "type_name": "最新发行"},
            {"type_id": "/cn/list?sort=1", "type_name": "最近加入"},
            {"type_id": "/cn/list?sort=3", "type_name": "今日热门"},
            {"type_id": "/cn/list?sort=4", "type_name": "本周热门"},
            {"type_id": "/cn/list?sort=5", "type_name": "本月热门"},
            {"type_id": "/cn/list?sort=6", "type_name": "总热门"},
            {"type_id": "/cn/tag?id=81", "type_name": "VR"},
            {"type_id": "/cn/tag?id=14", "type_name": "无码"},
            {"type_id": "/cn/tag?id=15", "type_name": "中出"},
            {"type_id": "/cn/tag?id=1", "type_name": "巨乳"},
            {"type_id": "/cn/tag?id=9", "type_name": "人妻"},
            {"type_id": "/cn/tag?id=16", "type_name": "白虎"},
            {"type_id": "/cn/tag?id=39", "type_name": "素人"},
            {"type_id": "/cn/tag?id=146", "type_name": "学生妹"},
            {"type_id": "/cn/tag?id=94", "type_name": "不伦"},
            {"type_id": "/cn/tag?id=95", "type_name": "OL"},
            {"type_id": "/cn/tag?id=23", "type_name": "美腿"},
            {"type_id": "/cn/tag?id=49", "type_name": "兔女郎"},
            {"type_id": "/cn/tag?id=114", "type_name": "搭讪"},
            {"type_id": "/cn/tag?id=103", "type_name": "可爱"},
            {"type_id": "/cn/tag?id=10", "type_name": "泳装"},
            {"type_id": "/cn/tag?id=21", "type_name": "口内射精"},
            {"type_id": "/cn/tag?id=20", "type_name": "69体位"},
            {"type_id": "/cn/tag?id=30", "type_name": "骑乘位"},
            {"type_id": "/cn/tag?id=47", "type_name": "個撮"}
        ]
        seen = set(c["type_id"] for c in classes)

        # /cn/tags 疑似 JS 渲染（现抓只剩标题+版权），抓不到也无妨；
        # 首页导航下拉里有标签链接，一并抓来补全。
        for path in ("/cn/tags", "/cn"):
            self._collect_tags(self._fetch(self.site_url + path), classes, seen)

        return {"class": classes, "filters": {}}

    def _parse_cards(self, html):
        cards = []
        seen = set()

        blocks = re.findall(r"<div[^>]*class=[\x22\x27][^\x22\x27]*?\boneVideo\b[^\x22\x27]*?[\x22\x27][^>]*>(.*?)</div>\s*</div>\s*</div>", html, re.S | re.I)
        if len(blocks) < 2:
            blocks = re.findall(r"(<a[^>]*href=[\x22\x27][^\x22\x27]*?/cn/video\?hid=[^\x22\x27\s]+[\x22\x27][^>]*>.*?</a>.*?</h5>)", html, re.S | re.I)
        if not blocks:
            blocks = [html]

        for blk in blocks:
            lm = re.search(r"href=[\x22\x27]([^\x22\x27\s]*?/cn/video\?hid=[^\x22\x27\s]+)[\x22\x27]", blk, re.I)
            if not lm:
                continue

            href = lm.group(1)
            vid = self._abs(href)
            if vid in seen:
                continue
            seen.add(vid)

            title = ""
            tm = re.search(r"<h5[^>]*>(.*?)</h5>", blk, re.S | re.I)
            if tm:
                title = self._clean(tm.group(1))
            if not title:
                am = re.search(r"alt=[\x22\x27]([^\x22\x27\n]+)[\x22\x27]", blk, re.I)
                if am:
                    title = self._clean(am.group(1))
            if not title or len(title) < 2:
                continue

            pic = ""
            pm_lazy = re.search(r"(?:data-original|data-src|data-lazy-src)=[\x22\x27]([^\x22\x27\s]+)[\x22\x27]", blk, re.I)
            if pm_lazy:
                pic = self._format_pic(pm_lazy.group(1))
            else:
                pm_src = re.search(r"src=[\x22\x27]([^\x22\x27\s]+)[\x22\x27]", blk, re.I)
                if pm_src and not pm_src.group(1).startswith("data:"):
                    pic = self._format_pic(pm_src.group(1))

            remark = ""
            rm = re.search(r"fa-eye[\x22\x27][^>]*></i>\s*(\d+)", blk, re.I)
            if rm:
                remark = "热度 " + rm.group(1)

            cards.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": remark
            })
        return cards

    @staticmethod
    def _with_idx(url, pg):
        # 站内翻页是 idx=N（列表/tag/搜索三处分页链接均已实测），
        # 保留原有 sort/kw 等参数，只改 idx。
        parts = urllib.parse.urlsplit(url)
        qs = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "idx" and k != "page"]
        if pg > 1:
            qs.append(("idx", str(pg)))
        query = urllib.parse.urlencode(qs)
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))

    @staticmethod
    def _page_total(html, pg, n_items):
        # 分页表单 <input name="idx" min="1" max="5607" value="1731">
        # max 即总页数；取不到时按条数启发式回落。
        if html:
            m = re.search(r"name=[\x22\x27]idx[\x22\x27][^>]*?max=[\x22\x27](\d+)[\x22\x27]", html, re.I)
            if m:
                try:
                    return max(int(m.group(1)), pg)
                except Exception:
                    pass
        return pg + 1 if n_items >= 12 else pg

    def homeVideoContent(self):
        html = self._fetch(self.site_url + self.entry_path)
        return {"list": self._parse_cards(html)[:24]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg)
        except Exception:
            pg = 1

        url = self._with_idx(self._abs(str(tid)), pg)
        html = self._fetch(url)
        items = self._parse_cards(html)

        return {
            "list": items,
            "page": pg,
            "pagecount": self._page_total(html, pg, len(items)),
            "limit": len(items),
            "total": 0
        }

    def _extract_play_url(self, html):
        """按站内播放器实测结构取 m3u8（JSON-LD contentUrl 与播放器 JS
        sourceEl.src 是同一条签名地址；另保留通用 m3u8/mp4 兜底）。
        /api/video/play?hid=… 接口不存在（实测 404），不再调。"""
        for pat in (
            r"[\x22\x27]contentUrl[\x22\x27]\s*:\s*[\x22\x27](https?://[^\x22\x27\s]+\.m3u8[^\x22\x27\s]*)[\x22\x27]",
            r"sourceEl\.src\s*=\s*[\x22\x27](https?://[^\x22\x27\s]+\.m3u8[^\x22\x27\s]*)[\x22\x27]",
            r"<source[^>]+src=[\x22\x27]([^\x22\x27\s]+\.m3u8[^\x22\x27\s]*)[\x22\x27]",
            r"<video[^>]+src=[\x22\x27]([^\x22\x27\s]+\.m3u8[^\x22\x27\s]*)[\x22\x27]",
            r"[\x22\x27](https?://[^\x22\x27\s]+\.m3u8[^\x22\x27\s]*)[\x22\x27]",
            r"<source[^>]+src=[\x22\x27]([^\x22\x27\s]+\.mp4[^\x22\x27\s]*)[\x22\x27]",
            r"[\x22\x27](https?://[^\x22\x27\s]+\.mp4[^\x22\x27\s]*)[\x22\x27]",
        ):
            m = re.search(pat, html, re.I)
            if m:
                return self._abs(m.group(1).replace("\\/", "/"))
        return ""

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        url = self._abs(vid)
        html = self._fetch(url)

        title = ""
        tm = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
        if tm:
            title = self._clean(tm.group(1))
        if not title:
            tm = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
            if tm:
                title = self._clean(tm.group(1).split("-")[0])

        pic = ""
        pm = re.search(r"(?:og:image|content|src)=[\x22\x27](https?://[^\x22\x27\s]+/storage/cover/[^\x22\x27\s]+)[\x22\x27]", html, re.I)
        if pm:
            pic = self._format_pic(pm.group(1))
        if not pic:
            # 兜底：JSON-LD thumbnailUrl / 播放器 poster
            tm2 = re.search(r"[\x22\x27]thumbnailUrl[\x22\x27]\s*:\s*\[\s*[\x22\x27](https?://[^\x22\x27\s]+)[\x22\x27]", html, re.I)
            if tm2:
                pic = self._format_pic(tm2.group(1))
        if not pic:
            pm2 = re.search(r"setAttribute\([\x22\x27]poster[\x22\x27]\s*,\s*[\x22\x27]([^\x22\x27\s]+)[\x22\x27]", html, re.I)
            if pm2:
                pic = self._format_pic(pm2.group(1))

        play_url = self._extract_play_url(html)

        vod = {
            "vod_id": vid,
            "vod_name": title or "未知",
            "vod_pic": pic,
            "vod_play_from": "疯AV在线",
            "vod_play_url": "正片$" + (play_url if play_url else url)
        }
        return {"list": [vod]}

    def _probe_media(self, url):
        """验直链是否真实可用（parse:0 前的门禁）。
        m3u8：跟随跳转后读前 1KB，含 #EXTM3U 才算真；mp4：HEAD 200 且
        Content-Type 带 video 才算真。任何异常都算不可用。"""
        u = (url or "").lower()
        try:
            if ".m3u8" in u:
                if self.session:
                    r = self.session.get(url, headers=self.headers, timeout=10, stream=True)
                    try:
                        head = next(r.iter_content(1024), b"")
                    finally:
                        r.close()
                    return r.status_code == 200 and b"#EXTM3U" in head
                req = urllib.request.Request(url, headers=self.headers)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status == 200 and b"#EXTM3U" in resp.read(1024)
            if ".mp4" in u:
                if self.session:
                    r = self.session.head(url, headers=self.headers, timeout=10, allow_redirects=True)
                    return r.status_code == 200 and "video" in (r.headers.get("Content-Type") or "").lower()
                req = urllib.request.Request(url, headers=self.headers, method="HEAD")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status == 200 and "video" in (resp.headers.get("Content-Type") or "").lower()
        except Exception:
            return False
        return False

    def playerContent(self, flag, id, vipFlags):
        raw = str(id)
        url = raw.rsplit("$", 1)[-1] if "$" in raw else raw
        url = self._abs(url)

        if any(x in url.lower() for x in (".m3u8", ".mp4")):
            if self._probe_media(url):
                return {"parse": 0, "playUrl": "", "url": url, "header": self.headers}
            return {"parse": 1, "playUrl": "", "url": url, "header": self.headers}

        return {"parse": 1, "playUrl": "", "url": url, "header": self.headers}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1

        kw = urllib.parse.quote(str(key))
        url = "%s/cn/search_result?kw=%s" % (self.site_url, kw)
        url = self._with_idx(url, pg)
        html = self._fetch(url)
        items = self._parse_cards(html)

        return {
            "list": items,
            "page": pg,
            "pagecount": self._page_total(html, pg, len(items)),
            "limit": len(items),
            "total": 0
        }

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u

    def manualVideoCheck(self):
        return False

    def localProxy(self, params):
        if isinstance(params, str):
            try:
                params = json.loads(params)
            except Exception:
                params = {}
        if not isinstance(params, dict):
            params = {}

        t = params.get("type", "")
        if t == "pic":
            url = urllib.parse.unquote(params.get("url", ""))
            if not url or url.startswith("http://127.0.0.1"):
                return [404, "text/plain", b""]
            content = b""
            try:
                if self.session:
                    r = self.session.get(url, headers=self.headers, timeout=10)
                    if r.status_code == 200:
                        content = r.content
                if not content:
                    req = urllib.request.Request(url, headers=self.headers)
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        content = resp.read()
            except Exception:
                return [404, "text/plain", b""]

            if not content:
                return [404, "text/plain", b""]

            if content[:3] == b"\xff\xd8\xff":
                return [200, "image/jpeg", content]
            elif content[:8] == b"\x89PNG\r\n\x1a\n":
                return [200, "image/png", content]
            elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
                return [200, "image/webp", content]
            elif content[:3] == b"GIF":
                return [200, "image/gif", content]
            return [200, "application/octet-stream", content]

        return [200, "text/plain", b""]

    def destroy(self):
        pass
