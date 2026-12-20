import gzip
import http.client
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def getCache(self, key):
            return None

        def setCache(self, key, value):
            return "fail"

        def delCache(self, key):
            return "fail"


HOST = "https://fdzys.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
DIRECTOR = "🦋 蝴蝶影视"
TG = "🦋 TG群: @tvshare23"
CARD_STYLE = {"type": "rect", "ratio": 0.67}
PAGE_SIZE = 12
SEARCH_PAGE_SIZE = 24
CTX = ssl._create_unverified_context()

TYPE_NAMES = {
    "movie": "电影",
    "tv": "电视剧",
    "dongman": "动漫",
    "zongyi": "综艺",
    "tiyu": "体育",
    "duanju": "短剧",
    "meiju": "美剧",
}

CLASSES = [
    ("1", "电影"),
    ("2", "电视剧"),
    ("3", "动漫"),
    ("4", "综艺"),
    ("5", "体育"),
    ("43", "美剧"),
    ("46", "短剧"),
]

SUBS = {
    "1": [("6", "动作"), ("7", "喜剧"), ("8", "爱情"), ("9", "科幻"), ("10", "恐怖片"), ("11", "剧情"), ("12", "战争")],
    "2": [("13", "国产剧"), ("14", "欧美剧"), ("15", "日本剧"), ("16", "韩国剧")],
    "3": [("20", "国漫"), ("21", "日韩"), ("22", "欧美"), ("23", "港台"), ("24", "海外")],
    "4": [("25", "大陆"), ("26", "港台"), ("27", "日韩"), ("28", "欧美")],
    "5": [("29", "足球"), ("30", "篮球"), ("31", "网球"), ("32", "斯诺克")],
}


def format_remarks(brand, meta):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (brand, clean_meta)
    return brand


class Spider(BaseSpider):
    def init(self, extend=""):
        self.opener = urllib.request.build_opener()
        self.opener.addheaders = [
            ("User-Agent", UA),
            ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
            ("Accept-Language", "zh-CN,zh;q=0.9"),
        ]

    def _fetch(self, url, referer=""):
        headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }
        if referer:
            headers["Referer"] = referer
        last_exc = None
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers=headers)
                resp = self.opener.open(req, timeout=8)
                try:
                    raw = resp.read()
                except http.client.IncompleteRead as e:
                    raw = e.partial
                if resp.headers.get("Content-Encoding") == "gzip":
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                text = raw.decode("utf-8", "replace")
                if "</html>" in text or "<div" in text or len(text) < 2000:
                    return text
                return text
            except (HTTPError, URLError, TimeoutError, OSError) as e:
                last_exc = e
                time.sleep(1)
        if last_exc is not None:
            raise last_exc
        return ""

    def _abs_url(self, url):
        if not url:
            return ""
        url = str(url).strip()
        if url.startswith("http://") or url.startswith("https://"):
            return url
        if url.startswith("//"):
            return "https:" + url
        return urllib.parse.urljoin(HOST + "/", url.lstrip("/"))

    def _card(self, block):
        m = re.search(r'<a[^>]+href="([^"]+)"', block)
        if not m:
            return None
        href = m.group(1)
        path = href
        if path.startswith("http://") or path.startswith("https://"):
            path = urllib.parse.urlparse(path).path
        path = path.strip("/")
        if "/" not in path:
            return None
        pic_m = re.search(r'data-src="([^"]+)"', block)
        pic = self._abs_url(pic_m.group(1)) if pic_m else ""
        title_m = re.search(r'alt="([^"]+)"', block)
        title = title_m.group(1).strip() if title_m else ""
        if not title or not pic:
            return None
        tag_m = re.search(r'<div class="tag text-overflow">([^<]*)</div>', block)
        tag = tag_m.group(1).strip() if tag_m else ""
        score_m = re.search(r'<div class="score"[^>]*>\s*([\d.]+)\s*</div>', block)
        score = score_m.group(1) if score_m else ""
        year_m = re.search(r'<div class="right">\s*(20\d\d)\s*</div>', block)
        year = year_m.group(1) if year_m else ""
        item = {
            "vod_id": path,
            "vod_name": title,
            "vod_pic": pic,
            "vod_remarks": format_remarks("蝴蝶影视", tag),
            "vod_year": year,
            "style": dict(CARD_STYLE),
        }
        if score:
            item["vod_score"] = score
        return item

    def _parse_cards(self, html):
        items = []
        seen = set()
        for block in html.split('<div class="myui-vodbox-content">')[1:]:
            item = self._card(block)
            if item is None:
                continue
            if item["vod_id"] in seen:
                continue
            seen.add(item["vod_id"])
            items.append(item)
        return items

    def _page_result(self, items, pg, page_size):
        page = pg
        if len(items) >= page_size:
            pagecount = page + 1
            total = page * page_size + 100
        elif items:
            pagecount = page
            total = (page - 1) * page_size + len(items)
        else:
            pagecount = 1
            total = 0
        return {"list": items, "page": page, "pagecount": pagecount, "limit": page_size, "total": total}

    def getName(self):
        return "饭搭子影视"

    def homeContent(self, filter):
        result = {"class": [{"type_id": tid, "type_name": name} for tid, name in CLASSES]}
        if filter:
            filters = {}
            for tid, name in CLASSES:
                subs = SUBS.get(tid)
                if not subs:
                    continue
                groups = []
                value = [{"n": "全部", "v": ""}]
                for sid, sname in subs:
                    value.append({"n": sname, "v": sid})
                groups.append({"key": "sub", "name": "分类", "init": "", "value": value})
                filters[tid] = groups
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        try:
            html = self._fetch(HOST + "/label/list_new/type_id/1/page/1", HOST + "/")
            items = self._parse_cards(html)
            return {"list": items}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = int(pg)
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1
        label = str(tid or "").strip()
        if isinstance(extend, dict):
            sub = extend.get("sub")
            if sub is not None and str(sub).strip() != "":
                label = str(sub).strip()
        if not re.match(r"^\d+$", label):
            label = "1"
        try:
            html = self._fetch(HOST + "/label/list_new/type_id/" + label + "/page/" + str(page), HOST + "/")
            items = self._parse_cards(html)
        except Exception:
            items = []
        return self._page_result(items, page, PAGE_SIZE)

    def searchContent(self, key, quick, pg="1"):
        try:
            page = int(pg)
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1
        query = str(key or "").strip()
        if not query:
            return {"list": [], "page": page, "pagecount": 1, "limit": SEARCH_PAGE_SIZE, "total": 0}
        base = HOST + "/yu-" + urllib.parse.quote(query) + "-xianguan-de-yingpian-shippin-zhibo"
        if page > 1:
            base = base + "/page/" + str(page)
        try:
            html = self._fetch(base, HOST + "/")
            items = self._parse_cards(html)
        except Exception:
            items = []
        return self._page_result(items, page, SEARCH_PAGE_SIZE)

    def _brace_json(self, html, start):
        i = start
        depth = 0
        in_str = False
        esc = False
        while i < len(html):
            ch = html[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return html[start:i + 1]
            i += 1
        return None

    def _parse_playlists(self, html, vid):
        tabs = {}
        for m in re.finditer(r'<a[^>]+href="#(playlist\d+)"[^>]*>([^<]{1,30})', html):
            pid = m.group(1)
            name = m.group(2).strip()
            if not name:
                continue
            if not re.search(r"[\w\u4e00-\u9fff]", name):
                continue
            if "span" in name or "{" in name or "}" in name or "active-route" in name:
                continue
            tabs[pid] = name
        lines = []
        seen_lines = set()
        for pid in sorted(tabs, key=lambda x: int(x.replace("playlist", ""))):
            start = html.find('id="' + pid + '"')
            if start < 0:
                continue
            nxt = html.find('id="playlist', start + 10)
            end = nxt if nxt > 0 else start + 120000
            seg = html[start:end]
            eps = []
            seen = set()
            for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>([^<]{1,30})</a>', seg):
                href = m.group(1)
                name = m.group(2).strip()
                if not name:
                    continue
                if href.startswith("http://") or href.startswith("https://"):
                    href = urllib.parse.urlparse(href).path
                    if "?" in m.group(1):
                        href = href + "?" + urllib.parse.urlparse(m.group(1)).query
                if not href.startswith("/" + vid + "/"):
                    continue
                if href in seen:
                    continue
                seen.add(href)
                name = name.replace("$", "").replace("#", "").strip()
                if not name:
                    name = "正片"
                eps.append((name, href))
            if eps:
                key = tuple(h for n, h in eps)
                if key in seen_lines:
                    continue
                seen_lines.add(key)
                lines.append((tabs[pid], eps))
        return lines

    def _parse_related(self, html, self_url):
        start = html.find("同演员推荐")
        if start < 0:
            return []
        end = html.find("今日播放飙升", start)
        if end < 0:
            end = start + 60000
        seg = html[start:end]
        related = []
        seen = set()
        for block in seg.split('<div class="myui-vodbox-content">')[1:]:
            m = re.search(r'<a[^>]+href="([^"]+)"', block)
            if not m:
                continue
            url = m.group(1)
            if url in seen:
                continue
            if url.rstrip("/") == self_url.rstrip("/"):
                continue
            seen.add(url)
            t = re.search(r'alt="([^"]+)"', block)
            title = t.group(1).strip() if t else ""
            if not title:
                continue
            related.append((url, title))
        return related[:12]

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip().strip("/")
        if not vid or "/" not in vid:
            return {"list": []}
        vtype = vid.split("/")[0]
        type_name = TYPE_NAMES.get(vtype, "")
        detail_url = HOST + "/" + vid
        try:
            html = self._fetch(detail_url, HOST + "/")
        except Exception:
            return {"list": []}
        name = ""
        desc = ""
        poster = ""
        director = ""
        actors = []
        year = ""
        numeric_id = ""
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
            try:
                data = json.loads(m.group(1))
            except Exception:
                continue
            if not isinstance(data, dict) or data.get("@type") != "VideoObject":
                continue
            name = str(data.get("name") or "").strip()
            desc = str(data.get("description") or "").strip()
            poster = str(data.get("thumbnailUrl") or "").strip()
            d = data.get("director")
            if isinstance(d, dict):
                director = str(d.get("name") or "").strip()
            a = data.get("actor")
            if isinstance(a, list):
                actors = [str(x.get("name") or "").strip() for x in a if isinstance(x, dict) and str(x.get("name") or "").strip()]
            ident = str(data.get("identifier") or "")
            if "-" in ident:
                numeric_id = ident.rsplit("-", 1)[1]
            ts = data.get("uploadDate")
            try:
                year = str(time.gmtime(int(ts))[0])
            except Exception:
                year = ""
            break
        if not name:
            m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
            if m:
                name = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if not poster:
            m = re.search(r'data-src="([^"]+)"', html)
            if m:
                poster = self._abs_url(m.group(1))
        poster = self._abs_url(poster)
        status = ""
        ppos = html.find('id="playlist1"')
        head = html[:ppos] if ppos > 0 else html[:120000]
        sm = re.search(r">\s*(已完结|全集|连载中|更新至第?\d+集)\s*<", head)
        if sm:
            status = sm.group(1)
        lines = self._parse_playlists(html, vid)
        related = self._parse_related(html, detail_url)
        vod_play_from = []
        vod_play_url = []
        for idx, (line_name, eps) in enumerate(lines):
            if idx == 0:
                vod_play_from.append("蝴蝶专线")
            else:
                vod_play_from.append("线路%d" % (idx + 1))
            vod_play_url.append("#".join(["%s$%s" % (ename, ehref) for ename, ehref in eps]))
        if related:
            vod_play_from.append("相关推荐")
            vod_play_url.append("#".join(["%s@@@%s" % (u, t) for u, t in related]))
        if actors:
            actor_text = ",".join(actors) + " | " + TG
        else:
            actor_text = TG
        if desc:
            content = "🦋 蝴蝶影视专线直连 | %s | 官方交流群: @tvshare23" % desc
        else:
            rel_titles = "、".join([t for u, t in related[:6]])
            parts = [
                "标题：" + name,
                "分类：" + type_name,
                "片源：蝴蝶专线",
                "编号：" + (numeric_id or vid),
            ]
            if rel_titles:
                parts.append("相关推荐：" + rel_titles)
            parts.append("🦋 蝴蝶影视专线直连 | 官方交流群: @tvshare23")
            content = "\n".join(parts)
        item = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": poster,
            "vod_bg": poster,
            "vod_background": poster,
            "vod_banner": poster,
            "vod_year": year,
            "vod_area": "",
            "vod_director": DIRECTOR,
            "vod_actor": actor_text,
            "vod_content": content,
            "vod_remarks": format_remarks("蝴蝶影视", status),
            "type_name": type_name,
            "vod_play_from": "$$$".join(vod_play_from),
            "vod_play_url": "$$$".join(vod_play_url),
        }
        return {"list": [item]}

    def _resolve_play_url(self, play_url, play_page_url):
        header = {"User-Agent": UA, "Referer": play_page_url}
        if re.search(r"\.(m3u8|mp4)(\?|$)", play_url, re.I):
            return {"parse": 0, "url": play_url, "header": header}
        if "/share/" in play_url:
            try:
                html = self._fetch(play_url, play_page_url)
                m = re.search(r'var\s+main\s*=\s*"([^"]+\.m3u8[^"]*)"', html)
                if m:
                    media = urllib.parse.urljoin(play_url, m.group(1).replace("\\/", "/"))
                    return {"parse": 0, "url": media, "header": header}
            except Exception:
                pass
            return {"parse": 1, "url": play_url, "header": header}
        return {"parse": 1, "url": play_url, "header": header}

    def playerContent(self, flag, id, vipFlags):
        raw = str(id or "").strip()
        if "@@@" in raw:
            detail_url = raw.split("@@@")[0]
            try:
                html = self._fetch(detail_url, HOST + "/")
            except Exception:
                return {"parse": 0, "msg": "无法打开相关视频详情页"}
            vid = detail_url.replace(HOST + "/", "").strip("/")
            lines = self._parse_playlists(html, vid)
            if not lines or not lines[0][1]:
                return {"parse": 0, "msg": "相关视频暂无播放地址"}
            raw = lines[0][1][0][1]
        play_path = raw
        if play_path.startswith("http://") or play_path.startswith("https://"):
            parsed = urllib.parse.urlparse(play_path)
            play_path = parsed.path
            if parsed.query:
                play_path = play_path + "?" + parsed.query
        if not play_path.startswith("/"):
            play_path = "/" + play_path
        play_page_url = HOST + play_path
        detail_url = HOST + "/" + "/".join(play_path.strip("/").split("/")[:2])
        try:
            html = self._fetch(play_page_url, detail_url)
        except Exception:
            return {"parse": 0, "msg": "无法打开播放页"}
        m = re.search(r'\{"flag":"play"', html)
        if not m:
            return {"parse": 0, "msg": "未找到播放数据"}
        js = self._brace_json(html, m.start())
        if not js:
            return {"parse": 0, "msg": "播放数据解析失败"}
        try:
            data = json.loads(js)
        except Exception:
            return {"parse": 0, "msg": "播放数据解析失败"}
        url = str(data.get("url") or "").strip()
        if not url:
            return {"parse": 0, "msg": "该线路暂无播放地址"}
        encrypt = data.get("encrypt", 0)
        if str(encrypt) not in ("0", 0):
            if not re.search(r"\.(m3u8|mp4)(\?|$)", url, re.I):
                return {"parse": 0, "msg": "该线路已加密，暂不支持播放"}
        return self._resolve_play_url(url, play_page_url)

    def action(self, action):
        return {"msg": "暂不支持此操作"}

    def liveContent(self):
        return "[]"

    def localProxy(self, params):
        return [404, "text/plain", ""]

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        path = urllib.parse.urlsplit(str(url or "")).path.lower()
        return path.endswith((".m3u8", ".mpd", ".mp4", ".mkv", ".flv", ".mp3", ".m4a", ".aac"))

    def destroy(self):
        pass
