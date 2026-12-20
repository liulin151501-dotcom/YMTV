import base64
import gzip
import html
import http.cookiejar
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zlib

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


def format_remarks(brand="蝴蝶影视", meta=""):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (brand, clean_meta)
    return brand


class Spider(BaseSpider):
    def __init__(self):
        super(Spider, self).__init__()
        self.siteUrl = "https://www.jxw888.cn"
        self.siteName = "咸鱼影视"
        self.tgGroup = "https://t.me/tvshare23"
        self.brandActor = "🦋 TG群: @tvshare23"
        self.brandDirector = "🦋 蝴蝶影视"
        self._ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        self.options = {}
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj),
            urllib.request.HTTPSHandler(context=self.ctx)
        )
        self.classes = [
            ("latest", "最新更新"),
            ("1", "电影片"), ("2", "连续剧"), ("3", "综艺片"), ("4", "动漫片"),
            ("35", "电影解说"), ("36", "体育"), ("46", "短剧"),
        ]
        self.sub_map = {
            "1": [
                ("6", "动作片"), ("7", "喜剧片"), ("8", "爱情片"), ("9", "科幻片"),
                ("10", "恐怖片"), ("11", "剧情片"), ("12", "战争片"), ("20", "记录片"),
                ("45", "预告片"),
            ],
            "2": [
                ("13", "国产剧"), ("14", "香港剧"), ("15", "韩国剧"), ("16", "欧美剧"),
                ("21", "台湾剧"), ("22", "日本剧"), ("23", "海外剧"), ("24", "泰国剧"),
            ],
            "3": [
                ("25", "大陆综艺"), ("26", "港台综艺"), ("27", "日韩综艺"), ("28", "欧美综艺"),
            ],
            "4": [
                ("29", "国产动漫"), ("30", "日韩动漫"), ("31", "欧美动漫"), ("32", "港台动漫"),
                ("33", "海外动漫"),
            ],
            "36": [
                ("37", "足球"), ("38", "篮球"), ("39", "网球"), ("40", "斯诺克"),
            ],
        }
        self.all_years = ["2028", "2027", "2026", "2025", "2024", "2023", "2022",
                          "2021", "2020", "2019", "2018", "2017", "2016", "2015",
                          "2014", "2013", "2012", "2011", "2010", "2009", "2008",
                          "2007", "2006", "2005", "2003", "2002", "2000", "1998",
                          "1996", "1995", "1989", "1978", "1973", "1942"]
        self.all_areas = ["中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国",
                          "英国", "法国", "德国", "俄罗斯", "印度", "泰国", "加拿大",
                          "澳大利亚", "意大利", "西班牙", "巴西", "新加坡"]
        self.card_style = {"type": "rect", "ratio": 0.67}

    def init(self, extend=""):
        if isinstance(extend, dict):
            self.options = extend
        elif extend:
            try:
                self.options = json.loads(extend)
            except Exception:
                self.options = {}
        return True

    def getName(self):
        return self.siteName

    def isVideoFormat(self, url):
        low = (url or "").lower()
        return any(k in low for k in (".m3u8", ".mp4", ".flv", ".mkv", ".avi", ".ts", ".mpd"))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self.options = {}

    def _fetch(self, target_url, referer=""):
        if not target_url:
            return {"code": 0, "text": "", "err": "empty url", "final_url": ""}
        if target_url.startswith("//"):
            target_url = "https:" + target_url
        elif target_url.startswith("/"):
            target_url = self.siteUrl + target_url
        headers = {
            "User-Agent": self._ua,
            "Referer": referer if referer else (self.siteUrl + "/"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }
        last_err = ""
        for attempt in range(3):
            try:
                req = urllib.request.Request(target_url, headers=headers)
                with self.opener.open(req, timeout=8) as resp:
                    code = resp.getcode()
                    final_url = resp.geturl()
                    raw = resp.read()
                    enc = getattr(resp, "headers", {}).get("Content-Encoding", "")
                    if raw.startswith(b"\x1f\x8b") or enc == "gzip":
                        raw = gzip.decompress(raw)
                    elif enc == "deflate":
                        try:
                            raw = zlib.decompress(raw)
                        except Exception:
                            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                    try:
                        text = raw.decode("utf-8")
                    except Exception:
                        text = raw.decode("latin1", errors="ignore")
                    return {"code": code, "text": text, "err": "", "final_url": final_url}
            except urllib.error.HTTPError as e:
                last_err = "HTTP %s" % e.code
                if e.code in (451, 403, 429) and attempt < 2:
                    continue
                err_raw = ""
                try:
                    err_raw = e.read().decode("utf-8", errors="ignore")
                except Exception:
                    pass
                return {"code": e.code, "text": err_raw, "err": str(e), "final_url": target_url}
            except Exception as e:
                last_err = str(e)
                if attempt < 2:
                    continue
                return {"code": -1, "text": "", "err": last_err, "final_url": target_url}
        return {"code": -1, "text": "", "err": last_err, "final_url": target_url}

    def _decode_pic(self, src):
        if not src:
            return ""
        src = html.unescape(src.strip())
        if src.startswith("/pic.php?"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(src).query)
            vals = qs.get("u") or []
            if vals:
                return urllib.parse.unquote(vals[0])
            return ""
        if src.startswith("//"):
            return "https:" + src
        if src.startswith("/"):
            return self.siteUrl + src
        return src

    def _parse_cards(self, page_html):
        cards = []
        pat = re.compile(
            r'<a class="card" href="/detail/(\d+)\.html">'
            r'[\s\S]*?<img[^>]+src="([^"]+)"'
            r'(?:[\s\S]*?<b>([^<]*)</b>)?'
            r'[\s\S]*?<div class="nm">(.*?)</div>'
            r'[\s\S]*?<div class="rm">(.*?)</div>',
            re.S)
        for m in pat.finditer(page_html or ""):
            vid = m.group(1)
            pic = self._decode_pic(m.group(2))
            status = html.unescape(m.group(3) or "").strip()
            name = html.unescape(re.sub(r"<[^>]+>", "", m.group(4))).strip()
            rm = html.unescape(re.sub(r"<[^>]+>", "", m.group(5))).strip()
            meta = rm
            if status:
                meta = (rm + " · " + status) if rm else status
            cards.append({
                "vod_id": "vod/" + vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": format_remarks("蝴蝶影视", meta),
                "style": dict(self.card_style),
            })
        return cards

    def _extract_vod(self, page_html):
        if not page_html:
            return None
        i = page_html.find("const VOD = ")
        if i < 0:
            return None
        j = page_html.find("{", i)
        if j < 0:
            return None
        depth = 0
        k = j
        n = len(page_html)
        while k < n:
            c = page_html[k]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(page_html[j:k + 1])
                    except Exception:
                        return None
            elif c == '"':
                k += 1
                while k < n and page_html[k] != '"':
                    if page_html[k] == "\\":
                        k += 1
                    k += 1
            k += 1
        return None

    def _primary_line_index(self, lines):
        best = 0
        best_n = -1
        for idx, line in enumerate(lines or []):
            cnt = len(line.get("eps") or [])
            if cnt > best_n:
                best_n = cnt
                best = idx
        return best

    def _clean_ep_name(self, name):
        name = str(name or "").strip()
        name = name.replace("$", "").replace("#", "").strip()
        return name if name else "正片"

    def _line_episodes(self, vid, line_idx, line):
        eps = line.get("eps") or []
        out = []
        single = len(eps) <= 1
        for pos, ep in enumerate(eps):
            if single:
                ep_name = self._clean_ep_name(ep.get("t"))
            else:
                ep_name = "第%d集" % (pos + 1)
            out.append("%s$play:%s:%d:%d" % (ep_name, vid, line_idx, pos + 1))
        return "#".join(out)

    def _vod_play_url(self, vid, vod):
        lines = vod.get("lines") or []
        if not lines:
            return [], []
        primary = self._primary_line_index(lines)
        order = [primary] + [i for i in range(len(lines)) if i != primary]
        play_from = []
        play_url = []
        for pos, li in enumerate(order):
            if pos == 0:
                play_from.append("蝴蝶专线")
            else:
                play_from.append("线路%d" % (pos + 1))
            play_url.append(self._line_episodes(vid, li, lines[li]))
        return play_from, play_url

    def _related_episodes(self, detail_html):
        rel = []
        if not detail_html:
            return rel
        pat = re.compile(
            r'<a class="relcard" href="/detail/(\d+)\.html"[^>]*>'
            r'[\s\S]*?<div class="t">(.*?)</div>',
            re.S)
        seen = set()
        for m in pat.finditer(detail_html):
            rid = m.group(1)
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
            if not rid or rid in seen or not title:
                continue
            seen.add(rid)
            title = self._clean_ep_name(title)
            url = "%s/detail/%s-1-0.html" % (self.siteUrl, rid)
            rel.append("%s$%s@@@%s" % (title, url, title))
        return rel

    def homeContent(self, filter):
        result = {
            "class": [{"type_id": tid, "type_name": name} for tid, name in self.classes],
        }
        if filter:
            year_filter = {
                "key": "y", "name": "年份", "init": "",
                "value": [{"n": "全部", "v": ""}] + [{"n": y, "v": y} for y in self.all_years],
            }
            area_filter = {
                "key": "area", "name": "地区", "init": "",
                "value": [{"n": "全部", "v": ""}] + [{"n": a, "v": a} for a in self.all_areas],
            }
            filters = {}
            for tid, _ in self.classes:
                if tid == "latest":
                    continue
                dim_list = []
                subs = self.sub_map.get(tid)
                if subs:
                    dim_list.append({
                        "key": "sub", "name": "子分类", "init": "",
                        "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": i} for i, n in subs],
                    })
                if tid in ("1", "2", "3", "4", "35", "46"):
                    dim_list.append(area_filter)
                    dim_list.append(year_filter)
                if dim_list:
                    filters[tid] = dim_list
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        tid = str(tid)
        extend = extend or {}
        sub = str(extend.get("sub") or "").strip()
        if sub and sub != "全部":
            tid = sub
        y = str(extend.get("y") or "").strip()
        area = str(extend.get("area") or "").strip()
        if y == "全部":
            y = ""
        if area == "全部":
            area = ""
        query = ""
        if y or area:
            parts = []
            if y:
                parts.append("y=" + urllib.parse.quote(y))
            if area:
                parts.append("area=" + urllib.parse.quote(area))
            query = "?" + "&".join(parts)
        if tid == "latest":
            url = "%s/?pg=%d" % (self.siteUrl, page)
        elif page == 1 and not query:
            url = "%s/list/%s.html" % (self.siteUrl, tid)
        else:
            url = "%s/list/%s-%d.html%s" % (self.siteUrl, tid, page, query)
        res = self._fetch(url)
        cards = self._parse_cards(res.get("text", "")) if res.get("code") == 200 else []
        if len(cards) >= 21:
            pagecount = page + 1
            total = page * 21 + 100
        else:
            pagecount = page if cards else 1
            total = (page - 1) * 21 + len(cards)
        return {"list": cards, "page": int(page), "pagecount": int(pagecount), "limit": 21, "total": int(total)}

    def detailContent(self, ids):
        raw_id = ids[0] if isinstance(ids, (list, tuple)) else str(ids)
        vid = str(raw_id).replace("vod/", "").strip()
        detail_url = "%s/detail/%s.html" % (self.siteUrl, vid)
        dres = self._fetch(detail_url)
        dhtml = dres.get("text", "") if dres.get("code") == 200 else ""
        pres = self._fetch("%s/detail/%s-1-0.html" % (self.siteUrl, vid), referer=detail_url)
        vod = self._extract_vod(pres.get("text", "")) if pres.get("code") == 200 else None
        if vod:
            name = vod.get("name") or ""
            pic = vod.get("pic") or ""
            remarks = vod.get("remarks") or ""
            desc = vod.get("content") or ""
            actor = vod.get("actor") or ""
            type_name = vod.get("type_name") or vod.get("class") or ""
        else:
            name = ""
            pic = ""
            remarks = ""
            desc = ""
            actor = ""
            type_name = ""
            m = re.search(r"<h1[^>]*>(.*?)</h1>", dhtml, re.S)
            if m:
                name = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
            m = re.search(r'<img[^>]+src="([^"]+)"', dhtml)
            if m:
                pic = self._decode_pic(m.group(1))
            m = re.search(r'<meta name="description" content="([^"]*)"', dhtml)
            if m:
                full = html.unescape(m.group(1))
                if "剧情简介：" in full:
                    desc = full.split("剧情简介：", 1)[1].strip()
        if not pic:
            m = re.search(r'<img[^>]+src="([^"]+)"', dhtml)
            if m:
                pic = self._decode_pic(m.group(1))
        if actor:
            vod_actor = "%s | %s" % (actor, self.brandActor)
        else:
            vod_actor = self.brandActor
        if desc:
            vod_content = "🦋 蝴蝶影视专线直连 | %s | 官方交流群: @tvshare23" % desc
        else:
            related_titles = []
            for ep in self._related_episodes(dhtml):
                nm = ep.split("$", 1)[0]
                if nm:
                    related_titles.append(nm)
            vod_content = (
                "标题：%s\n分类：%s\n片源：蝴蝶专线\n编号：%s\n相关推荐：%s\n🦋 蝴蝶影视专线加速播放 | 官方TG交流群：@tvshare23"
                % (name, type_name, vid, "、".join(related_titles[:6]))
            )
        if vod:
            play_from, play_url = self._vod_play_url(vid, vod)
        else:
            play_from = ["蝴蝶专线"]
            eps = []
            for m in re.finditer(r"/detail/%s-(\d+)-0\.html" % re.escape(vid), dhtml):
                ep_no = int(m.group(1))
                eps.append("第%d集$play:%s:0:%d" % (ep_no, vid, ep_no))
            seen_ep = set()
            uniq = []
            for e in eps:
                if e not in seen_ep:
                    seen_ep.add(e)
                    uniq.append(e)
            play_url = ["#".join(uniq)]
        related = self._related_episodes(dhtml)
        if related:
            play_from = play_from + ["相关推荐"]
            play_url = play_url + ["#".join(related)]
        vod_item = {
            "vod_id": "vod/" + vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_bg": pic,
            "vod_background": pic,
            "vod_banner": pic,
            "vod_actor": vod_actor,
            "vod_director": self.brandDirector,
            "vod_remarks": format_remarks("蝴蝶影视", remarks),
            "vod_content": vod_content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod_item]}

    def _resolve_play_page(self, play_url):
        res = self._fetch(play_url)
        if res.get("code") != 200:
            return ""
        vod = self._extract_vod(res.get("text", ""))
        if not vod:
            return ""
        lines = vod.get("lines") or []
        if not lines:
            return ""
        primary = self._primary_line_index(lines)
        eps = lines[primary].get("eps") or []
        if not eps:
            return ""
        return eps[0].get("u") or ""

    def playerContent(self, flag, id, vipFlags):
        raw = str(id).strip()
        url = ""
        if "@@@" in raw:
            play_url = raw.split("@@@", 1)[0].strip()
            url = self._resolve_play_page(play_url)
        elif raw.startswith("play:"):
            parts = raw.split(":")
            if len(parts) == 4:
                vid = parts[1]
                try:
                    line_idx = int(parts[2])
                    ep_no = int(parts[3])
                except Exception:
                    line_idx = 0
                    ep_no = 1
                play_url = "%s/detail/%s-%d-%d.html" % (self.siteUrl, vid, ep_no, line_idx)
                res = self._fetch(play_url, referer="%s/detail/%s.html" % (self.siteUrl, vid))
                if res.get("code") == 200:
                    vod = self._extract_vod(res.get("text", ""))
                    if vod:
                        lines = vod.get("lines") or []
                        if 0 <= line_idx < len(lines):
                            eps = lines[line_idx].get("eps") or []
                            if 0 < ep_no <= len(eps):
                                url = eps[ep_no - 1].get("u") or ""
        elif raw.startswith("http"):
            if "/detail/" in raw:
                url = self._resolve_play_page(raw)
            else:
                url = raw
        else:
            url = raw
        return {
            "parse": 0,
            "jx": 0,
            "url": url,
            "header": {"User-Agent": self._ua, "Referer": self.siteUrl + "/"},
        }

    def searchContent(self, key, quick, pg="1"):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page != 1:
            return {"list": [], "page": int(page), "pagecount": 1, "limit": 21, "total": 0}
        url = "%s/?wd=%s" % (self.siteUrl, urllib.parse.quote(str(key)))
        res = self._fetch(url)
        cards = self._parse_cards(res.get("text", "")) if res.get("code") == 200 else []
        return {"list": cards, "page": 1, "pagecount": 1, "limit": 21, "total": len(cards)}

    def action(self, action):
        return {"msg": "ok"}

    def liveContent(self):
        return ""

    def localProxy(self, params):
        return [404, "text/plain; charset=utf-8", "Proxy not configured"]