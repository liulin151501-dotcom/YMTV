# -*- coding: utf-8 -*-
# 快感研究所 (https://www.kuaigan45.top) -> py影视 Spider
# 2026-10-07-v1
# JSON API, 封面/m3u8 明文, 无需登录
import sys
import json
import re
import urllib.request
import urllib.parse
import urllib.error
import ssl
import gzip
import zlib

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass


class Spider(BaseSpider):
    VERSION = "2026-10-07-v3"

    # 分类 slug -> API 用的 category id (逗号分隔)
    CATS = [
        ("guochan", "国产", "452,454,455,456,457,458,490,460,461"),
        ("chuanmei", "国产传媒", "454"),
        ("tanhua", "探花交友", "455"),
        ("heiliao", "网曝黑料", "456"),
        ("lvmao", "绿帽出轨", "457"),
        ("gcluanlun", "国产乱伦", "458"),
        ("zhubo", "主播自拍", "460"),
        ("huwai", "户外露出", "461"),
        ("fuliji", "福利姬", "490"),
        ("zhongwen", "中文字幕", "462"),
        ("wuma", "无码破解", "463"),
        ("renqi", "熟女人妻", "464"),
        ("juru", "巨乳美乳", "465"),
        ("luoli", "少女萝莉", "466"),
        ("qiangjian", "强奸乱伦", "468"),
        ("nvtong", "女同性恋", "488"),
        ("oumei", "欧美视频", "483"),
        ("dongman", "成人动漫", "484"),
        ("lunli", "三级伦理", "485"),
        ("huanlian", "AI换脸", "486"),
        ("jieshuo", "AV解说", "487"),
        ("juqing", "剧情演绎", "459"),
        ("zhifu", "制服诱惑", "467"),
        ("smtiaojiao", "SM调教", "469"),
        ("vr", "VR视角", "489"),
        ("fanhao", "番号", "453,462,463,464,465,466,468,469,489"),
    ]

    def __init__(self):
        super(Spider, self).__init__()
        self.site_url = "https://www.kuaigan45.top"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/html, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://www.kuaigan45.top/home",
            "Connection": "keep-alive",
        }
        self.ssl_ctx = ssl.create_default_context()
        self.ssl_ctx.check_hostname = False
        self.ssl_ctx.verify_mode = ssl.CERT_NONE
        self._cat_ids = {slug: ids for slug, _, ids in self.CATS}

    def init(self, extend=""):
        pass

    # ---------- 基础请求 ----------
    def _fetch(self, url, timeout=15):
        req = urllib.request.Request(url, headers=self.headers, method="GET")
        with urllib.request.urlopen(req, context=self.ssl_ctx,
                                    timeout=timeout) as resp:
            raw = resp.read()
            enc = resp.headers.get("Content-Encoding", "").lower()
            if "gzip" in enc:
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            elif "deflate" in enc:
                try:
                    raw = zlib.decompress(raw)
                except Exception:
                    pass
            for cs in ("utf-8", "gbk"):
                try:
                    return raw.decode(cs)
                except Exception:
                    continue
            return raw.decode("utf-8", errors="ignore")

    def _api(self, path):
        txt = self._fetch(self.site_url + path)
        try:
            return json.loads(txt)
        except Exception:
            return {}

    def _abs(self, url):
        if not url:
            return ""
        if url.startswith("http"):
            return url
        return urllib.parse.urljoin(self.site_url, url)

    # ---------- 解析 ----------
    def _card(self, it):
        if not isinstance(it, dict):
            return None
        # url: /videos/133/133618.html ; vod_id 用 "133/133618" 以便拼出详情页
        url = it.get("url") or ""
        m = re.search(r"/videos/(\d+)/(\d+)\.html", url)
        if not m:
            return None
        cid, vid = m.group(1), m.group(2)
        title = it.get("title") or vid
        cover = self._abs(it.get("cover_image_url") or "")
        tags = it.get("tags") or []
        remarks = " ".join(tags[:3]) if isinstance(tags, list) else ""
        return {"vod_id": "%s/%s" % (cid, vid), "vod_name": str(title),
                "vod_pic": cover, "vod_remarks": str(remarks)}

    def _parse_api_list(self, resp):
        if not isinstance(resp, dict) or resp.get("status") != "success":
            return [], 1
        data = resp.get("data")
        if not isinstance(data, list):
            return [], 1
        cards = [c for c in (self._card(it) for it in data) if c]
        # 用 API 返回的分页总数算 pagecount
        try:
            pg_info = resp.get("pagination") or {}
            total = int(pg_info.get("totalHits") or 0)
            limit = int(pg_info.get("limit") or len(cards) or 12)
            pagecount = (total + limit - 1) // limit if total else 1
        except Exception:
            pagecount = 1
        return cards, max(pagecount, 1)

    # ================= Spider 接口 =================
    def homeContent(self, filter):
        classes = [{"type_id": slug, "type_name": name}
                   for slug, name, _ in self.CATS]
        return {"class": classes, "filters": {}}

    def homeVideoContent(self):
        try:
            resp = self._api("/factory/api/category.php"
                             "?id=452,454,455,456,457,458,490,460,461"
                             "&field=&sort=&page=1")
            cards, _ = self._parse_api_list(resp)
            cards = cards[:12]
            if cards:
                return {"list": cards}
        except Exception:
            pass
        return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        ids = self._cat_ids.get(str(tid), "")
        if not ids:
            return {"list": [], "page": pg, "pagecount": pg,
                    "limit": 0, "total": 0}
        try:
            q = urllib.parse.urlencode(
                {"id": ids, "field": "", "sort": "", "page": pg})
            resp = self._api("/factory/api/category.php?" + q)
        except Exception:
            return {"list": [], "page": pg, "pagecount": pg,
                    "limit": 0, "total": 0}
        cards, pagecount = self._parse_api_list(resp)
        return {"list": cards, "page": pg,
                "pagecount": pagecount,
                "limit": len(cards), "total": 9999}

    def _page_url(self, vid):
        # vod_id 格式 "133/133618" -> /videos/133/133618.html
        m = re.match(r"^(\d+)/(\d+)$", str(vid).strip())
        if m:
            return "/videos/%s/%s.html" % (m.group(1), m.group(2))
        return ""

    def _extract_m3u8(self, html_data):
        m = re.search(r'"([^"]*\.m3u8[^"]*)"', html_data or "")
        return m.group(1) if m else ""

    def detailContent(self, ids):
        vid = str(ids[0]).strip() if ids else ""
        page_url = self._page_url(vid)
        if not page_url:
            return {"list": []}
        title, cover, m3u8 = "视频 %s" % vid, "", ""
        try:
            html_data = self._fetch(self._abs(page_url))
            m = re.search(r"<title>([^<]*)</title>", html_data)
            if m:
                title = m.group(1).split(" - ")[0].strip()
            m3u8 = self._extract_m3u8(html_data)
            m = re.search(r'<video[^>]*poster="([^"]+)"', html_data)
            if m:
                cover = self._abs(m.group(1))
        except Exception:
            pass
        vod = {"vod_id": vid, "vod_name": title,
               "vod_pic": cover, "vod_remarks": "",
               "vod_content": "",
               "vod_play_from": "在线播放",
               "vod_play_url": ("正片$%s" % m3u8) if m3u8 else ""}
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        url = str(id).strip()
        if not url.startswith("http"):
            url = ""
        return {"parse": 0, "url": url,
                "header": {"User-Agent": self.headers["User-Agent"],
                           "Referer": self.site_url + "/"}}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        try:
            q = urllib.parse.urlencode(
                {"q": key, "type": "", "sort": "", "page": pg})
            resp = self._api("/factory/api/search.php?" + q)
        except Exception:
            return {"list": [], "page": pg, "pagecount": pg,
                    "limit": 0, "total": 0}
        cards, pagecount = self._parse_api_list(resp)
        return {"list": cards, "page": pg,
                "pagecount": pagecount,
                "limit": len(cards), "total": 9999}

    def action(self, action):
        return None

    def liveContent(self):
        return {}

    def localProxy(self, params):
        return [200, "text/plain", ""]

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        return url.endswith(".m3u8") or ".m3u8?" in url

    def destroy(self):
        pass
