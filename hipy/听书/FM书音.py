#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '书音FM',
  lang: 'hipy'
})
"""
import sys
import re
import ast
import json
import time
import hashlib
from concurrent.futures import ThreadPoolExecutor, wait

import requests
from base.spider import Spider

sys.path.append('..')

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass

SALT = '056a308c515e16b2fe5a5c631319339cbc60a8ee0e03d016'
ECMS_PATH = '/ecmsapi/index.php'
API_HOSTS = ['https://api.mekui.com', 'https://api.chuaxu.com']

GATE = 'https://api.aikeu.com/api.php'

KW_SEARCH = 'http://search.kuwo.cn/r.s'
KW_INFO = 'https://appi.kuwo.cn/api/wechat/v2/music/info/'
KW_LYRIC = 'https://www.kuwo.cn/openapi/v1/www/lyric/getlyric'
KW_TAGLIST = 'https://wapi.kuwo.cn/api/pc/classify/playlist/getTagPlayList'
KW_PLINFO = 'https://wapi.kuwo.cn/api/www/playlist/playListInfo'
KW_BANG = 'https://kbangserver.kuwo.cn/ksong.s'
KW_ARTIST_LIST = 'https://wapi.kuwo.cn/api/www/artist/artistInfo'
KW_ARTIST = 'https://wapi.kuwo.cn/api/www/artist/artist'
KW_ARTIST_MUSIC = 'https://wapi.kuwo.cn/api/www/artist/artistMusic'

LYRIC_MAX_LINES = 400          # 播放页歌词最大行数（防超长撑爆）
LYRIC_HEAD_BUDGET = 1.2        # 封面兜底 / 歌词抓取的网络预算（秒）

TREE = [
    ('28', '有声小说', [('1', '言情'), ('2', '玄幻'), ('5', '恐怖'), ('7', '穿越'), ('8', '都市'),
                        ('16', '历史'), ('33', '悬疑'), ('36', '穿越'), ('38', '文学'), ('39', '推理'),
                        ('40', '军事'), ('41', '职场'), ('56', '反腐'), ('58', '人物'), ('60', '修真'),
                        ('63', '网游'), ('92', '武侠')]),
    ('29', '广播剧', [('10', '耽美剧'), ('12', '爱情剧'), ('51', '古风剧'), ('54', '现代剧')]),
    ('30', '评书', [('42', '单田芳'), ('43', '刘兰芳'), ('44', '田连元'), ('45', '袁阔成'), ('46', '连丽如'),
                    ('47', '张少佐'), ('48', '田战义'), ('49', '孙一'), ('50', '其他'), ('53', '袁田'),
                    ('55', '王玥波'), ('57', '郭德纲'), ('62', '关勇超'), ('65', '王传林'), ('105', '石连君')]),
    ('31', '百家讲坛', []),
    ('34', '养生', []),
    ('35', '娱乐', []),
    ('59', '粤语', []),
    ('66', '车载专区', [('67', '资讯'), ('68', '短剧'), ('69', '娱乐'), ('70', '音乐'), ('71', '情感'),
                        ('72', '搞笑'), ('73', '相声小品'), ('74', '汽车'), ('75', '公开课'), ('76', '生活'),
                        ('77', '旅游')]),
    ('81', '戏曲', [('82', '越剧'), ('83', '京剧'), ('84', '黄梅戏'), ('85', '昆曲'), ('86', '秦腔'),
                    ('87', '越剧'), ('88', '蒲剧'), ('89', '评弹'), ('90', '晋剧'), ('97', '大鼓')]),
    ('91', '相声小品', []),
    ('98', '音乐', [('99', '古风')]),
    ('100', '儿童', [('101', '知识'), ('102', '故事'), ('103', '儿歌'), ('104', '家长课堂')]),
]

TAG_GROUPS = [
    ('专区', [('13', '轻音乐专区'), ('12', '国风专区'), ('143', '铃声专区'),
              ('147', 'K歌专区'), ('9', '佛乐专区')]),
    ('主题', [('2189', '短视频'), ('1265', '经典'), ('2200', '情歌'), ('2199', 'BGM'), ('2212', '演唱会'),
              ('1877', '游戏'), ('155', '怀旧'), ('2201', '合唱'), ('621', '网络'), ('171', '儿童'),
              ('181', 'ACG'), ('180', '影视'), ('1879', '网红'), ('2190', '春节'), ('1848', '翻唱')]),
    ('心情', [('146', '伤感'), ('62', '解压'), ('58', '励志'), ('143', '开心'), ('137', '甜蜜'),
              ('139', '兴奋'), ('67', '安静'), ('160', '思念')]),
    ('场景', [('376', '开车'), ('366', '运动'), ('354', '睡眠'), ('378', '跳舞'), ('1876', '学习'),
              ('353', '清晨'), ('361', 'KTV'), ('263', '店铺专用'), ('382', '校园'), ('375', '旅行'),
              ('386', '工作'), ('334', '广场舞'), ('2202', '通勤'), ('2203', '宅家'),
              ('2214', 'Citywalk'), ('2213', '露营')]),
    ('年代', [('637', '70后'), ('638', '80后'), ('639', '90后'), ('640', '00后')]),
    ('曲风流派', [('393', '流行'), ('168', 'DJ'), ('127', '古风'), ('220', '佛乐'), ('173', '轻音乐'),
                  ('577', '纯音乐'), ('391', '电子'), ('216', '喊麦'), ('1366', '3D'), ('578', '器乐'),
                  ('389', '摇滚'), ('1921', '民歌'), ('392', '民谣'), ('390', '古典'), ('387', '嘻哈'),
                  ('399', '乡村'), ('397', '爵士'), ('394', 'R&B')]),
    ('语言', [('37', '华语'), ('35', '欧美'), ('1093', '韩语'), ('13', '粤语'), ('1091', '日语'),
              ('12', '小语种')]),
]

BANGS = [
    ('16', '酷我热歌榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_16_30.jpg'),
    ('93', '酷我飙升榜', 'http://img4.kuwo.cn/star/albumcover/120/s4s6/89/4105923142.jpg'),
    ('17', '酷我新歌榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_17_30.jpg'),
    ('158', '短视频热歌榜', 'http://img4.kuwo.cn/star/albumcover/120/s4s49/75/563787325.jpg'),
    ('153', '网红新歌榜', 'http://img4.kuwo.cn/star/albumcover/120/s4s98/10/3526377228.jpg'),
    ('64', '酷我影视榜', 'http://img4.kuwo.cn/star/albumcover/120/15/57/2715116001.jpg'),
    ('154', '酷我综艺榜', 'http://img4.kuwo.cn/star/albumcover/120/s4s41/27/2144450555.jpg'),
    ('26', '酷我经典榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_26_30.jpg'),
    ('62', '酷我华语榜', 'http://img4.kuwo.cn/star/albumcover/120/s4s23/4/3151851085.jpg'),
    ('22', '酷我欧美榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_22_30.jpg'),
    ('23', '酷我日韩榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_23_30.jpg'),
    ('12', '美国Billboard Hot 100', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_12_30.jpg'),
    ('13', '英国UK Official', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_13_30.jpg'),
    ('15', '日本ORICON', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_15_30.jpg'),
    ('18', '酷我MV榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_18_30.jpg'),
    ('96', '酷我飙升MV榜', ''),
    ('157', '快手热歌榜', 'http://img3.kwcdn.kuwo.cn/star/upload/13/13/1528797561533_.png'),
    ('159', 'B站热歌榜', 'http://img1.kwcdn.kuwo.cn/star/upload/13/13/1522315554621_.png'),
    ('65', '我是歌手榜', 'http://img2.kwcdn.kuwo.cn/star/upload/9/9/1481781518569_.png'),
    ('152', '中国网络歌曲榜', 'http://img4.kwcdn.kuwo.cn/star/upload/8/8/1509351067224_.jpg'),
    ('1', '中国歌曲排行榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_1_30.jpg'),
    ('4', '台湾Hito排行榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_4_30.jpg'),
    ('8', '香港中文龙虎榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_8_30.jpg'),
    ('21', '百度热歌榜', 'http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_21_30.jpg'),
    ('72', '中国好声音榜', 'http://img2.kwcdn.kuwo.cn/star/upload/9/9/1416458115625_.jpg'),
    ('76', '夜店舞曲榜', 'http://img4.kuwo.cn/star/albumcover/120/26/14/650272016.jpg'),
]

ARTIST_CATS = [
    ('', '全部'), ('1', '华语男歌手'), ('2', '华语女歌手'), ('3', '华语组合'),
    ('4', '日韩男歌手'), ('5', '日韩女歌手'), ('6', '日韩组合'),
    ('7', '欧美男歌手'), ('8', '欧美女歌手'), ('9', '欧美组合'),
]

ARTIST_PREFIX = ([('', '全部'), ('hot', '热门')] +
                 [(chr(65 + i), chr(65 + i)) for i in range(26)])

ARTIST_PAGE = 100
ARTIST_MAX_PAGES = 8
ARTIST_WORKERS = 6
DETAIL_BUDGET = 6.0

TRACKS_PER_LINE = 500
MAX_CHAPTER_FETCH = 6
COVER_CACHE_MAX = 1200
ARTIST_COVER_LIMIT = 50

DART_UA = 'Dart/3.12 (dart:io)'
WEB_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')


class Spider(Spider):

    def getName(self):
        return '书音FM'

    def init(self, extend=''):
        cfg = {}
        if isinstance(extend, dict):
            cfg = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                d = json.loads(extend)
                if isinstance(d, dict):
                    cfg = d
            except Exception:
                cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}

        base = cfg.get('base') or cfg.get('host') or ''
        if isinstance(base, str) and base.startswith('http'):
            self.hosts = [base.rstrip('/')] + [h for h in API_HOSTS if h != base.rstrip('/')]
        else:
            self.hosts = list(API_HOSTS)

        gate = cfg.get('gate') or ''
        self.gate = gate.rstrip('/') if isinstance(gate, str) and gate.startswith('http') else GATE
        self.device_id = str(cfg.get('device_id') or 'd_mv8x74xo_ldg6ln9o')
        self.music_on = str(cfg.get('music', '1')).lower() not in ('0', 'false', 'no', 'off')

        self.timeout = (3.05, 6.05)
        self.sess = requests.Session()
        self.api_headers = {
            'User-Agent': DART_UA,
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'https://api.mekui.com/',
        }
        self.web_headers = {
            'User-Agent': WEB_UA,
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'https://www.kuwo.cn/',
        }
        self.media_headers = {'User-Agent': WEB_UA}

        self._tree = {}
        for cid, name, sons in TREE:
            self._tree[str(cid)] = (name, list(sons))
        self._nav_cache = None
        self._cover_cache = {}

    def _sign(self, params):
        p = {}
        for k, v in (params or {}).items():
            p[str(k)] = '' if v is None else str(v)
        if self.device_id:
            p['device_id'] = self.device_id
        p['t'] = str(int(time.time()))
        msg = '&'.join('%s=%s' % (k, p[k]) for k in sorted(p.keys())) + '&token=' + SALT
        p['token'] = hashlib.md5(msg.encode('utf-8')).hexdigest()
        return p

    def _api(self, **params):
        q = self._sign(params)
        for base in self.hosts:
            try:
                r = self.sess.get(base + ECMS_PATH, params=q, headers=self.api_headers,
                                  timeout=self.timeout, verify=False)
                if r.status_code != 200:
                    continue
                j = r.json()
                if isinstance(j, dict):
                    return j
            except Exception:
                continue
        return {}

    @staticmethod
    def _data(res):
        if isinstance(res, dict):
            d = res.get('data')
            if isinstance(d, dict):
                return d
        return {}

    def _kw_json(self, url, params=None):
        try:
            r = self.sess.get(url, params=params or {}, headers=self.web_headers,
                              timeout=self.timeout, verify=False)
            j = r.json()
            return j if isinstance(j, dict) else {}
        except Exception:
            return {}

    def _final_url(self, url):
        if not url:
            return url
        for m in ('head', 'get'):
            try:
                fn = getattr(self.sess, m)
                r = fn(url, headers=self.media_headers, timeout=self.timeout,
                       verify=False, allow_redirects=True, stream=(m == 'get'))
                code = r.status_code
                u = r.url or url
                try:
                    r.close()
                except Exception:
                    pass
                if code < 400 and u:
                    return u
            except Exception:
                continue
        return url

    @staticmethod
    def _clean(s):
        if s is None:
            return ''
        s = re.sub(r'<[^>]+>', '', str(s))
        s = s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
        return s.strip()

    @staticmethod
    def _kwfix(s):
        if s is None:
            return ''
        s = str(s)
        s = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), s)
        s = s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
        s = re.sub(r'<[^>]+>', '', s)
        return s.strip()

    def _safe(self, s):
        return self._clean(s).replace('$', '＄').replace('#', '＃')

    @staticmethod
    def _lines(eps, name):
        total = len(eps)
        if total <= TRACKS_PER_LINE:
            return name, '#'.join(eps)
        pf, pu = [], []
        for li in range(0, (total + TRACKS_PER_LINE - 1) // TRACKS_PER_LINE):
            seg = eps[li * TRACKS_PER_LINE:(li + 1) * TRACKS_PER_LINE]
            s0 = li * TRACKS_PER_LINE + 1
            pf.append('%s%d(%d-%d)' % (name, li + 1, s0, s0 + len(seg) - 1))
            pu.append('#'.join(seg))
        return '$$$'.join(pf), '$$$'.join(pu)

    def _cover(self, vid, pic):
        if pic:
            self._cover_cache[str(vid)] = pic
            if len(self._cover_cache) > COVER_CACHE_MAX:
                for k in list(self._cover_cache.keys())[:COVER_CACHE_MAX // 4]:
                    self._cover_cache.pop(k, None)
        return pic

    def _cover_rid(self, rid):
        """播放时封面兜底：缓存未命中则用酷我单曲接口实时取封面并缓存。"""
        rid = str(rid or '')
        vid = 'kw_' + rid
        if self._cover_cache.get(vid):
            return self._cover_cache.get(vid)
        if not rid:
            return ''
        try:
            j = self._kw_json(KW_INFO + rid)
            mi = (j.get('data') or {}).get('musicInfo') or {}
            pic = mi.get('pic') or mi.get('albumpic') or ''
            if pic:
                return self._cover(vid, pic)
        except Exception:
            pass
        return ''

    def _lyric_rid(self, rid):
        """酷我歌词接口（www 域名，lrclist 稳定带时间轴）→ 标准 LRC 文本。"""
        rid = str(rid or '')
        if not rid:
            return ''
        try:
            j = self._kw_json(KW_LYRIC, {'musicId': rid, 'httpsStatus': '1', 'reqId': '1'})
            lrc = (j.get('data') or {}).get('lrclist') or []
        except Exception:
            lrc = []
        if not isinstance(lrc, list) or not lrc:
            return ''
        out = []
        for it in lrc[:LYRIC_MAX_LINES]:
            t = it.get('time')
            line = self._clean(it.get('lineLyric') or '')
            if not line:
                continue
            try:
                sec = float(t)
                mm = int(sec) // 60
                ss = int(sec) % 60
                cs = int(round((sec - int(sec)) * 100))
                if cs >= 100:
                    cs = 99
                out.append('[%02d:%02d.%02d]%s' % (mm, ss, cs, line))
            except Exception:
                out.append(line)
        return '\n'.join(out)

    def _nav(self):
        if self._nav_cache:
            return self._nav_cache
        res = self._api(mod='column', act='navigation')
        lst = res.get('list') if isinstance(res, dict) else None
        if isinstance(lst, list) and lst:
            out = []
            for it in lst:
                cid = str(it.get('classid') or '')
                name = it.get('classname') or ''
                if cid and name:
                    out.append((cid, name))
            if out:
                self._nav_cache = out
                return out
        return [(cid, v[0]) for cid, v in self._tree.items()]

    def _sons(self, cid):
        v = self._tree.get(str(cid))
        return v[1] if v else []

    def homeContent(self, filter):
        classes = []
        filters = {}
        try:
            for cid, name in self._nav():
                classes.append({'type_id': 'sy_' + cid, 'type_name': name})
                filters['sy_' + cid] = self._filters_sy(cid)
        except Exception:
            pass
        if not classes:
            for cid, name, _s in TREE:
                classes.append({'type_id': 'sy_' + cid, 'type_name': name})
                filters['sy_' + cid] = self._filters_sy(cid)

        if self.music_on:
            classes.append({'type_id': 'kw_bang', 'type_name': '排行榜'})
            classes.append({'type_id': 'kw_tag', 'type_name': '歌单'})
            classes.append({'type_id': 'kw_singer', 'type_name': '歌手'})
            filters['kw_tag'] = self._filters_kw()
            filters['kw_singer'] = self._filters_singer()

        return {'class': classes, 'list': [], 'filters': filters}

    def _filters_sy(self, cid):
        sons = self._sons(cid)
        cat = [{'n': '全部', 'v': ''}]
        for i, n in sons:
            cat.append({'n': n, 'v': str(i)})
        return [
            {'key': 'classid', 'name': '分类', 'value': cat},
            {'key': 'filetype', 'name': '状态', 'value': [
                {'n': '全部', 'v': ''}, {'n': '连载中', 'v': '连载中'}, {'n': '完结', 'v': '完结'}]},
            {'key': 'sort', 'name': '排序', 'value': [
                {'n': '最热', 'v': 'onclick desc'}, {'n': '最新', 'v': 'newstime desc'},
                {'n': '最早', 'v': 'newstime asc'}]},
        ]

    def _filters_kw(self):
        vals = [{'n': '经典', 'v': '1265'}, {'n': '影视', 'v': '180'}, {'n': '网络', 'v': '621'},
                {'n': '伤感', 'v': '146'}, {'n': '安静', 'v': '67'}, {'n': '国风', 'v': '12'}]
        seen = set(x['v'] for x in vals)
        for gname, items in TAG_GROUPS:
            for tid, tname in items:
                if str(tid) in seen:
                    continue
                seen.add(str(tid))
                vals.append({'n': '%s·%s' % (gname, tname), 'v': str(tid)})
        return [{'key': 'tagid', 'name': '歌单标签', 'value': vals}]

    def _filters_singer(self):
        return [
            {'key': 'category', 'name': '分类',
             'value': [{'n': n, 'v': v} for v, n in ARTIST_CATS]},
            {'key': 'prefix', 'name': '首字母',
             'value': [{'n': n, 'v': v} for v, n in ARTIST_PREFIX]},
        ]

    def homeVideoContent(self):
        try:
            d = self._data(self._api(mod='movie', act='list', classid='0', page='1',
                                     pagesize='20', sort='onclick desc'))
            return {'list': [self._item_sy(x) for x in (d.get('list') or [])]}
        except Exception:
            return {'list': []}

    @staticmethod
    def _pick(ext, key, default=''):
        v = (ext or {}).get(key, default)
        if isinstance(v, dict):
            v = v.get('v', default)
        return '' if v is None else str(v)

    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid or '')
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        ext = extend if isinstance(extend, dict) else {}
        if isinstance(extend, str) and extend.strip():
            try:
                d = json.loads(extend)
                if isinstance(d, dict):
                    ext = d
            except Exception:
                pass

        if tid.startswith('sy_'):
            return self._cat_sy(tid[3:], pg, ext)
        if tid == 'kw_bang':
            return self._cat_kw_bang(pg)
        if tid == 'kw_tag':
            return self._cat_kw_tag(pg, ext)
        if tid == 'kw_singer':
            return self._cat_kw_singer(pg, ext)
        return {'page': pg, 'pagecount': 1, 'limit': 20, 'total': 0, 'list': []}

    def _cat_sy(self, cid, pg, ext):
        classid = self._pick(ext, 'classid') or str(cid)
        params = {'mod': 'movie', 'act': 'list', 'classid': classid, 'page': str(pg), 'pagesize': '20'}
        ft = self._pick(ext, 'filetype')
        if ft:
            params['filetype'] = ft
        st = self._pick(ext, 'sort')
        if st:
            params['sort'] = st
        d = self._data(self._api(**params))
        items = [self._item_sy(x) for x in (d.get('list') or [])]
        total = int(d.get('total') or 0)
        tp = int(d.get('totalpage') or 0) or (int((total + 19) / 20) if total else 1)
        return {'page': pg, 'pagecount': max(tp, 1), 'limit': 20, 'total': total, 'list': items}

    def _cat_kw_bang(self, pg):
        per = 20
        total = len(BANGS)
        seg = BANGS[(pg - 1) * per: pg * per]
        items = []
        for bid, name, pic in seg:
            items.append({
                'vod_id': 'kwb_' + bid,
                'vod_name': name,
                'vod_pic': pic or ('http://img1.kuwo.cn/star/mboxAlbum/BangPic/small/au_%s_30.jpg' % bid),
                'vod_remarks': '榜单',
                'vod_tag': 'file',
                'vod_blurb': name,
                'vod_play_from': '酷我音乐',
            })
        tp = max(int((total + per - 1) / per), 1)
        return {'page': pg, 'pagecount': tp, 'limit': per, 'total': total, 'list': items}

    def _cat_kw_singer(self, pg, ext):
        p = {'pn': str(pg), 'rn': '20', 'httpsStatus': '1'}
        cat = self._pick(ext, 'category')
        prefix = self._pick(ext, 'prefix')
        if cat:
            p['category'] = cat
        if prefix:
            p['prefix'] = prefix
        dd = self._kw_json(KW_ARTIST_LIST, p).get('data') or {}
        items = []
        for a in (dd.get('artistList') or []):
            aid = a.get('id')
            if aid in (None, ''):
                continue
            items.append({
                'vod_id': 'kwa_' + str(aid),
                'vod_name': self._clean(a.get('name') or ''),
                'vod_pic': a.get('pic') or a.get('pic300') or a.get('pic120') or '',
                'vod_remarks': '%s首' % (a.get('musicNum') or ''),
                'vod_tag': 'file',
                'vod_blurb': self._clean(a.get('aartist') or '') or '歌手',
                'vod_play_from': '酷我音乐',
            })
        try:
            total = int(dd.get('total') or 0)
        except Exception:
            total = 0
        tp = max(int((total + 19) / 20), 1) if total else 1
        return {'page': pg, 'pagecount': tp, 'limit': 20, 'total': total, 'list': items}

    def _cat_kw_tag(self, pg, ext):
        tagid = self._pick(ext, 'tagid') or '1265'
        res = self._kw_json(KW_TAGLIST, {'id': tagid, 'pn': str(pg), 'rn': '20', 'httpsStatus': '1'})
        dd = res.get('data') or {}
        if not (dd.get('data') or []) and str(tagid) != '1265' and pg == 1:
            res = self._kw_json(KW_TAGLIST, {'id': '1265', 'pn': '1', 'rn': '20', 'httpsStatus': '1'})
            dd = res.get('data') or {}
        pls = dd.get('data') or []
        items = []
        for p in pls:
            if not p.get('id'):
                continue
            items.append({
                'vod_id': 'kwp_' + str(p.get('id')),
                'vod_name': self._clean(p.get('name') or ''),
                'vod_pic': p.get('img') or '',
                'vod_remarks': '%s首' % (p.get('total') or ''),
                'vod_tag': 'file',
                'vod_blurb': self._clean(p.get('uname') or ''),
                'vod_play_from': '酷我音乐',
            })
        total = int(dd.get('total') or 0)
        tp = int((total + 19) / 20) if total else 1
        return {'page': pg, 'pagecount': max(tp, 1), 'limit': 20, 'total': total, 'list': items}

    def _item_sy(self, it):
        return {
            'vod_id': 'sy_' + str(it.get('id') or ''),
            'vod_name': self._clean(it.get('title') or ''),
            'vod_pic': it.get('titlepic') or '',
            'vod_remarks': self._clean(it.get('filetype') or ''),
            'vod_year': self._clean(it.get('newstime') or '')[:4],
            'vod_tag': 'file',
            'vod_blurb': self._clean(it.get('moviesay') or '')[:60],
            'vod_play_from': '书音FM',
        }

    def _item_kw(self, s):
        rid = str(s.get('DC_TARGETID') or s.get('MUSICRID') or s.get('rid') or '').replace('MUSIC_', '')
        name = self._kwfix(s.get('SONGNAME') or s.get('NAME') or s.get('name') or '')
        artist = self._kwfix(s.get('ARTIST') or s.get('artist') or '')
        pic = s.get('web_albumpic_short') or s.get('ALBUMPIC') or s.get('web_artistpic_short') or ''
        if pic and str(pic).startswith('/'):
            pic = 'https://img1.kuwo.cn' + str(pic)
        dur = s.get('DURATION') or s.get('duration') or ''
        remark = artist
        if dur:
            try:
                sec = int(dur)
                remark = '%s  %d:%02d' % (artist, sec // 60, sec % 60)
            except Exception:
                pass
        return {
            'vod_id': 'kw_' + rid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': remark,
            'vod_tag': 'file',
            'vod_blurb': artist,
            'vod_play_from': '酷我音乐',
        }

    def detailContent(self, ids):
        if isinstance(ids, str):
            ids = [ids]
        out = []
        for vid in (ids or []):
            vid = str(vid)
            try:
                if vid.startswith('sy_'):
                    v = self._detail_sy(vid[3:])
                elif vid.startswith('kwp_'):
                    v = self._detail_kwp(vid[4:])
                elif vid.startswith('kwb_'):
                    v = self._detail_kwb(vid[4:])
                elif vid.startswith('kwa_'):
                    v = self._detail_kwa(vid[4:])
                elif vid.startswith('kw_'):
                    v = self._detail_kw(vid[3:])
                else:
                    v = None
                if v:
                    out.append(v)
            except Exception:
                continue
        return {'list': out}

    def _detail_sy(self, mid):
        det = self._data(self._api(mod='movie', act='detail', id=str(mid))).get('detail') or {}
        ml = self._data(self._api(mod='movie', act='movielist', id=str(mid), page='1', pagesize='9999'))
        chaps = ml.get('moielist') or []
        want = int(ml.get('count') or 0)
        page = 2
        while chaps and want and len(chaps) < want and page <= MAX_CHAPTER_FETCH:
            d2 = self._data(self._api(mod='movie', act='movielist', id=str(mid),
                                      page=str(page), pagesize='1000'))
            more = d2.get('moielist') or []
            if not more:
                break
            chaps += more
            page += 1
        if not chaps:
            return None
        eps = []
        for c in chaps:
            cid = c.get('id')
            if cid in (None, ''):
                continue
            eps.append('%s$sy_%s_%s' % (self._safe(c.get('title') or ('第%s集' % cid)), mid, cid))
        if not eps:
            return None
        pic = det.get('titlepic') or ''
        pf, pu = self._lines(eps, '书音FM')
        return {
            'vod_id': 'sy_' + str(mid),
            'vod_name': self._clean(det.get('title') or ''),
            'vod_pic': self._cover('sy_' + str(mid), pic),
            'vod_remarks': self._clean(det.get('filetype') or ''),
            'vod_actor': self._clean(det.get('player') or ''),
            'vod_director': self._clean(det.get('username') or ''),
            'vod_content': self._clean(det.get('moviesay') or ''),
            'vod_play_from': pf,
            'vod_play_url': pu,
        }

    def _detail_kw(self, rid):
        res = self._kw_json(KW_INFO + str(rid))
        dd = res.get('data') or {}
        mi = dd.get('musicInfo') or {}
        lrc = self._lyric_rid(rid)
        if not lrc:
            lrc = '\n'.join([self._clean(x.get('lineLyric') or '') for x in
                             ((dd.get('lrc') or [])[:120]) if self._clean(x.get('lineLyric') or '')])
        pic = mi.get('pic') or mi.get('albumpic') or ''
        return {
            'vod_id': 'kw_' + str(rid),
            'vod_name': self._clean(mi.get('name') or '') or ('酷我音乐 ' + str(rid)),
            'vod_pic': self._cover('kw_' + str(rid), pic),
            'vod_actor': self._clean(mi.get('artist') or ''),
            'vod_content': lrc,
            'vod_play_from': '酷我音乐',
            'vod_play_url': '播放$kw_' + str(rid),
        }

    def _detail_kwp(self, pid):
        first = self._kw_json(KW_PLINFO, {'pid': str(pid), 'pn': '1', 'rn': '1000', 'httpsStatus': '1'})
        dd = first.get('data') or {}
        ms = list(dd.get('musicList') or [])
        try:
            total = int(dd.get('total') or len(ms))
        except Exception:
            total = len(ms)
        pn = 2
        while len(ms) < total and pn <= 20:
            more = self._kw_json(KW_PLINFO, {'pid': str(pid), 'pn': str(pn), 'rn': '1000',
                                             'httpsStatus': '1'})
            mm = (more.get('data') or {}).get('musicList') or []
            if not mm:
                break
            ms += mm
            pn += 1
        if not ms:
            return None
        eps = []
        for idx, s in enumerate(ms):
            rid = str(s.get('rid') or s.get('musicrid') or '').replace('MUSIC_', '')
            if not rid:
                continue
            nm = self._safe(s.get('name') or '')
            ar = self._safe(s.get('artist') or '')
            eps.append('%s%s$kw_%s' % (nm, (' - ' + ar) if ar else '', rid))
            if idx < ARTIST_COVER_LIMIT:
                self._cover('kw_' + rid, s.get('pic') or s.get('albumpic') or '')
        if not eps:
            return None
        pf, pu = self._lines(eps, '酷我音乐')
        return {
            'vod_id': 'kwp_' + str(pid),
            'vod_name': self._clean(dd.get('name') or ''),
            'vod_pic': dd.get('img') or '',
            'vod_actor': self._clean(dd.get('uname') or ''),
            'vod_content': self._clean(dd.get('desc') or dd.get('info') or ''),
            'vod_play_from': pf,
            'vod_play_url': pu,
        }

    def _detail_kwb(self, bid):
        p = {'from': 'pc', 'fmt': 'json', 'pn': '0', 'rn': '300', 'type': 'bang',
             'data': 'content', 'id': str(bid), 'isbang': '1', 'show_copyright_off': '0'}
        res = self._kw_json(KW_BANG, p)
        ml = list(res.get('musiclist') or [])
        try:
            num = int(res.get('num') or 0)
        except Exception:
            num = 0
        pn = 1
        while ml and num > len(ml) and pn <= 10:
            p2 = dict(p)
            p2['pn'] = str(pn)
            more = self._kw_json(KW_BANG, p2).get('musiclist') or []
            if not more:
                break
            ml += more
            pn += 1
        if not ml:
            return None
        eps = []
        for s in ml:
            rid = str(s.get('id') or '').strip()
            if not rid:
                continue
            nm = self._safe(s.get('name') or '')
            ar = self._safe(s.get('artist') or '')
            eps.append('%s%s$kw_%s' % (nm, (' - ' + ar) if ar else '', rid))
        if not eps:
            return None
        pf, pu = self._lines(eps, '酷我音乐')
        name = self._clean(res.get('name') or '')
        pic = res.get('pic') or ''
        if not pic or pic.endswith('BangPic/'):
            pic = res.get('v9_pic2') or ''
        return {
            'vod_id': 'kwb_' + str(bid),
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': self._clean(res.get('pub') or ''),
            'vod_content': self._clean(res.get('info') or '') or ('酷我排行榜：' + name),
            'vod_play_from': pf,
            'vod_play_url': pu,
        }

    def _detail_kwa(self, aid):
        dd = self._kw_json(KW_ARTIST, {'artistid': str(aid), 'httpsStatus': '1'}).get('data') or {}
        fdata = self._kw_json(KW_ARTIST_MUSIC, {'artistid': str(aid), 'pn': '1',
                                                'rn': str(ARTIST_PAGE), 'httpsStatus': '1'}).get('data') or {}
        songs = list(fdata.get('list') or [])
        try:
            total = int(fdata.get('total') or len(songs))
        except Exception:
            total = len(songs)
        pages = min(int((total + ARTIST_PAGE - 1) / ARTIST_PAGE), ARTIST_MAX_PAGES)
        if songs and pages > 1:
            rest = list(range(2, pages + 1))
            got = self._parallel([(n, self._kw_songs_page, (str(aid), n)) for n in rest],
                                 time.time() + DETAIL_BUDGET)
            for n in rest:
                songs += got.get(n) or []
        if not songs:
            return None
        eps = []
        for idx, s in enumerate(songs):
            rid = str(s.get('rid') or s.get('musicrid') or '').replace('MUSIC_', '')
            if not rid:
                continue
            nm = self._safe(s.get('name') or '')
            ar = self._safe(s.get('artist') or '')
            eps.append('%s%s$kw_%s' % (nm, (' - ' + ar) if ar else '', rid))
            if idx < ARTIST_COVER_LIMIT:
                self._cover('kw_' + rid, s.get('pic') or s.get('albumpic') or '')
        if not eps:
            return None
        pf, pu = self._lines(eps, '酷我音乐')
        name = self._clean(dd.get('name') or '')
        desc = []
        for k, label in (('country', '地区'), ('gener', '性别'), ('birthday', '生日'),
                         ('language', '语言')):
            v = self._clean(dd.get(k) or '')
            if v:
                desc.append('%s：%s' % (label, v))
        return {
            'vod_id': 'kwa_' + str(aid),
            'vod_name': name or ('歌手 ' + str(aid)),
            'vod_pic': self._cover('kwa_' + str(aid), dd.get('pic') or ''),
            'vod_actor': name,
            'vod_remarks': '%s首' % (dd.get('musicNum') or len(songs)),
            'vod_content': ' | '.join(desc),
            'vod_play_from': pf,
            'vod_play_url': pu,
        }

    def _kw_songs_page(self, aid, pn):
        try:
            r = requests.get(KW_ARTIST_MUSIC,
                             params={'artistid': str(aid), 'pn': str(pn),
                                     'rn': str(ARTIST_PAGE), 'httpsStatus': '1'},
                             headers=self.web_headers, timeout=self.timeout, verify=False)
            j = r.json()
            return ((j.get('data') or {}).get('list') or []) if isinstance(j, dict) else []
        except Exception:
            return []

    @staticmethod
    def _parallel(jobs, deadline):
        out = {}
        remain = deadline - time.time()
        if not jobs or remain <= 0.3:
            return out
        ex = ThreadPoolExecutor(max_workers=min(ARTIST_WORKERS, len(jobs)))
        fmap = {}
        try:
            for key, fn, args in jobs:
                fmap[ex.submit(fn, *args)] = key
            done, _pending = wait(list(fmap), timeout=remain)
            for f in done:
                try:
                    out[fmap[f]] = f.result()
                except Exception:
                    pass
        finally:
            ex.shutdown(wait=False)
        return out

    def searchContent(self, key, quick, pg=1):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        items = []
        try:
            d = self._data(self._api(mod='movie', act='search', key=str(key), page=str(pg), pagesize='20'))
            for it in (d.get('list') or []):
                items.append(self._item_sy(it))
        except Exception:
            pass
        if self.music_on:
            try:
                for s in self._kw_search(key, pn=pg - 1, rn=20):
                    items.append(self._item_kw(s))
            except Exception:
                pass
        return {'page': pg, 'list': items}

    def _kw_search(self, kw, pn=0, rn=20):
        try:
            r = self.sess.get(KW_SEARCH, params={
                'all': str(kw), 'ft': 'music', 'rn': str(rn), 'pn': str(pn),
                'rformat': 'json', 'encoding': 'utf8', 'vipver': '1', 'show_copyright_off': '1',
            }, headers=self.web_headers, timeout=self.timeout, verify=False)
            t = r.text or ''
        except Exception:
            return []
        d = None
        try:
            d = json.loads(t)
        except Exception:
            try:
                d = ast.literal_eval(t)
            except Exception:
                d = None
        if not isinstance(d, dict):
            return []
        al = d.get('abslist')
        return al if isinstance(al, list) else []

    def playerContent(self, flag, id, vipFlags=None):
        vid = str(id or '')
        if '$' in vid:
            vid = vid.split('$')[-1]
        cover = self._cover_cache.get(vid, '')
        lyric = ''
        url = ''
        try:
            if vid.startswith('sy_'):
                rest = vid[3:]
                if '_' in rest:
                    mid, chap = rest.rsplit('_', 1)
                else:
                    mid, chap = rest, '1'
                d = self._data(self._api(mod='movie', act='wapseries', id=str(mid), movieId=str(chap)))
                url = d.get('SeriesUrl') or ''
                if not url:
                    for u in (d.get('signed_urls') or []):
                        if u:
                            url = u
                            break
                if not cover:
                    cover = self._cover_cache.get('sy_' + str(mid), '')
            elif vid.startswith('kw_'):
                rid = vid[3:]
                url = '%s?kw=%s' % (self.gate, rid)
                if not cover:
                    cover = self._cover_rid(rid)
                lyric = self._lyric_rid(rid)
            else:
                url = vid
        except Exception:
            url = ''

        if not url:
            return {'parse': 0, 'jx': 0, 'url': '', 'cover': cover, 'lyric': lyric,
                    'lrc': lyric,
                    'header': json.dumps(self.media_headers)}

        return {
            'parse': 0,
            'jx': 0,
            'url': self._final_url(url),
            'cover': cover,
            'lyric': lyric,
            'lrc': lyric,
            'header': json.dumps(self.media_headers),
        }

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return any(u.endswith(ext) or (ext + '?') in u
                   for ext in ('.mp3', '.m4a', '.aac', '.flac', '.wav', '.mp4', '.m3u8', '.ts'))

    def manualVideoCheck(self):
        return False

    def getProxyUrl(self):
        """返回壳端本地代理前缀（TVBox 系：图片/字幕/歌词代理 URL 模板）。"""
        return 'proxy.do?do='

    def localProxy(self, param):
        """歌词/图片本地代理通道。

        TVBox 系壳把 param 作为 dict 传入。支持：
          ?do=lyric&rid=<酷我rid>   → 返回标准 LRC 纯文本（text/plain，供壳逐行同步）
          ?do=cover&rid=<酷我rid>   → 返回歌曲封面图片字节
        """
        if isinstance(param, str):
            try:
                param = json.loads(param)
            except Exception:
                param = {}
        if not isinstance(param, dict):
            param = {}
        do = str(param.get('do') or '')
        rid = str(param.get('rid') or '').replace('MUSIC_', '')
        if not rid:
            return None
        if do == 'lyric':
            text = self._lyric_rid(rid)
            if not text:
                return None
            return [200, 'text/plain; charset=utf-8', text.encode('utf-8')]
        if do == 'cover':
            pic = self._cover_rid(rid)
            if not pic:
                return None
            try:
                r = self.sess.get(pic, headers=self.media_headers, timeout=self.timeout,
                                  verify=False)
                if r.status_code == 200:
                    return [200, r.headers.get('Content-Type') or 'image/jpeg', r.content]
            except Exception:
                return None
        return None

    def destroy(self):
        pass
