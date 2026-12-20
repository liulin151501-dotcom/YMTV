# -*- coding: utf-8 -*-
"""
站点信息：
  名称: 阅读源（Legado 书源聚合服务）
  服务: 本机 / 局域网上的「阅读源 Node 服务」(index.js)，默认 http://127.0.0.1:13000
  内容类型: 小说 (novel://)
  特殊说明: 本文件是「代理型」书源——数据全部来自 Node 服务（3000+ 乐读书源聚合成一套 T3 接口）。
            分类 = 书源，书 = 条目，章节 = 剧集，正文 = novel:// 的 JSON 负载。
  最后验证时间: 2026-11-19
  适配版本: 阅读源Node版_v3（服务端 /health-report 可用来隐藏跑不通的书源）

配置（在阅读器 / 影视+ 里给这个源填 ext，三种写法都行）：
  1) 只填地址：
        http://192.168.1.10:13000
  2) 填 JSON（推荐）：
        {"base":"http://192.168.1.10:13000","play_base":"http://192.168.1.10:13000","mode":"novel","timeout":25}
  3) 不填：依次用环境变量 LEGADO_NODE_BASE、DEFAULT_BASE、FALLBACK_BASES 探测

ext 可用的键：
  base          服务地址（必须能被播放器所在设备访问到）
  play_base     写进播放地址的地址，默认等于 base
  mode          出正文的方式：novel（默认，novel:// 契约）
                          webview（返回排版好的 HTML，播放器不认 novel:// 时用）
                          direct（直接给纯文本地址）
  timeout       单次请求超时秒数，默认 25
  hide          要隐藏的分类（书源下标）列表，如 ["3","7"]
  only_working  只显示体检通过的书源：true / false（默认 false，服务端要有 health.json）
  max_ep        详情里最多返回多少章，0 = 全部（默认 0）
  search_only   只在这些书源里搜索，填下标列表，如 [0,2,5]；不填 = 全部
  search_limit  搜索返回上限，默认 60
  max_categories 分类（书源）最多显示多少个，0 = 全部（默认 0）
  only_channel  只显示有分类页的书源：true / false（默认 false）
  hide_dead     隐藏服务端标记为临时失败的书源：true / false（默认 false）
  filters_mode  筛选表：full（首页全量，默认）/ current（分类页只给当前源）/ none

  —— 以下是「小说阅读器不跳转 / 被当成视频播放」的加固项（v4 新增）——
  play_from     播放源名称，默认「小说」。覆盖上游返回的 letv/m3u8 之类视频源名，
                避免壳按源名直接挑视频内核。
  novel_max     novel:// 里最多放多少字符，默认 120000。超出在段落边界截断并加提示，
                因为壳把 novel:// 走 Intent/Binder 传，超约 1MB 就抛 TransactionTooLargeException。
  novel_hard    payload 超过多少字节自动改走 webview 通道，默认 700000。
  novel_escape  URI 危险字符处理：uri（默认，把 # % & ? 转成 \\uXXXX）/ full（全 ASCII）/ off
  novel_fallback  novel 通道 payload 过大时的兜底：webview（默认）/ direct / none
  novel_alias   额外输出 name/txt 字段别名：true / false（默认 false，个别壳只认这几个键）
"""

import json
import os
import sys
import time
from urllib.parse import urlencode, quote

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def fetch(self, *a, **k):
            return None

        def post(self, *a, **k):
            return None

try:
    import requests
except Exception:
    requests = None


def _abs_url(base, path):
    """拼地址：相对路径补域名，绝对路径原样返回"""
    path = str(path or '').strip()
    if not path:
        return base
    if path.lower().startswith(('http://', 'https://')):
        return path
    if not path.startswith('/'):
        path = '/' + path
    return base.rstrip('/') + path


class Spider(BaseSpider):

    DEFAULT_BASE = 'http://127.0.0.1:13000'
    # 探测不到时依次再试（容器里连宿主机 / 同机备用端口）
    FALLBACK_BASES = ('http://host.docker.internal:13000', 'http://127.0.0.1:13001')
    TIMEOUT = 25
    PING_TIMEOUT = 4
    PLAY_MODE = 'novel'
    LIST_TTL = 60        # 分类 / 首页 / 搜索缓存秒数
    DETAIL_TTL = 600     # 详情缓存秒数
    TXT_TTL = 1800       # 正文缓存秒数
    PAGE_SIZE = 20
    CLASS_TTL = 300      # 分类表缓存秒数（分类很少变，别每次翻页都拉一遍）
    FILTER_TTL = 300

    def __init__(self):
        self._base = ''
        self._play_base = ''
        self._mode = self.PLAY_MODE
        self._timeout = self.TIMEOUT
        self._ext_raw = ''
        self._hide = set()
        self._only_working = False
        self._health = None
        self._max_ep = 0
        self._search_only = []
        self._search_limit = 60
        self._max_categories = 0
        self._only_channel = False
        self._hide_dead = False
        self._filters_mode = 'full'
        # —— 小说阅读器加固项 ——
        self._play_from = '小说'
        self._play_from_keep_upstream = False
        self._novel_max = 120000
        self._novel_hard = 700000
        self._novel_escape = 'uri'
        self._novel_fallback = 'webview'
        self._novel_alias = False
        self._cache = {}
        self._base_checked_at = 0
        self._name = '阅读源'

    # ---------- 框架入口 ----------

    def getName(self):
        return self._name

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def setExtendInfo(self, extend):
        self._apply_extend(extend)
        return None

    def init(self, extend=''):
        self._apply_extend(extend)
        return None

    def init_api(self, extend=''):
        return self.init(extend)

    def destroy(self):
        try:
            self._cache.clear()
            self._base_checked_at = 0
        except Exception:
            pass
        return None

    # ---------- 配置 ----------

    @staticmethod
    def _truthy(*vals):
        for v in vals:
            if v is None or v == '':
                continue
            if isinstance(v, str):
                return v.strip().lower() in ('1', 'true', 'yes', 'on')
            return bool(v)
        return False

    def _apply_extend(self, extend):
        if extend is None:
            return
        ext = str(extend).strip()
        if not ext:
            return
        if ext == self._ext_raw:
            return
        self._ext_raw = ext
        if ext.startswith('{'):
            try:
                cfg = json.loads(ext)
            except Exception:
                cfg = {}
            if not isinstance(cfg, dict):
                return
            base = str(cfg.get('base') or cfg.get('api') or cfg.get('host') or '').strip()
            if base:
                self._base = self._norm_base(base)
                if not self._play_base:
                    self._play_base = self._base
            pb = str(cfg.get('play_base') or cfg.get('playBase') or '').strip()
            if pb:
                self._play_base = self._norm_base(pb)
            mode = str(cfg.get('mode') or '').strip().lower()
            if mode in ('novel', 'webview', 'direct'):
                self._mode = mode
            try:
                if cfg.get('timeout'):
                    self._timeout = max(5, int(cfg.get('timeout')))
            except Exception:
                pass
            hide = cfg.get('hide')
            if isinstance(hide, (list, tuple)):
                self._hide = set(str(x) for x in hide)
            elif hide not in (None, ''):
                self._hide = set(x.strip() for x in str(hide).split(',') if x.strip())
            ow = cfg.get('only_working')
            if ow is None:
                ow = cfg.get('onlyWorking')
            if isinstance(ow, str):
                self._only_working = ow.strip().lower() in ('1', 'true', 'yes', 'on')
            elif ow is not None:
                self._only_working = bool(ow)
            try:
                self._max_ep = max(0, int(cfg.get('max_ep') or cfg.get('maxEp') or 0))
            except Exception:
                pass
            try:
                self._search_limit = max(10, int(cfg.get('search_limit') or cfg.get('searchLimit') or 60))
            except Exception:
                pass
            only = cfg.get('search_only') or cfg.get('searchOnly')
            if isinstance(only, (list, tuple)):
                self._search_only = [str(x) for x in only]
            elif only not in (None, ''):
                self._search_only = [x.strip() for x in str(only).split(',') if x.strip()]
            try:
                self._max_categories = max(0, int(cfg.get('max_categories') or cfg.get('maxCategories') or 0))
            except Exception:
                pass
            self._only_channel = self._truthy(cfg.get('only_channel'), cfg.get('onlyChannel'), self._only_channel)
            self._hide_dead = self._truthy(cfg.get('hide_dead'), cfg.get('hideDead'), self._hide_dead)
            fm = str(cfg.get('filters_mode') or cfg.get('filtersMode') or '').strip().lower()
            if fm in ('full', 'current', 'none'):
                self._filters_mode = fm
            # —— 小说阅读器加固项 ——
            pf = str(cfg.get('play_from') or cfg.get('playFrom') or '').strip()
            if pf:
                self._play_from = self._clean_play_name(pf) or self._play_from
            self._play_from_keep_upstream = self._truthy(
                cfg.get('play_from_keep'), cfg.get('playFromKeep'), self._play_from_keep_upstream)
            try:
                if cfg.get('novel_max') or cfg.get('novelMax'):
                    self._novel_max = max(2000, int(cfg.get('novel_max') or cfg.get('novelMax')))
            except Exception:
                pass
            try:
                if cfg.get('novel_hard') or cfg.get('novelHard'):
                    self._novel_hard = max(50000, int(cfg.get('novel_hard') or cfg.get('novelHard')))
            except Exception:
                pass
            esc = str(cfg.get('novel_escape') or cfg.get('novelEscape') or '').strip().lower()
            if esc in ('uri', 'full', 'off'):
                self._novel_escape = esc
            fb = str(cfg.get('novel_fallback') or cfg.get('novelFallback') or '').strip().lower()
            if fb in ('webview', 'direct', 'none'):
                self._novel_fallback = fb
            self._novel_alias = self._truthy(cfg.get('novel_alias'), cfg.get('novelAlias'), self._novel_alias)
        elif ext.lower().startswith(('http://', 'https://')):
            self._base = self._norm_base(ext)
            if not self._play_base:
                self._play_base = self._base

    @staticmethod
    def _norm_base(url):
        url = str(url or '').strip().rstrip('/')
        if url and not url.lower().startswith(('http://', 'https://')):
            url = 'http://' + url
        return url

    def _candidates(self):
        out, seen = [], set()

        def add(u):
            u = self._norm_base(u)
            if u and u not in seen:
                seen.add(u)
                out.append(u)

        add(self._base)
        add(os.environ.get('LEGADO_NODE_BASE', ''))
        add(self.DEFAULT_BASE)
        for u in self.FALLBACK_BASES:
            add(u)
        return out

    def _pick_base(self):
        """确定可用服务地址：命中过就复用，探测失败也不会抛异常"""
        now = time.time()
        if self._base and self._alive(self._base):
            return self._base
        if self._base and now - self._base_checked_at < 30:
            return self._base
        self._base_checked_at = now
        for cand in self._candidates():
            if self._alive(cand):
                self._base = cand
                return cand
        if not self._base:
            self._base = self._candidates()[0]
        return self._base

    def _alive(self, base):
        try:
            txt = self._http(base + '/ping', timeout=self.PING_TIMEOUT)
            return bool(json.loads(txt).get('ok'))
        except Exception:
            return False

    def _playbase(self):
        if not self._play_base:
            self._play_base = self._pick_base()
        return self._play_base

    # ---------- 网络 ----------

    @staticmethod
    def _headers():
        return {
            'User-Agent': 'Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36',
            'Accept': 'application/json,text/plain,*/*',
        }

    @staticmethod
    def _resp_text(resp):
        if resp is None:
            return ''
        if isinstance(resp, bytes):
            return resp.decode('utf-8', 'replace')
        if isinstance(resp, str):
            return resp
        for attr in ('text', 'content', 'body'):
            val = getattr(resp, attr, None)
            if isinstance(val, bytes):
                return val.decode('utf-8', 'replace')
            if isinstance(val, str):
                return val
        try:
            return json.dumps(resp, ensure_ascii=False)
        except Exception:
            return ''

    def _http(self, url, timeout=None):
        """先走框架 fetch，再 requests，最后 urllib —— 三种环境都能跑"""
        timeout = timeout or self._timeout
        hdr = self._headers()

        fetcher = getattr(self, 'fetch', None)
        if callable(fetcher):
            for call in (
                lambda: fetcher(url, headers=hdr, timeout=timeout),
                lambda: fetcher(url, hdr),
                lambda: fetcher(url),
            ):
                try:
                    txt = self._resp_text(call())
                    if txt:
                        return txt
                except TypeError:
                    continue
                except Exception:
                    break

        if requests is not None:
            try:
                r = requests.get(url, headers=hdr, timeout=timeout)
                r.encoding = 'utf-8'
                if r.text:
                    return r.text
            except Exception:
                pass

        import urllib.request
        req = urllib.request.Request(url, headers=hdr)
        with urllib.request.urlopen(req, timeout=timeout) as f:
            return f.read().decode('utf-8', 'replace')

    def _url(self, path, params=None):
        url = _abs_url(self._pick_base(), path)
        if params:
            url += ('&' if '?' in url else '?') + urlencode(params)
        return url

    def _get_json(self, path, params=None, ttl=0):
        url = self._url(path, params)
        now = time.time()
        if ttl:
            hit = self._cache.get(url)
            if hit and now - hit[0] < hit[1]:
                return hit[2]
        txt = self._http(url)
        try:
            data = json.loads(txt)
        except Exception:
            raise RuntimeError('接口返回不是 JSON：' + txt[:120])
        if isinstance(data, dict) and data.get('code') and not data.get('list'):
            raise RuntimeError(str(data.get('msg') or data.get('code')))
        if ttl:
            self._cache[url] = (now, ttl, data)
            if len(self._cache) > 200:
                for k in list(self._cache)[:80]:
                    self._cache.pop(k, None)
        return data

    # ---------- 书源健康状态 ----------

    def _health_map(self):
        """服务端体检结果 → {下标: 是否可用}，没有报告就返回 None"""
        if self._health is not None:
            return self._health
        try:
            d = self._get_json('/health-report', None, 600)
            results = d.get('results') if isinstance(d, dict) else None
            if isinstance(results, dict):
                self._health = {str(k): bool(v.get('ok')) for k, v in results.items() if isinstance(v, dict)}
            else:
                self._health = {}
        except Exception:
            self._health = {}
        return self._health

    def _keep_source(self, tid):
        tid = str(tid)
        if tid in self._hide:
            return False
        if self._only_working:
            hm = self._health_map()
            if hm and tid in hm and not hm[tid]:
                return False
        return True

    # ---------- 字段整理 ----------

    def _norm_class(self, classes):
        """分类 = 书源。名称、数量、顺序都按原样给，不砍数量（除非 ext 里设了 max_categories）。"""
        out, seen = [], set()
        for c in classes or []:
            if not isinstance(c, dict):
                continue
            tid = c.get('type_id', c.get('tid', ''))
            name = str(c.get('type_name') or c.get('name') or '').strip()
            if tid is None or tid == '':
                continue
            tid = str(tid)
            if tid in seen:
                continue
            if not self._keep_source(tid):
                continue
            if self._only_channel and not self._has_channel(c):
                continue
            if self._hide_dead and c.get('dead'):
                continue
            seen.add(tid)
            out.append({'type_id': tid, 'type_name': name or ('分类' + tid)})
        if self._max_categories:
            out = out[:self._max_categories]
        return out

    @staticmethod
    def _has_channel(c):
        """服务端会带 channels 计数；没有这个字段就当它有（老版本服务端）"""
        try:
            if 'channels' in c:
                return int(c.get('channels') or 0) > 0
        except Exception:
            return True
        return True

    def _norm_filters(self, raw):
        """筛选表归一化：标签一个不丢，缺「全部」就补，重复项去掉。

        T3 的 filters 结构是 {type_id: [{key, name, value:[{n,v}, ...]}]}，
        壳子（蜂蜜 / 影视+ / 影视仓）对 value 的长度没有限制，之前少的标签是服务端砍的。
        """
        out = {}
        if not isinstance(raw, dict):
            return out
        for tid, groups in raw.items():
            tid = str(tid)
            if not self._keep_source(tid):
                continue
            if not isinstance(groups, list):
                groups = [groups]
            norm_groups = []
            for g in groups:
                if not isinstance(g, dict):
                    continue
                vals = g.get('value')
                if vals is None:
                    vals = g.get('values')
                if isinstance(vals, dict):
                    vals = [vals]
                if not isinstance(vals, (list, tuple)):
                    continue
                items, seen = [], set()
                for v in vals:
                    if isinstance(v, dict):
                        n = str(v.get('n') or v.get('name') or '').strip()
                        vv = v.get('v')
                        if vv is None:
                            vv = v.get('value')
                        vv = '' if vv is None else str(vv)
                    else:
                        n, vv = str(v).strip(), str(v)
                    sig = (n, vv)
                    if sig in seen:
                        continue
                    seen.add(sig)
                    items.append({'n': n or vv or '全部', 'v': vv})
                if not items:
                    continue
                if not any(x['v'] == '' for x in items):
                    items.insert(0, {'n': '全部', 'v': ''})
                norm_groups.append({
                    'key': str(g.get('key') or 'channel'),
                    'name': str(g.get('name') or '频道'),
                    'value': items,
                })
            if norm_groups:
                out[tid] = norm_groups
        return out

    @staticmethod
    def _extract_channel(extend):
        """从 extend 里抠出用户选中的频道。

        壳子的传法五花八门，这里全都认：
          {'channel': '3'} / {'channel': {'v': '3'}} / '{"channel":"3"}'
          'channel=3&area=xx' / '3' / 'https://站点/分类/1.html'
        """
        keys = ('channel', 'ch', 'channelValue', 'value', 'v', 'cateId')
        if extend is None:
            return ''
        if isinstance(extend, dict):
            for k in keys:
                v = extend.get(k)
                if isinstance(v, dict):
                    v = v.get('v', v.get('value'))
                if isinstance(v, str) and v.strip():
                    return v.strip()
                if isinstance(v, (int, float)):
                    return str(v)
            return ''
        s = str(extend).strip()
        if not s:
            return ''
        if s.startswith('{') or s.startswith('['):
            try:
                obj = json.loads(s)
            except Exception:
                return ''
            if isinstance(obj, list):
                obj = obj[0] if obj else {}
            return Spider._extract_channel(obj) if isinstance(obj, dict) else ''
        if s.lower().startswith(('http://', 'https://')):
            return s
        if '=' in s or '&' in s:
            try:
                from urllib.parse import parse_qs
                q = parse_qs(s, keep_blank_values=True)
                for k in ('channel', 'ch'):
                    if q.get(k):
                        return str(q[k][0]).strip()
            except Exception:
                pass
            return ''
        return s

    @staticmethod
    def _norm_item(it, tid='', tname=''):
        if not isinstance(it, dict):
            it = {}
        return {
            'vod_id': str(it.get('vod_id') or ''),
            'vod_name': str(it.get('vod_name') or '').strip(),
            'vod_pic': str(it.get('vod_pic') or ''),
            'vod_remarks': str(it.get('vod_remarks') or ''),
            'vod_actor': str(it.get('vod_actor') or ''),
            'vod_director': '',
            'vod_area': str(it.get('vod_area') or ''),
            'vod_year': str(it.get('vod_year') or ''),
            'vod_lang': '',
            'type_id': str(it.get('type_id') or tid or ''),
            'type_name': str(it.get('type_name') or tname or ''),
            'vod_content': str(it.get('vod_content') or ''),
        }

    def _bundle(self):
        """首页数据包（class + filters + 首屏列表）一次拉，缓存共用，翻页不再重复拉。"""
        try:
            d = self._get_json('/api.php/provide/vod/', {'ac': 'list', 'first': '0'}, self.CLASS_TTL)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _classes(self):
        d = self._bundle()
        if d.get('class'):
            return self._norm_class(d.get('class'))
        return []

    def _filters(self):
        """全量筛选表（分类页被服务端裁剪时用它补齐）"""
        try:
            d = self._get_json('/filters', None, self.FILTER_TTL)
            f = d.get('filters') if isinstance(d, dict) else None
            return self._norm_filters(f)
        except Exception:
            return {}

    def _merge_filters(self, base, classes):
        """服务端按分类只给一份筛选表时，把缺的分类补回来（标签要全）"""
        if self._filters_mode == 'none':
            return base
        if not classes:
            return base
        if len(base) >= len(classes):
            return base
        extra = self._filters()
        if not extra:
            return base
        for tid, groups in extra.items():
            base.setdefault(tid, groups)
        return base

    @staticmethod
    def _clean_play_name(name):
        """章节名里不能出现 $ 和 #（它们是 T3 的分隔符）"""
        return str(name or '').replace('$', ' ').replace('#', ' ').strip()

    # ---------- novel:// 负载加固 ----------

    _CTRL = dict.fromkeys(range(0x00, 0x09))
    _CTRL.update(dict.fromkeys([0x0b, 0x0c] + list(range(0x0e, 0x20))))
    _CTRL[0x7f] = None

    @classmethod
    def _sanitize_text(cls, text):
        """正文净化：控制字符 / 孤立代理 / BOM 全部去掉，换行统一成 \\n。

        壳是用 Intent 把 novel:// 的 JSON 直接传给阅读器的，负载里只要有一个
        非法字符，json 解析就会整段失败，于是回退成「视频播放」。
        """
        s = str(text or '')
        if not s:
            return ''
        s = s.replace('\r\n', '\n').replace('\r', '\n')
        s = s.translate(cls._CTRL)
        s = s.replace('\ufeff', '').replace('\u200b', '').replace('\xa0', ' ')
        try:
            s = s.encode('utf-8', 'ignore').decode('utf-8')
        except Exception:
            pass
        # 连续空行收敛，避免阅读器排版炸开
        while '\n\n\n\n' in s:
            s = s.replace('\n\n\n\n', '\n\n\n')
        return s.strip()

    @classmethod
    def _truncate(cls, text, limit):
        """超长正文按段落边界截断，别把一句话劈成两半"""
        if limit <= 0 or len(text) <= limit:
            return text, False
        cut = text[:limit]
        pos = max(cut.rfind('\n'), cut.rfind('。'), cut.rfind('！'), cut.rfind('？'))
        if pos > limit * 0.6:
            cut = cut[:pos + 1]
        return cut, True

    @staticmethod
    def _uri_escape(payload, mode):
        """把 URI 里会被截断/误解码的字符改成 JSON 等价的 \\uXXXX 转义。

        壳拿到的 url 是字符串，但很多壳内部会过一道 Uri.parse 或 URLDecoder：
          - '#' 之后被当 fragment 丢掉  → JSON 截断，阅读器打不开
          - '%' 被当百分号编码          → 正文变乱码甚至解码异常
          - '&' / '?' 被当参数分隔       → 正文被切走
        转成 \\uXXXX 后 JSON 语义完全不变，但不再触发上面任何一条。
        """
        if mode == 'off':
            return payload
        if mode == 'full':
            return json.dumps(json.loads(payload), ensure_ascii=True)
        out = payload
        for ch, esc in (('#', '\\u0023'), ('%', '\\u0025'),
                        ('&', '\\u0026'), ('?', '\\u003f')):
            out = out.replace(ch, esc)
        return out

    def _novel_payload(self, chapter):
        """生成 novel:// 后面的那段 JSON，并给出真实字节数"""
        title = self._sanitize_text(chapter.get('title') or '')[:200]
        content, cut = self._truncate(self._sanitize_text(chapter.get('content') or ''),
                                      self._novel_max)
        obj = {'title': title, 'content': content}
        if self._novel_alias:
            obj['name'] = title
            obj['txt'] = content
        if cut:
            obj['content'] = content + '\n\n（本章过长，已截断显示；完整内容请改用 webview 模式或调大 novel_max）'
        raw = json.dumps(obj, ensure_ascii=False)
        raw = self._uri_escape(raw, self._novel_escape)
        return raw, len(raw.encode('utf-8')), cut

    @staticmethod
    def _encode_token(token):
        """章节点里有 # 或 $ 时加 q: 前缀并转义，否则整条 play_url 会被壳切错"""
        token = str(token or '')
        if '#' in token or '$' in token or token.startswith('q:'):
            return 'q:' + quote(token, safe='')
        return token

    @staticmethod
    def _decode_token(token):
        token = str(token or '')
        if token.startswith('q:'):
            from urllib.parse import unquote
            return unquote(token[2:])
        return token

    # ---------- 首页 ----------

    def homeContent(self, filter=False):
        classes, items, filters = [], [], {}
        d = self._bundle()
        if d.get('class'):
            classes = self._norm_class(d.get('class'))
            filters = self._norm_filters(d.get('filters'))
            for x in (d.get('list') or [])[:60]:
                items.append(self._norm_item(x))
        else:
            try:
                d2 = self._get_json('/sources', None, self.LIST_TTL)
                classes = self._norm_class([
                    {'type_id': s.get('type_id', s.get('index')), 'type_name': s.get('name'),
                     'channels': s.get('channels'), 'dead': s.get('dead')}
                    for s in (d2.get('sources') or [])
                ])
            except Exception:
                classes = []
        filters = self._merge_filters(filters, classes)
        # 只保留真正会显示的分类对应的筛选表，避免壳子渲染多余的标签组
        allowed = set(c['type_id'] for c in classes)
        filters = {k: v for k, v in filters.items() if k in allowed}
        return {'class': classes, 'filters': filters, 'list': items}

    def getHomeContent(self, filter=False):
        return self.homeContent(filter)

    def homeVideoContent(self):
        try:
            d = self._get_json('/api.php/provide/vod/', {'ac': 'list'}, self.LIST_TTL)
            classes = self._norm_class(d.get('class'))
            first = classes[0] if classes else {'type_id': '0', 'type_name': ''}
            return {'list': [self._norm_item(x, first['type_id'], first['type_name'])
                             for x in (d.get('list') or [])[:60]]}
        except Exception:
            return {'list': []}

    # ---------- 分类 ----------

    def categoryContent(self, tid, pg=1, filter=False, extend='', *args, **kwargs):
        tid = str(tid if tid not in (None, '') else '0')
        try:
            pg = max(1, int(str(pg)))
        except Exception:
            pg = 1

        # 频道：dict / JSON 串 / query string / 短序号 / 整条 URL 全部兼容
        channel = self._extract_channel(extend)
        if not channel and isinstance(extend, dict):
            # 有的壳把整个筛选对象塞进来：{"key":"channel","value":"3"}
            v = extend.get('value')
            if isinstance(v, str) and v.strip():
                channel = v.strip()

        name = ''
        for c in self._classes():
            if c['type_id'] == tid:
                name = c['type_name']
                break

        items, pagecount, total = [], 1, 0
        try:
            params = {'ac': 'list', 't': tid, 'pg': pg}
            if channel:
                params['channel'] = channel
            d = self._get_json('/api.php/provide/vod/', params, self.LIST_TTL)
            items = [self._norm_item(x, tid, name) for x in (d.get('list') or [])]
            try:
                pagecount = int(d.get('pagecount') or 999)
            except Exception:
                pagecount = 999
            try:
                total = int(d.get('total') or 9999)
            except Exception:
                total = 9999
            if not items and pg > 1:
                pagecount = pg
            if pagecount < pg:
                pagecount = pg
        except Exception:
            items, pagecount, total = [], 1, 0

        return {
            'list': items,
            'page': pg,
            'pagecount': pagecount,
            'limit': self.PAGE_SIZE,
            'total': total if total >= len(items) else len(items),
        }

    # ---------- 搜索 ----------

    def searchContent(self, key, quick=False, pg='1', *args, **kwargs):
        key = str(key or '').strip()
        if not key:
            return {'list': [], 'page': 1, 'pagecount': 1, 'total': 0}
        try:
            params = {'ac': 'detail', 'wd': key}
            if self._search_only:
                params['only'] = ','.join(self._search_only)
            d = self._get_json('/api.php/provide/vod/', params, self.LIST_TTL)
            seen, items = set(), []
            for x in (d.get('list') or []):
                it = self._norm_item(x)
                k = it['vod_id'] or it['vod_name']
                if not k or k in seen:
                    continue
                seen.add(k)
                items.append(it)
                if len(items) >= self._search_limit:
                    break
        except Exception:
            items = []
        return {'list': items, 'page': 1, 'pagecount': 1, 'total': len(items)}

    # ---------- 详情 + 章节 ----------

    def detailContent(self, ids):
        if isinstance(ids, (list, tuple, set)):
            id_list = [str(x) for x in ids if x]
        else:
            id_list = [x for x in str(ids or '').split(',') if x]
        if not id_list:
            return {'list': []}

        out = []
        for id in id_list:
            try:
                d = self._get_json('/api.php/provide/vod/',
                                   {'ac': 'detail', 'ids': id}, self.DETAIL_TTL)
                rows = d.get('list') or []
                if not rows:
                    continue
                x = rows[0]
                vod = self._norm_item(x)
                vod['vod_content'] = str(x.get('vod_content') or '')
                # 播放源名不能沿用上游的 letv/qq/m3u8 之类：部分壳按源名直接挑视频内核，
                # 一看到视频源名就把 novel:// 丢进视频通道，表现就是「只会当视频播放」。
                vod['vod_play_from'] = self._clean_play_name(
                    x.get('vod_play_from') if self._play_from_keep_upstream else self._play_from
                ) or self._play_from

                plays = []
                for piece in str(x.get('vod_play_url') or '').split('#'):
                    piece = piece.strip()
                    if not piece:
                        continue
                    if '$' in piece:
                        cname, cid = piece.split('$', 1)
                    else:
                        cname, cid = '正文', piece
                    cname = self._clean_play_name(cname) or ('第%d章' % (len(plays) + 1))
                    if not cid:
                        continue
                    plays.append('%s$%s' % (cname, self._encode_token(cid)))

                if self._max_ep and len(plays) > self._max_ep:
                    plays = plays[:self._max_ep]

                remarks = vod.get('vod_remarks') or ''
                if plays:
                    tail = '共%d章' % len(plays)
                    remarks = (remarks + ' | ' if remarks and tail not in remarks else '') + tail
                vod['vod_remarks'] = remarks
                vod['vod_play_url'] = '#'.join(plays)
                out.append(vod)
            except Exception:
                continue
        return {'list': out}

    # ---------- 播放（正文）----------

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or '').strip() or str(flag or '').strip()
        # 有些客户端把 "章节名$标记" 整段丢进来
        if '$' in raw and not raw.lower().startswith(('http://', 'https://')):
            raw = raw.split('$', 1)[1]
        raw = self._decode_token(raw)
        if not raw:
            return {'parse': 0, 'url': '', 'header': self._headers()}

        if self._mode == 'novel':
            chapter = self._fetch_chapter(raw)
            payload, size, cut = self._novel_payload(chapter)
            # 壳把 novel:// 通过 Intent 交给阅读器，超过 Binder 上限会直接抛
            # TransactionTooLargeException（部分 ROM 上限更低），表现就是退回视频播放。
            if size > self._novel_hard and self._novel_fallback != 'none':
                # 只有兜底才需要地址，别在 novel 主路径上白等 /ping 探测
                base = self._playbase()
                url = base + '/txt?f=' + quote(raw, safe='')
                if self._novel_fallback == 'webview':
                    url += '&fmt=html'
                return {'parse': 0, 'url': url, 'header': self._headers()}
            return {'parse': 0, 'url': 'novel://' + payload, 'header': self._headers()}

        base = self._playbase()

        if self._mode == 'direct':
            return {'parse': 0, 'url': base + '/txt?f=' + quote(raw, safe=''), 'header': self._headers()}

        return {
            'parse': 0,
            'url': base + '/txt?f=' + quote(raw, safe='') + '&fmt=html',
            'header': self._headers(),
        }

    def _fetch_chapter(self, token):
        """取正文，失败也返回结构完整的 dict，客户端不会因为空值崩掉"""
        cache_key = 'ch:' + token
        now = time.time()
        hit = self._cache.get(cache_key)
        if hit and now - hit[0] < hit[1]:
            return hit[2]

        title, content = '', ''
        try:
            d = self._get_json('/novel', {'f': token}, self.TXT_TTL)
            title = str(d.get('title') or '')
            content = str(d.get('content') or '')
        except Exception:
            try:
                content = self._http(self._url('/txt', {'f': token}))
            except Exception:
                content = ''

        if not content:
            content = '正文获取失败，请稍后重试（或检查阅读源服务是否在运行）'
        chapter = {'title': self._sanitize_text(title), 'content': self._sanitize_text(content)}
        self._cache[cache_key] = (now, self.TXT_TTL, chapter)
        return chapter


# ─────────────── 单独跑一遍自检 ───────────────
# python3 legado_t3.py                 # 用默认地址
# python3 legado_t3.py http://IP:13000 # 指定服务地址
if __name__ == '__main__':
    ext = sys.argv[1] if len(sys.argv) > 1 else ''
    sp = Spider()
    sp.init(ext)
    print('名称     :', sp.getName())
    print('服务地址 :', sp._pick_base())
    home = sp.homeContent(True)
    print('分类     :', len(home.get('class') or []), '个')
    for c in (home.get('class') or [])[:5]:
        print('           ', c['type_id'], c['type_name'])
    first = (home.get('class') or [{}])[0]
    # 前几个分类可能是死站，挨个试到有内容为止（最多试 8 个）
    cat = {'list': []}
    for c in (home.get('class') or [])[:8]:
        first = c
        cat = sp.categoryContent(c['type_id'], 1, True, '')
        print('分类内容 :', c['type_name'], '→', len(cat.get('list') or []), '条')
        if cat.get('list'):
            break
    if True:
        if cat.get('list'):
            print('           例:', cat['list'][0]['vod_name'])
            det = sp.detailContent([cat['list'][0]['vod_id']])
            if det.get('list'):
                v = det['list'][0]
                eps = [x for x in (v['vod_play_url'] or '').split('#') if x]
                print('详情     :', v['vod_name'], '/', len(eps), '章')
                if eps:
                    play = sp.playerContent(v['vod_play_from'], eps[0].split('$', 1)[1], None)
                    u = play.get('url') or ''
                    print('正文     :', u[:40], '... 长度', len(u))
                    if u.startswith('novel://'):
                        body = u[len('novel://'):]
                        print('  payload:', len(body.encode('utf-8')), 'B /',
                              '上限', sp._novel_hard, 'B')
                        print('  含裸 # :', '#' in body, ' 含裸 % :', '%' in body)
                        try:
                            obj = json.loads(body)
                            print('  JSON   : OK', sorted(obj),
                                  '正文', len(obj.get('content') or ''), '字')
                        except Exception as e:
                            print('  JSON   : FAIL', e, '← 壳会退回视频播放器')
                    else:
                        print('  走的是 webview/direct 通道（payload 过大或非 novel 模式）')
                        print('  提示: 若壳支持 novel://，把 novel_hard 调大或 novel_max 调小')
    sr = sp.searchContent('斗罗', False, '1')
    print('搜索     :', len(sr.get('list') or []), '条')
