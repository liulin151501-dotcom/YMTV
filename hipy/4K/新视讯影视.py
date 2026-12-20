# -*- coding: utf-8 -*-
"""
新视讯影视（m.sunnafh.com）· TVBox Python 采集源

站点形态：Next.js 前台 + 独立 JSON 接口（https://m.wxojcopfw.com/mw-movie）
    首页        /anonymous/v1/home/all/list?clientType=3&pageNum=1
    分类        /anonymous/video/list?type1={大类}&type={子类}&pageNum=&pageSize=
                其中「电影」的子类用中文题材过滤：v_class={题材}
    搜索        /anonymous/video/searchByWordPageable?keyword=&pageNum=&pageSize=
    详情        /anonymous/video/detail?id={vodId}
    播放地址    /anonymous/v2/video/episode/url?clientType=3&id={vodId}&nid={nid}
                返回同一集的多个清晰度：蓝光 1080 / 高清 720 / 标清 480
    后台详情页  /detail/{vodId}      播放页 /vod/play/{vodId}/{sid}/{nid}

清晰度：站点每次播放都返回 1080/720/480 三档，本采集源把三档写成三条独立播放线路
        「蓝光 1080P / 高清 720P / 标清 480P」，TVBox 里可直接在播放源菜单切换清晰度；
        切换后按线路名里的分辨率去取对应 m3u8。接口标记 needLogin 的档位本脚本照样返回
        站点自身下发的签名地址，不做任何绕过登录/付费校验的处理。

分类：5 大类（电影/电视剧/综艺/动漫/短剧）与站内全部有内容的子类共 37 个；
      站点的「其他综艺」「体育直播」类目内容为 0（体育直播走 /sports 直播流），
      未收录，避免 TVBox 出现点开无内容的空分类。

导入：TVBox「配置中心 → 数据源 → 添加」选 Python，粘贴本文件，extend 留空即可；
      可选 {"ua":"...","interval":0.3,"attempts":2,"timeout":8,"budget":12}

命令行：
    python sunnafh.py check | home | categories | category 1 1 | search 爱情 1 | detail 145291 | play 145291
"""

import json
import re
import socket
import sys
import threading
import time
import urllib.parse

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    _BaseSpider = object


BASE = "https://m.sunnafh.com"
API = "https://m.wxojcopfw.com/mw-movie"
API_HOST = "m.wxojcopfw.com"
SITE_HOST = "m.sunnafh.com"
DOH_ENDPOINTS = ("https://doh.pub/dns-query", "https://1.12.12.12/resolve")

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1")

PER_PAGE = 20
TIMEOUT = 8.0
ATTEMPTS = 2
BUDGET = 12.0
INTERVAL = 0.3
CACHE_TTL = 60.0

CATS = [
    ("1", "电影"),
    ("1#悬疑", "悬疑片"),
    ("1#动画", "动画片"),
    ("1#动作", "动作片"),
    ("1#战争", "战争片"),
    ("1#爱情", "爱情片"),
    ("1#喜剧", "喜剧片"),
    ("1#科幻", "科幻片"),
    ("1#冒险", "冒险片"),
    ("1#奇幻", "奇幻片"),
    ("1#恐怖", "恐怖片"),
    ("1#犯罪", "犯罪片"),
    ("1#剧情", "剧情片"),
    ("1#武侠", "武侠片"),
    ("1#伦理", "伦理片"),
    ("1#其他", "其他片"),
    ("2", "电视剧"),
    ("2:14", "国产剧"),
    ("2:15", "欧美剧"),
    ("2:16", "港台剧"),
    ("2:62", "日韩剧"),
    ("2:68", "其他剧"),
    ("3", "综艺"),
    ("3:69", "国产综艺"),
    ("3:70", "港台综艺"),
    ("3:72", "日韩综艺"),
    ("3:73", "欧美综艺"),
    ("4", "动漫"),
    ("4:75", "国产动漫"),
    ("4:76", "日韩动漫"),
    ("4:77", "欧美动漫"),
    ("88", "短剧"),
    ("88:94", "短剧·剧情"),
    ("88:96", "短剧·古装"),
    ("88:95", "短剧·爱情"),
    ("88:97", "短剧·悬疑"),
    ("88:98", "短剧·惊悚"),
]
CAT_NAME = dict(CATS)

# 清晰度 → 线路显示名（站点接口给的是 resolution + resolutionName）
QUALITY_ORDER = ((1080, "蓝光"), (720, "高清"), (480, "标清"))

_CFG = {"ua": UA, "interval": INTERVAL, "attempts": ATTEMPTS,
        "timeout": TIMEOUT, "budget": BUDGET}

_session = None
_sess_lock = threading.Lock()
_cache = {}
_cache_lock = threading.Lock()
_last_call = [0.0]
_pins = {}
_pin_lock = threading.Lock()
_pin_orig = [None]
_pin_applied = [False]


# ---------------------------------------------------------------- 网络

def _doh_all(host):
    if requests is None:
        return []
    sd = requests.Session()
    sd.trust_env = False
    sd.headers.update({"accept": "application/dns-json"})
    for url in DOH_ENDPOINTS:
        try:
            r = sd.get(url, params={"name": host, "type": "A"}, timeout=6)
            ips = [a["data"] for a in r.json().get("Answer", []) if a.get("type") == 1]
            if ips:
                return ips
        except Exception:
            continue
    return []


def _apply_pin():
    if _pin_applied[0]:
        return
    _pin_orig[0] = socket.getaddrinfo
    orig = _pin_orig[0]

    def gai(host, port, *args, **kwargs):
        ip = _pins.get(host)
        if ip:
            return orig(ip, port, *args, **kwargs)
        return orig(host, port, *args, **kwargs)

    socket.getaddrinfo = gai
    _pin_applied[0] = True


def pin_host(host):
    with _pin_lock:
        if host in _pins:
            return _pins[host]
    ips = _doh_all(host)
    ip = ips[0] if ips else ""
    if ip:
        with _pin_lock:
            _pins[host] = ip
        _apply_pin()
    return ip


def configure(extend):
    if not extend:
        return
    try:
        cfg = json.loads(extend) if isinstance(extend, str) else dict(extend or {})
    except Exception:
        return
    if not isinstance(cfg, dict):
        return
    ua = cfg.get("ua")
    if isinstance(ua, str) and ua.strip():
        _CFG["ua"] = ua.strip()
    for key, low, high in (("interval", 0.0, 5.0), ("timeout", 1.0, 20.0),
                           ("budget", 2.0, 25.0)):
        try:
            _CFG[key] = max(low, min(high, float(cfg.get(key))))
        except Exception:
            pass
    try:
        _CFG["attempts"] = max(1, min(3, int(cfg.get("attempts", ATTEMPTS))))
    except Exception:
        pass
    global _session
    with _sess_lock:
        _session = None


def _get_session():
    global _session
    if _session is not None:
        return _session
    with _sess_lock:
        if _session is None:
            s = requests.Session()
            s.trust_env = False
            s.headers.update({
                "User-Agent": _CFG["ua"],
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "client-type": "3",
                "Origin": BASE,
                "Referer": BASE + "/",
                "Connection": "keep-alive",
            })
            _session = s
    return _session


def _throttle():
    gap = _CFG["interval"] - (time.time() - _last_call[0])
    if gap > 0:
        time.sleep(gap)
    _last_call[0] = time.time()


def _cache_get(key):
    with _cache_lock:
        item = _cache.get(key)
        if item and time.time() - item[0] < CACHE_TTL:
            return item[1]
        if item:
            _cache.pop(key, None)
    return None


def _cache_put(key, value):
    with _cache_lock:
        _cache[key] = (time.time(), value)
        if len(_cache) > 200:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:80]:
                _cache.pop(k, None)


def api_get(path, params=None, use_cache=True):
    """调用站点 JSON 接口，返回 data 字段（失败返回 None）。"""
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    if use_cache:
        hit = _cache_get(url)
        if hit is not None:
            return hit
    pin_host(API_HOST)
    deadline = time.time() + _CFG["budget"]
    for attempt in range(_CFG["attempts"]):
        remain = deadline - time.time()
        if remain <= 0.4:
            break
        _throttle()
        try:
            r = _get_session().get(url, timeout=min(_CFG["timeout"], remain))
            if r.status_code != 200:
                time.sleep(0.3 * (attempt + 1))
                continue
            try:
                body = r.json()
            except Exception:
                break
            data = body.get("data")
            if body.get("code") == 200 and data is not None:
                _cache_put(url, data)
                return data
            if body.get("code") in (9530, 900404):
                break
            time.sleep(0.2 * (attempt + 1))
        except Exception:
            time.sleep(0.4 * (attempt + 1))
    return None


# ---------------------------------------------------------------- 数据整形

def _video(item):
    name = (item.get("vodName") or "").strip()
    pic = (item.get("vodPic") or "").strip()
    if pic.startswith("//"):
        pic = "https:" + pic
    return {
        "vod_id": str(item.get("vodId") or ""),
        "vod_name": name,
        "vod_pic": pic,
        "vod_remarks": (item.get("vodRemarks") or item.get("vodVersion") or "").strip(),
        "vod_year": str(item.get("vodYear") or item.get("vodPubdate") or "")[:4],
    }


def _video_list(data):
    if not isinstance(data, dict):
        return []
    out, seen = [], set()
    for item in data.get("list") or []:
        if not isinstance(item, dict):
            continue
        vid = str(item.get("vodId") or "")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        out.append(_video(item))
    return out


def _strip_html(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(text))
    try:
        import html as _h
        text = _h.unescape(text)
    except Exception:
        pass
    return re.sub(r"\s+", " ", text.replace("\u3000", " ")).strip()


def _brief(remarks, serial, year, area):
    parts = [x for x in (remarks, serial, year, area) if x]
    return " / ".join(parts)


# ---------------------------------------------------------------- 采集源

class Spider(_BaseSpider):
    def __init__(self):
        try:
            _BaseSpider.__init__(self)
        except Exception:
            pass
        self.extend = ""

    def init(self, extend=""):
        self.extend = extend or ""
        configure(self.extend)

    def getName(self):
        return "新视讯影视"

    # ---- 首页
    def homeContent(self, filter=False):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CATS]
        data = api_get("/anonymous/v1/home/all/list",
                       {"clientType": 3, "pageNum": 1})
        videos, seen = [], set()
        if isinstance(data, dict):
            for key in ("homeNewMoviePageData", "homeBroadcastPageData",
                        "newestTvPageData", "newestVarietyPageData",
                        "newestCartoonPageData", "newestShortTvPageData",
                        "homeManagerPageData", "homeTrailerPageData"):
                for v in _video_list(data.get(key)):
                    if v["vod_id"] not in seen:
                        seen.add(v["vod_id"])
                        videos.append(v)
        if not videos:
            videos = self._category("1", 1)["list"]
        return {"class": classes, "list": videos}

    def homeVideoContent(self):
        return {"list": self.homeContent().get("list") or []}

    # ---- 分类
    def _category(self, tid, pg):
        tid = str(tid or "1")
        base, _, sub = tid.partition("#")
        if not sub:
            base, _, sub = tid.partition(":")
            kind = "type" if sub else ""
        else:
            kind = "v_class"
        params = {"pageNum": pg, "pageSize": PER_PAGE}
        base = base or "1"
        params["type1"] = base
        if sub:
            params[kind] = sub
        data = api_get("/anonymous/video/list", params)
        videos = _video_list(data)
        total_page = 1
        if isinstance(data, dict):
            try:
                total_page = max(1, int(data.get("totalPage") or 1))
            except Exception:
                total_page = 1
        if not isinstance(data, dict):
            total_page = pg + 1 if len(videos) >= PER_PAGE else pg
        return {
            "page": pg,
            "pagecount": max(total_page, pg),
            "limit": PER_PAGE,
            "total": max(total_page, pg) * PER_PAGE,
            "list": videos,
        }

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        return self._category(tid, pg)

    # ---- 搜索
    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": PER_PAGE, "total": 0}
        data = api_get("/anonymous/video/searchByWordPageable",
                       {"keyword": key, "pageNum": pg, "pageSize": PER_PAGE})
        videos = _video_list(data)
        pages = pg
        if isinstance(data, dict):
            try:
                pages = max(1, int(data.get("totalPage") or 1))
            except Exception:
                pages = pg
        else:
            pages = pg + 1 if len(videos) >= PER_PAGE else pg
        return {"list": videos, "page": pg, "pagecount": max(pages, pg),
                "limit": PER_PAGE, "total": max(pages, pg) * PER_PAGE}

    # ---- 详情（含清晰度线路）
    def _qualities(self, vid, nid):
        """取某一集的清晰度清单，返回 [(分辨率, 名称, url)]，按高→低排序。"""
        data = api_get("/anonymous/v2/video/episode/url",
                       {"clientType": 3, "id": vid, "nid": nid})
        out = []
        for item in (data or {}).get("list") or [] if isinstance(data, dict) else []:
            try:
                res = int(item.get("resolution") or 0)
            except Exception:
                res = 0
            name = (item.get("resolutionName") or "").strip() or ("%dP" % res if res else "默认")
            url = (item.get("url") or "").strip()
            if url:
                out.append((res, name, url, bool(item.get("needLogin"))))
        out.sort(key=lambda x: -x[0])
        return out

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        m = re.search(r"\d+", str(vid or ""))
        vid = m.group(0) if m else str(vid)
        data = api_get("/anonymous/video/detail", {"id": vid})
        if not isinstance(data, dict):
            return {"list": []}

        name = (data.get("vodName") or "").strip()
        pic = (data.get("vodPic") or "").strip()
        if pic.startswith("//"):
            pic = "https:" + pic
        episodes = [e for e in (data.get("episodeList") or []) if isinstance(e, dict)]
        nids = [(str(e.get("nid") or ""), (e.get("name") or "").strip(), e.get("sort"))
                for e in episodes if e.get("nid")]

        # 用第一集探出该片可用的清晰度档位
        qualities = self._qualities(vid, nids[0][0]) if nids else []
        if not qualities:
            qualities = [(0, "默认", "", False)]

        def ep_label(idx, raw):
            raw = (raw or "").strip()
            if len(nids) == 1:
                return "正片"
            if raw and not re.fullmatch(r"\d{1,4}", raw):
                return raw
            try:
                return "第%d集" % (int(idx) + 1)
            except Exception:
                return raw or ("第%d集" % (idx + 1))

        froms, urls = [], []
        for res, qname, _qurl, _need in qualities:
            label = "%s %dP" % (qname, res) if res else qname
            froms.append(label)
            eps = []
            for i, (nid, raw, _sort) in enumerate(nids):
                eps.append("%s$%s|%s|%d" % (ep_label(i, raw), vid, nid, res))
            urls.append("#".join(eps))

        content = _strip_html(data.get("vodContent"))[:600]
        info = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_year": str(data.get("vodYear") or data.get("vodPubdate") or "")[:4],
            "vod_area": (data.get("vodArea") or "").strip(),
            "vod_remarks": _brief((data.get("vodRemarks") or "").strip(),
                                  (data.get("vodSerial") or "").strip(),
                                  "",
                                  (data.get("vodVersion") or "").strip()),
            "vod_actor": (data.get("vodActor") or "").strip(),
            "vod_director": (data.get("vodDirector") or "").strip(),
            "vod_content": content,
            "vod_play_from": "$$$".join(froms),
            "vod_play_url": "$$$".join(urls),
        }
        return {"list": [info]}

    # ---- 播放：按线路名里的分辨率取对应清晰度
    def playerContent(self, flag, pid, vipFlags=None):
        pid = str(pid or "").strip()
        header = {"User-Agent": _CFG["ua"], "Referer": BASE + "/"}
        if self.isVideoFormat(pid):
            return {"parse": 0, "playUrl": "", "url": pid, "header": header}

        m = re.match(r"^(\d+)\|(\d+)(?:\|(\d+))?$", pid)
        if not m:
            mm = re.search(r"(\d{3,10})", pid)
            if not mm:
                return {"parse": 1, "playUrl": "", "url": pid, "header": header}
            return {"parse": 1, "playUrl": "", "url": BASE + "/detail/" + mm.group(1),
                    "header": header}
        vid, nid = m.group(1), m.group(2)
        want = 0
        if m.group(3):
            try:
                want = int(m.group(3))
            except Exception:
                want = 0
        if not want:
            got = re.findall(r"(\d{3,4})", str(flag or ""))
            want = int(got[0]) if got else 0
        if not want:
            text = str(flag or "")
            for res, qname in QUALITY_ORDER:      # 线路名只有中文时按名称对档
                if qname and qname in text:
                    want = res
                    break

        qualities = self._qualities(vid, nid)
        if not qualities:
            return {"parse": 1, "playUrl": "", "url": BASE + "/detail/" + vid,
                    "header": header}
        chosen = None
        if want:
            for q in qualities:
                if q[0] == want:
                    chosen = q
                    break
            if chosen is None:
                chosen = min(qualities, key=lambda q: (abs(q[0] - want), q[3] if q[0] else 0))
        if chosen is None:
            chosen = qualities[0]
        return {"parse": 0, "playUrl": "", "url": chosen[2], "header": header}

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv)(\?|$)", url or "", re.I))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        global _session
        with _sess_lock:
            _session = None
        with _cache_lock:
            _cache.clear()


# ---------------------------------------------------------------- 命令行自测

def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2)[:3500])


def main(argv):
    sp = Spider()
    sp.init("")
    args = argv[1:]
    cmd = args[0] if args else "check"

    if cmd == "check":
        t0 = time.time()
        home = sp.homeContent()
        print("首页: 分类 %d | 条目 %d | 耗时 %.2fs"
              % (len(home["class"]), len(home["list"]), time.time() - t0))
        _print(home["list"][:2])
    elif cmd == "home":
        _print(sp.homeContent())
    elif cmd == "categories":
        for c in sp.homeContent()["class"]:
            print("  %-10s %s" % (c["type_id"], c["type_name"]))
    elif cmd == "category":
        tid = args[1] if len(args) > 1 else "1"
        pg = args[2] if len(args) > 2 else "1"
        r = sp.categoryContent(tid, pg)
        print("分类 %s 第 %s 页 | pagecount %s | 条目 %d" % (tid, pg, r["pagecount"], len(r["list"])))
        _print(r["list"][:2])
    elif cmd == "search":
        kw = args[1] if len(args) > 1 else "爱情"
        pg = args[2] if len(args) > 2 else "1"
        r = sp.searchContent(kw, False, pg)
        print("搜索 %r 第 %s 页 | pagecount %s | 条目 %d" % (kw, pg, r["pagecount"], len(r["list"])))
        _print(r["list"][:2])
    elif cmd == "detail":
        _print(sp.detailContent([args[1] if len(args) > 1 else "145291"]))
    elif cmd == "play":
        vid = args[1] if len(args) > 1 else "145291"
        line = args[2] if len(args) > 2 else "蓝光 1080P"
        det = sp.detailContent([vid])["list"][0]
        eps = det["vod_play_url"].split("$$$")[0].split("#")[0]
        pid = eps.split("$", 1)[1] if "$" in eps else eps
        print(json.dumps(sp.playerContent(line, pid), ensure_ascii=False))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
