# -*- coding: utf-8 -*-
# ONE一个 转 Python 源（纯 Python AES + md5 签名 + requests），兼容 FongMi/TVBox py 源
import sys, os, re, json, time, hashlib, base64, uuid as uuidlib, urllib.parse, requests, datetime

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    BaseSpider = object

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
APP_KEY = b"l*bv%Ziq000Biaog"
APP_IV = b"8597506002939249"
SIGN_SALT = "m4n2hjPeYWkD6tFpqKF^3HO^h24P@idT"
APP_VERSION = "1.6.0"
SEED_HOSTS = ["https://api.2b37894.com","https://api.35a46dd.com","https://api.43b8477.com",
              "https://api.5ce3771.com","https://api.61c76a0.com","https://api.632d809.com",
              "https://api.3459381.com","https://api.em1oifd0.com","https://api.j7y675.com"]
PLAIN_HOSTS = ["https://imgpw807.s7n7ue8.com","https://imgpw807.2u7qzt7.com",
               "https://img807.hkq57tt.com","https://imgsu807.hkq57tt.com"]
ENC_HOSTS = ["gdliren123.com","u3wwetf.com","m6qzbb4.com","bdsy56.com","gzjsqx.com","k8b3rsp.com"]
BAD_HOSTS = ["imgsu807.hkq57tt.com"]
IMG_PROXY = "https://wsrv.nl/?url="

# ---------- 纯 Python AES-128-CBC ----------
_SBOX = [
0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16]
def _xtime(a): return ((a<<1)^0x1b)&0xff if a&0x80 else (a<<1)&0xff
def _mul(a,b):
    r=0
    for _ in range(8):
        if b&1: r^=a
        a=_xtime(a); b>>=1
    return r&0xff
def _key_expand(key):
    w=[list(key[i:i+4]) for i in range(0,16,4)]
    rcon=[0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36]
    for i in range(4,44):
        t=list(w[i-1])
        if i%4==0:
            t=t[1:]+t[:1]; t=[_SBOX[x] for x in t]
            t[0]^=rcon[i//4-1]
        w.append([w[i-4][j]^t[j] for j in range(4)])
    return w
def _add_rk(s,rk):
    for c in range(4):
        for r in range(4): s[r][c]^=rk[c][r]
def _sub_bytes(s):
    for r in range(4):
        for c in range(4): s[r][c]=_SBOX[s[r][c]]
def _shift_rows(s):
    for r in range(1,4): s[r]=s[r][r:]+s[r][:r]
def _mix_cols(s):
    for c in range(4):
        a=[s[r][c] for r in range(4)]
        s[0][c]=_mul(a[0],2)^_mul(a[1],3)^a[2]^a[3]
        s[1][c]=a[0]^_mul(a[1],2)^_mul(a[2],3)^a[3]
        s[2][c]=a[0]^a[1]^_mul(a[2],2)^_mul(a[3],3)
        s[3][c]=_mul(a[0],3)^a[1]^a[2]^_mul(a[3],2)

_INV_SBOX = [0]*256
for _i,_v in enumerate(_SBOX):
    _INV_SBOX[_v]=_i
def _inv_sub_bytes(s):
    for r in range(4):
        for c in range(4): s[r][c]=_INV_SBOX[s[r][c]]
def _inv_shift_rows(s):
    for r in range(1,4): s[r]=s[r][-r:]+s[r][:-r]
def _inv_mix_cols(s):
    for c in range(4):
        a=[s[r][c] for r in range(4)]
        s[0][c]=_mul(a[0],14)^_mul(a[1],11)^_mul(a[2],13)^_mul(a[3],9)
        s[1][c]=_mul(a[0],9)^_mul(a[1],14)^_mul(a[2],11)^_mul(a[3],13)
        s[2][c]=_mul(a[0],13)^_mul(a[1],9)^_mul(a[2],14)^_mul(a[3],11)
        s[3][c]=_mul(a[0],11)^_mul(a[1],13)^_mul(a[2],9)^_mul(a[3],14)
def _enc_block(block,wk):
    s=[[block[c*4+r] for c in range(4)] for r in range(4)]
    _add_rk(s,wk[0:4])
    for rnd in range(1,10):
        _sub_bytes(s); _shift_rows(s); _mix_cols(s); _add_rk(s,wk[rnd*4:(rnd+1)*4])
    _sub_bytes(s); _shift_rows(s); _add_rk(s,wk[40:44])
    out=b''
    for c in range(4):
        for r in range(4): out+=bytes([s[r][c]])
    return out
def _pad(data,bs=16):
    p=bs-(len(data)%bs); return data+bytes([p]*p)
def aes_cbc_encrypt(key,iv,data):
    wk=_key_expand(key); data=_pad(data); prev=iv; out=b''
    for i in range(0,len(data),16):
        blk=bytes(a^b for a,b in zip(data[i:i+16],prev))
        enc=_enc_block(blk,wk); out+=enc; prev=enc
    return out

def _md5(s): return hashlib.md5(s.encode() if isinstance(s,str) else s).hexdigest()
def _month_start(off=0):
    d=datetime.date.today().replace(day=1); m=d.month-off; y=d.year
    while m<=0: m+=12; y-=1
    return "%d-%02d-01"%(y,m)

class Spider(BaseSpider):
    def __init__(self):
        self.session = requests.Session()
        self.session.verify = False
        try:
            requests.packages.urllib3.disable_warnings()
        except Exception:
            pass
        self.uuid = str(uuidlib.uuid4())
        self.host = SEED_HOSTS[0]
        self.token = ""
        self.S = {"video":[], "video_hls":[], "audio":[], "fimg":[], "resource":[], "image":[]}
        self._cache = {}
        self._booted = False

    def getName(self):
        return "ONE一个"

    def init(self, extend=""):
        self._booted = False
        self._cache = {}
        return True

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u or ".mkv" in u

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self._cache = {}
        return None

    def _headers(self):
        ts = int(time.time())
        sign = _md5(_md5("0.0.0.0.3.%d..%s"%(ts,self.uuid)) + SIGN_SALT)
        return {"platform":"3","uuid":self.uuid,"timestamp":str(ts),"token":self.token,
                "app-version":APP_VERSION,"sign":sign,"user-key":"","ip":"0.0.0.0",
                "User-Agent":UA,"Accept":"*/*","Content-Type":"application/x-www-form-urlencoded"}

    def _post(self, host, path, params=None):
        body = ""
        if params:
            qs = urllib.parse.urlencode({k:v for k,v in params.items() if v not in (None,"")})
            if qs:
                body = base64.b64encode(aes_cbc_encrypt(APP_KEY, APP_IV, qs.encode())).decode()
        url = host + "/v2.5/" + path
        try:
            r = self.session.post(url, data=body, headers=self._headers(), timeout=10)
            t = (r.text or "").strip()
            if not t:
                return {"code": -1, "msg": "empty"}
            if t.startswith("{"):
                try: return json.loads(t)
                except Exception: return {"code": -1, "msg": t[:100]}
            # AES 解密响应
            try:
                raw = base64.b64decode(t)
            except Exception:
                return {"code": -1, "msg": t[:100]}
            plain = ""
            try:
                from Crypto.Cipher import AES as _CAES
                from Crypto.Util.Padding import unpad as _unpad
                plain = _unpad(_CAES.new(APP_KEY,_CAES.MODE_CBC,APP_IV).decrypt(raw),16).decode("utf-8","ignore")
            except Exception:
                plain = self._aes_dec_pure(raw)
            try: return json.loads(plain) if plain else {"code": -1, "msg": t[:100]}
            except Exception: return {"code": -1, "msg": plain[:100]}
        except Exception as e:
            return {"code": -1, "msg": str(e)}

    def _aes_dec_pure(self, raw):
        try:
            wk = _key_expand(APP_KEY)
            prev = APP_IV; out = b''
            for i in range(0, len(raw), 16):
                blk = raw[i:i+16]
                s = [[blk[c*4+r] for c in range(4)] for r in range(4)]
                _add_rk(s, wk[40:44])
                for rnd in range(9,0,-1):
                    _inv_shift_rows(s); _inv_sub_bytes(s); _add_rk(s, wk[rnd*4:(rnd+1)*4]); _inv_mix_cols(s)
                _inv_shift_rows(s); _inv_sub_bytes(s); _add_rk(s, wk[0:4])
                dec = b''
                for c in range(4):
                    for r in range(4): dec += bytes([s[r][c]])
                out += bytes(a^b for a,b in zip(dec, prev))
                prev = blk
            if out and out[-1] <= 16:
                out = out[:-out[-1]]
            return out.decode("utf-8","ignore")
        except Exception:
            return ""

    def _call(self, path, params=None):
        last = None
        hosts = [self.host] + [h for h in SEED_HOSTS if h != self.host]
        for h in hosts:
            d = self._post(h, path, params)
            if d and d.get("code") == 200:
                self.host = h
                return d.get("data")
            last = d
        return last

    def _bootstrap(self):
        if self._booted and self.token:
            return True
        b = self._call("bootstrap")
        if isinstance(b, dict) and b.get("user"):
            self.token = b["user"].get("token", "")
            self._apply_domains(b.get("domain") or {})
            self._booted = True
            return True
        return False

    def _apply_domains(self, domain):
        if not domain: return
        for k in ["video","video_hls","audio","fimg","resource","image"]:
            if domain.get(k):
                self.S[k] = [str(x) for x in domain[k]]

    def _video_hosts(self):
        v = self.S.get("video") or []
        return v if v else ["https://46e9nz.mfpt8g.com"]

    def _img_hosts(self):
        lst = []
        for k in ["fimg","resource","image"]:
            for h in self.S.get(k) or []:
                h = str(h).rstrip("/")
                if h and h not in lst and not any(b in h for b in BAD_HOSTS):
                    lst.append(h)
        for h in PLAIN_HOSTS:
            if h not in lst: lst.append(h)
        return lst

    def _abs_image(self, path):
        if not path: return ""
        p = str(path)
        if p.startswith("http"):
            for enc in ENC_HOSTS:
                if enc in p:
                    hosts = self._img_hosts()
                    host = hosts[0] if hosts else "https://img807.hkq57tt.com"
                    m = re.match(r"^https?://[^/]+(/.*)$", p)
                    return host + (m.group(1) if m else p)
            return p
        hosts = self._img_hosts()
        host = hosts[0] if hosts else "https://img807.hkq57tt.com"
        return host + (p if p.startswith("/") else "/" + p)

    def _best_image(self, a):
        if not a: return ""
        cands = []
        for k in ["thumbnail","thumb","video_cover","cover","thumb_tiny"]:
            if a.get(k): cands.append(a[k])
        if a.get("multi_pic_thumbnail"): cands += a["multi_pic_thumbnail"]
        if a.get("thumbnail_list"): cands += a["thumbnail_list"]
        gif = ""
        for u in cands:
            u2 = self._abs_image(u)
            if not u2: continue
            if re.search(r"\.gif(\?|$)", u2, re.I):
                if not gif: gif = u2
                continue
            return u2
        if gif:
            return IMG_PROXY + urllib.parse.quote(gif) + "&output=jpg&w=520"
        return ""

    def _abs_video(self, path, kind="video"):
        if not path: return ""
        p = str(path)
        if p.startswith("http"): return p
        hosts = self._video_hosts()
        return hosts[0] + (p if p.startswith("/") else "/" + p)

    def _model_name(self, mid):
        m = str(mid)
        return {"1":"图集","2":"视频","3":"视频","4":"图文","5":"音频","6":"长视频"}.get(m,"内容")

    def _card(self, a):
        vid = str(a.get("id",""))
        title = a.get("title") or a.get("video_name") or ("ONE #"+vid)
        title = re.sub(r"<[^>]+>","",str(title)).strip()
        bits = []
        bits.append(self._model_name(a.get("model_id")))
        if a.get("author"): bits.append(str(a["author"]))
        if a.get("published_at"): bits.append(str(a["published_at"])[:10])
        if a.get("views"): bits.append("观看 "+str(a["views"]))
        return {"vod_id": vid, "vod_name": title,
                "vod_pic": self._best_image(a),
                "vod_remarks": " · ".join(bits),
                "vod_year": "", "vod_actor": str(a.get("author") or ""),
                "vod_director": "", "vod_content": str(a.get("description") or a.get("subtitle") or ""),
                "type_name": ""}

    def _play_lines(self, a):
        lines = []
        hosts = self._video_hosts()
        def push(path, label):
            if not path: return
            p = str(path)
            if p.startswith("http"): url = p
            else: url = hosts[0] + (p if p.startswith("/") else "/" + p)
            lines.append({"name": label, "url": url})
        push(a.get("video_download"), "MP4直连")
        if a.get("video_file") and str(a.get("video_file")) != str(a.get("video_download") or ""):
            push(a.get("video_file"), "MP4")
        if a.get("video_hls"): push(a.get("video_hls"), "HLS备用")
        if a.get("video_hls_h265"): push(a.get("video_hls_h265"), "HLS.H265备用")
        if a.get("audio_file"): push(a.get("audio_file"), "音频")
        if a.get("preview_video") and not lines: push(a.get("preview_video"), "预览")
        return lines

    def homeContent(self, filter=False):
        classes = [{"type_name":"最新视频","type_id":"newest"},
                   {"type_name":"热门视频","type_id":"hot"},
                   {"type_name":"日本","type_id":"jp"},
                   {"type_name":"国产","type_id":"cn"},
                   {"type_name":"欧美","type_id":"us"},
                   {"type_name":"ONE 直播","type_id":"live"}]
        result = {"class": classes}
        if filter: result["filters"] = {}
        return result

    def homeVideoContent(self):
        self._bootstrap()
        try:
            rows = self._discover(6, 1, 12, "published_at")
        except Exception:
            rows = []
        if not isinstance(rows, list): rows = []
        return {"list": [self._card(a) for a in rows if a]}

    def _discover(self, model, page, size, sort):
        pm = _month_start(0)
        d = self._call("article/discovery", {"model_id":model,"published_at":pm,
                                             "page":page,"size":size,"sort":sort})
        return d if isinstance(d, list) else []

    def _is_jp(self, t):
        return bool(re.search(r"[\u3040-\u30ff]", t)) or bool(re.search(r"\[(LTX|ABF|IENF|MIGD|JUL|WAAA|SSIS|STARS|SSNI|MIAA|IPX|CAWD|SONE|FSDSS|JUQ|MIAD|PRED|HMN|EBWH|MEYD|DASS|IPZZ|MIDV|OFJE|ACHJ|CHCH|SAME|HODV)", t, re.I))

    def _is_us(self, t):
        return bool(re.search(r"(欧美|US|USA|欧美风|外网|洋妞|欧美高清|欧美性爱|欧美极品|欧美合集)", t, re.I))

    def _is_cn(self, t):
        return bool(re.search(r"[\u4e00-\u9fff]", t)) and not self._is_jp(t) and not self._is_us(t)

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try: page = int(pg or 1)
        except Exception: page = 1
        self._bootstrap()
        tid = str(tid or "newest")
        size = 24
        rows = []
        if tid == "live":
            rows = self._call("article/search", {"keyword":"ONE直播","model_id":0,"series_category":0,"page":page,"size":size})
            if not isinstance(rows, list): rows = []
        else:
            if tid == "hot":
                rows = self._discover(6, page, size, "like_number")
            else:
                rows = self._discover(6, page, size, "published_at")
            if tid in ("jp","cn","us"):
                pool = list(rows)
                if len(pool) < size:
                    pool += self._discover(6, page+1, size, "published_at")
                filt = []
                for a in pool:
                    t = str(a.get("title") or a.get("video_name") or "")
                    ok = (tid=="jp" and self._is_jp(t)) or (tid=="cn" and self._is_cn(t)) or (tid=="us" and self._is_us(t))
                    if ok: filt.append(a)
                if len(filt) >= 4:
                    rows = filt[:size]
                else:
                    rows = pool[:size]
        lst = [self._card(a) for a in rows if a]
        return {"page": page, "pagecount": page+1, "limit": len(lst),
                "total": len(lst), "list": lst}

    def detailContent(self, ids):
        self._bootstrap()
        raw = ""
        if isinstance(ids,(list,tuple)) and ids: raw = str(ids[0])
        elif ids: raw = str(ids)
        raw = raw.strip().split("?")[0]
        a = self._call("article/detail", {"id": raw})
        if not isinstance(a, dict):
            return {"list": [{"vod_id":raw,"vod_name":"[加载失败]","vod_play_from":"","vod_play_url":"","vod_content":"ONE 详情无返回"}]}
        lines = self._play_lines(a)
        vod_play_from = "$$$".join(l["name"] for l in lines) or "ONE直连"
        vod_play_url = "$$$".join("正片$"+l["url"] for l in lines) or "正片$"
        card = self._card(a)
        card.update({"vod_play_from": vod_play_from, "vod_play_url": vod_play_url,
                     "vod_content": str(a.get("description") or a.get("video_name") or "")})
        return {"list": [card]}

    def _pick_url(self, play_url, flag):
        if not play_url: return ""
        lines = str(play_url).split("$$$")
        if not flag:
            return lines[0].split("$",1)[1] if "$" in lines[0] else lines[0]
        for ln in lines:
            if "$" in ln:
                name, url = ln.split("$",1)
                if flag and (flag in name or name in flag):
                    return url
        return lines[0].split("$",1)[1] if "$" in lines[0] else lines[0]

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "").strip()
        if not url:
            return {"parse":0,"playUrl":"","url":"","header":{"User-Agent":UA}}
        if url.startswith("http"):
            return {"parse":0,"playUrl":"","url":url,"header":{"User-Agent":UA}}
        d = self.detailContent([url])
        if d.get("list"):
            pu = d["list"][0].get("vod_play_url","")
            return {"parse":0,"playUrl":"","url":self._pick_url(pu, flag),"header":{"User-Agent":UA}}
        return {"parse":0,"playUrl":"","url":"","header":{"User-Agent":UA}}

    def searchContent(self, key, quick, pg="1"):
        self._bootstrap()
        p = pg or "1"
        q = str(key or "").strip()
        if not q: return {"list": []}
        rows = self._call("article/search", {"keyword":q,"model_id":0,"series_category":0,"page":p,"size":24})
        if not isinstance(rows, list): rows = []
        return {"list":[self._card(a) for a in rows if a]}

    def localProxy(self, params):
        return None
