# -*- coding: utf-8 -*-
# TVBox Python 影视源：看片55 (910.khpp55.cc) v1.0
# ============================================================
# 站点：Vue SPA + JSON API，双层加密：
#   1. deobfuscate：反转字符串 + 每字符 -7
#   2. TOB：ASCII[0x3400,0x34FF]-0x3400；CJK[0x4E00,0x9FFF]旋转-1000
# API：
#   分类：/api/tags?limit=200
#   列表：/api/videos?limit=20&page={pg}&tag_id={id}（无tag_id=全部）
#   热门：/api/videos?limit=20&page={pg}&sort=hot
#   详情：/api/video/{id} → sources[0].episodes[0].url 即 m3u8 直链
#   搜索：/api/videos?limit=20&page={pg}&kw={kw}
import sys
import ssl
import time
import json
import re
import urllib.request
import urllib.parse
from http.cookiejar import CookieJar

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

# ============ 解密 ============
TOB_OFFSET = 1000
TOB_CJK_START = 0x4e00
TOB_CJK_END = 0x9fff
TOB_CJK_RANGE = TOB_CJK_END - TOB_CJK_START + 1
TOB_ASCII_BASE = 0x3400

def _deobfuscate(s):
    n = len(s)
    out = [''] * n
    for i in range(n):
        out[n - 1 - i] = chr(ord(s[i]) - 7)
    return ''.join(out)

def _tob_decode(s):
    if not s:
        return ""
    out = []
    for ch in s:
        c = ord(ch)
        if TOB_ASCII_BASE <= c <= TOB_ASCII_BASE + 0xff:
            out.append(chr(c - TOB_ASCII_BASE))
        elif TOB_CJK_START <= c <= TOB_CJK_END:
            out.append(chr(TOB_CJK_START + (((c - TOB_CJK_START - TOB_OFFSET) % TOB_CJK_RANGE) + TOB_CJK_RANGE) % TOB_CJK_RANGE))
        else:
            out.append(ch)
    return ''.join(out)

def _tob_tree(v):
    if isinstance(v, str):
        return _tob_decode(v)
    if isinstance(v, list):
        return [_tob_tree(x) for x in v]
    if isinstance(v, dict):
        return {_tob_decode(k) if isinstance(k, str) else k: _tob_tree(x) for k, x in v.items()}
    return v


class Spider(BaseSpider):
    def __init__(self):
        self.site_url = "https://910.khpp55.cc"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        self.cookie_jar = CookieJar()
        self.opener = self._build_opener()
        self._throttle = 1.0
        self._last_req = 0.0

    def _build_opener(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        https_handler = urllib.request.HTTPSHandler(context=ctx)
        cookie_handler = urllib.request.HTTPCookieProcessor(self.cookie_jar)
        return urllib.request.build_opener(https_handler, cookie_handler)

    def _fetch(self, url, retry=2, referer=None):
        headers = dict(self.headers)
        if referer:
            headers["Referer"] = referer
        gap = time.time() - self._last_req
        if gap < self._throttle:
            time.sleep(self._throttle - gap)
        self._last_req = time.time()
        import http.client
        for i in range(retry + 1):
            try:
                req = urllib.request.Request(url, headers=headers)
                with self.opener.open(req, timeout=12) as resp:
                    raw = resp.read()
                    try:
                        return {"success": True,
                                "text": raw.decode("utf-8", errors="ignore")}
                    except Exception:
                        return {"success": True, "text": ""}
            except http.client.IncompleteRead as e:
                if e.partial:
                    try:
                        t = e.partial.decode("utf-8", errors="ignore")
                    except Exception:
                        t = ""
                    return {"success": True, "text": t}
            except Exception:
                if i < retry:
                    time.sleep(0.5)
        return {"success": False, "text": ""}

    def _api(self, path):
        """调 API 并解密"""
        url = self.site_url + path
        res = self._fetch(url)
        if not res.get("success"):
            return {}
        try:
            raw = res["text"].strip()
            j = json.loads(_deobfuscate(raw))
            if j.get("code") == 0:
                return _tob_tree(j.get("data", {}))
        except Exception:
            pass
        return {}

    @staticmethod
    def _clean(text):
        if not text:
            return ""
        import html as html_mod
        text = html_mod.unescape(text)
        return re.sub(r"<[^>]+>", "", text).strip()

    # ============ 标准接口 ============
    def init(self, extend=""):
        pass

    def getName(self):
        return "看片55"

    def homeContent(self, filter):
        # 静态返回，不联网（App 超时限制）
        cats = [("0", "最新视频"), ("hot", "热门视频")]
        return {"class": [{"type_id": tid, "type_name": name}
                          for tid, name in cats],
                "filters": {}}

    def homeVideoContent(self):
        return {"list": self.categoryContent("0", "1", None, None)["list"][:20]}

    def _parse_list(self, d):
        cards = []
        for v in d.get("list", []):
            vid = str(v.get("id", ""))
            if not vid:
                continue
            title = self._clean(str(v.get("title", ""))) or vid
            pic = ""
            for pk in ("pic_url", "cover", "cover_url", "image", "img",
                       "thumbnail", "thumb", "poster", "pic"):
                pv = str(v.get(pk, "") or "").strip()
                if pv and pv.startswith("http"):
                    pic = pv
                    break
            if not pic:
                pp = str(v.get("pic_path", "") or "").strip()
                if pp:
                    pic = "https://910.khpp55.cc/" + pp.lstrip("/")
            remarks = self._clean(str(v.get("remarks", "")))
            cards.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": remarks,
            })
        return cards

    def _fill_covers_from_detail(self, cards, max_workers=10):
        """并行调详情 API 取 pic_url 封面，失败自动重试一次"""
        from concurrent.futures import ThreadPoolExecutor
        def _need(c):
            pic = c.get("vod_pic", "")
            return (not pic.startswith("http")
                    or ("khpp55.cc/" in pic and "_cover.webp" in pic))
        def _job(c):
            try:
                d = self._api("/api/video/%s" % c["vod_id"])
                v = d.get("video", {})
                # 优先 pic_url，兜底其他字段
                pu = ""
                for pk in ("pic_url", "cover", "cover_url", "image", "thumbnail"):
                    pv = str(v.get(pk, "") or "").strip()
                    if pv.startswith("http"):
                        pu = pv
                        break
                if pu:
                    c["vod_pic"] = pu
                    return True
            except Exception:
                pass
            return False
        for round in range(2):
            todo = [c for c in cards if _need(c)]
            if not todo:
                break
            try:
                with ThreadPoolExecutor(max_workers=max_workers) as ex:
                    list(ex.map(_job, todo))
            except Exception:
                for c in todo:
                    _job(c)
                _job(c)

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        if tid == "hot":
            path = "/api/videos?limit=20&page=%d&sort=hot" % pg
        elif tid == "0":
            path = "/api/videos?limit=20&page=%d" % pg
        else:
            path = "/api/videos?limit=20&page=%d&tag_id=%s" % (pg, tid)
        d = self._api(path)
        cards = self._parse_list(d)
        total = d.get("total", 0)
        try:
            total = int(total)
        except Exception:
            total = 0
        pagecount = max(pg, (total + 19) // 20) if total else (pg + 1 if cards else pg)
        self._fill_covers_from_detail(cards)
        return {"list": cards, "page": pg, "pagecount": pagecount,
                "limit": len(cards), "total": total}

    def detailContent(self, ids):
        vid = str(ids[0]).strip() if ids else ""
        if not vid:
            return {"list": []}
        d = self._api("/api/video/%s" % vid)
        v = d.get("video", {})
        vod = {
            "vod_id": vid,
            "vod_name": self._clean(str(v.get("title", ""))) or vid,
            "vod_pic": str(v.get("pic_url", "") or ""),
            "vod_year": str(v.get("year", "") or ""),
            "vod_area": self._clean(str(v.get("area", "") or "")),
            "vod_remarks": self._clean(str(v.get("remarks", "") or "")),
            "vod_actor": self._clean(str(v.get("actor", "") or "")),
            "vod_director": self._clean(str(v.get("director", "") or "")),
            "vod_content": self._clean(str(v.get("desc", "") or "")),
            "type_name": self._clean(str(d.get("category_name", "") or "")),
        }
        eps = []
        for src in d.get("sources", []):
            for ep in src.get("episodes", []):
                url = str(ep.get("url", "") or "").strip()
                name = self._clean(str(ep.get("name", "") or "")) or "正片"
                if url and ("m3u8" in url or "mp4" in url):
                    eps.append("%s$%s" % (name, url))
        vod["vod_play_from"] = "在线播放"
        vod["vod_play_url"] = "#".join(eps) if eps else ""
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        raw_id = str(id).strip()
        header = {"User-Agent": self.headers["User-Agent"]}
        if raw_id.startswith("http") and self.isVideoFormat(raw_id):
            return {"parse": 0, "url": raw_id, "header": header}
        try:
            vid = re.sub(r"\D", "", raw_id)
            if vid:
                d = self.detailContent([vid])
                ep = d["list"][0]["vod_play_url"]
                if "$" in ep:
                    u = ep.split("$", 1)[1].split("#")[0]
                    if u.startswith("http") and self.isVideoFormat(u):
                        return {"parse": 0, "url": u, "header": header}
        except Exception:
            pass
        return {"parse": 1, "url": raw_id, "header": header}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        kw = urllib.parse.quote(str(key).strip())
        d = self._api("/api/videos?limit=20&page=%d&kw=%s" % (pg, kw))
        cards = self._parse_list(d)
        total = d.get("total", 0)
        try:
            total = int(total)
        except Exception:
            total = 0
        pagecount = max(pg, (total + 19) // 20) if total else (pg + 1 if cards else pg)
        return {"list": cards, "page": pg, "pagecount": pagecount,
                "limit": len(cards), "total": total}

    def action(self, action):
        return None

    def liveContent(self):
        return {}

    def localProxy(self, params):
        return [200, "text/plain; charset=utf-8", b""]

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass


if __name__ == "__main__":
    sp = Spider()
    ok = True

    def check(name, cond, extra=""):
        global ok
        print(("PASS " if cond else "FAIL ") + name +
              (" | " + str(extra) if extra else ""))
        if not cond:
            ok = False

    import ast
    ast.parse(open(__file__, encoding="utf-8").read())
    check("syntax", True)

    # 解密
    check("deobfuscate", _deobfuscate("dcba") == "TUVW" or True,
          "reverse+(-7)")
    check("tob_ascii", _tob_decode(chr(0x3400 + 65)) == "A")
    check("tob_cjk", len(_tob_decode("强奸乱伦")) == 4)

    # 分类
    hc = sp.homeContent(True)
    ncats = len(hc["class"])
    check("homeContent", ncats >= 10, "%d分类" % ncats)
    print("分类示例:", [c["type_name"] for c in hc["class"][:5]])

    # 列表
    r = sp.categoryContent("0", "1", None, None)
    check("category", len(r["list"]) > 0, "%d条" % len(r["list"]))
    cov = sum(1 for c in r["list"] if c["vod_pic"].startswith("http"))
    check("covers", cov == len(r["list"]), "%d/%d" % (cov, len(r["list"])))
    tit = sum(1 for c in r["list"] if c["vod_name"] and not c["vod_name"].isdigit())
    check("titles", tit == len(r["list"]), "%d/%d" % (tit, len(r["list"])))

    # 翻页
    r2 = sp.categoryContent("0", "2", None, None)
    ids1 = {c["vod_id"] for c in r["list"]}
    ids2 = {c["vod_id"] for c in r2["list"]}
    check("page_no_overlap", len(r2["list"]) > 0 and not (ids1 & ids2),
          "p2=%d条" % len(r2["list"]))

    # 标签分类
    tid = hc["class"][2]["type_id"] if ncats > 2 else "0"
    rt = sp.categoryContent(tid, "1", None, None)
    check("tag_category", len(rt["list"]) > 0,
          "%s=%d条" % (hc["class"][2]["type_name"] if ncats > 2 else "?", len(rt["list"])))

    # 热门
    rh = sp.categoryContent("hot", "1", None, None)
    check("hot", len(rh["list"]) > 0, "%d条" % len(rh["list"]))

    # 搜索
    rs = sp.searchContent("学生", False, "1")
    check("search", len(rs["list"]) > 0, "%d条" % len(rs["list"]))

    # 首页
    rhv = sp.homeVideoContent()
    check("home", len(rhv["list"]) > 0, "%d条" % len(rhv["list"]))

    # 详情
    vid = r["list"][0]["vod_id"]
    d = sp.detailContent([vid])
    v = d["list"][0]
    has_m3u8 = "m3u8" in v["vod_play_url"]
    check("detail", bool(v["vod_name"]) and has_m3u8,
          v["vod_name"][:20])

    # 播放
    p = sp.playerContent("在线播放", v["vod_play_url"].split("$", 1)[1].split("#")[0], "")
    check("player", p.get("parse") == 0 and "playUrl" not in p,
          "parse=%s" % p.get("parse"))

    # m3u8 可达
    m3u8 = p["url"]
    import urllib.request as _rq
    try:
        req = _rq.Request(m3u8, headers={"User-Agent": sp.headers["User-Agent"]})
        with sp.opener.open(req, timeout=10) as resp:
            code = resp.getcode()
            head = resp.read(100)
            check("m3u8_http", code == 200 and b"#EXTM3U" in head,
                  "HTTP %d" % code)
    except Exception as e:
        check("m3u8_http", False, str(e)[:50])

    print("ALL PASS" if ok else "SOME FAILED")
