#!/usr/bin/env python3
"""地理院の最適化ベクトルタイルから、完成版に寄せた案内図（SVG）を描く。

外注の完成版の案内図は「白地・道路は幅員で描き分け・施設名と町丁名だけを置く」体裁で、
地理院の淡色ラスタタイル（make_map.py の既定）とは別物。ここはその体裁を作る側。

出典表示は SVG 内に焼き込む（画像だけ他所へ持ち出されても出典が外れないように）。
文字は font-family の列挙だけで指定する。SVG は base64 の data URI で <img> に
埋め込まれるため外部フォントを読み込めず、OS のシステムフォント名でしか当たらない。
"""
import html
import math
import os
import sys
import unicodedata
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import mvt_mini

ENDPOINT = 'https://cyberjapandata.gsi.go.jp/xyz/optimal_bvmap-v1/{z}/{x}/{y}.pbf'
USER_AGENT = 'LandStyle-SalesSheet/1.0 (GSI optimal bvmap composer)'
ATTRIBUTION = '出典：国土地理院（最適化ベクトルタイル）'
SOURCES = ['gsi-bvmap']
# 駅が枠の端から約15%内側に入る余白。駅名を枠内に収めるにはこれくらい要る
PAD = 0.42
DEFAULT_SPAN = 760   # 駅指定が無いときの半幅（zoom16 のワールドピクセル）
# 紙面の 71mm 幅に入れる以上、写す範囲には上限が要る。横 3.9km が限界
# （所沢のように最寄り駅が 1.3km ある物件でも駅を入れられる幅）。
# 枠に入らなかった駅は紙面の Access 欄（駅名と徒歩分）に任せる
MAX_WIDTH_M = 3900

# 施設名として扱う語。これを含む注記はラベルの優先度を上げる
FACILITY_WORDS = ('小学校', '中学校', '高等学校', '高校', '大学', '病院', '医院', 'クリニック',
                  '診療所', '郵便局', '役所', '役場', '支所', '出張所', '公民館', '図書館',
                  '公園', '交番', '警察', '消防', '銀行', '信用金庫', '駅', '神社', '寺',
                  'センター', 'ホーム', '保育', '幼稚園', 'こども園')


# この幅を超えて写すと細街路が網状に潰れるので、3m-5.5m の道も落とす
DECLUTTER_WIDTH_M = 2500


def road_style(category, width_rank, wide=False):
    """(線幅, 白抜きするか)。3m 未満は描かない（紙面サイズで黒く潰れる）。

    wide=True（広域）のときは 3m-5.5m も落とす。駅が遠い物件で 3km 以上を写すと、
    71mm の枠では細街路が灰色の網にしか見えず、幹線の形が読めなくなるため。
    """
    if category == '国道':
        return 14.0, True
    if category == '都道府県道':
        return 10.0, True
    if width_rank in ('13m-19.5m未満', '19.5m以上'):
        return 8.5, True
    if width_rank == '5.5m-13m未満':
        return 5.5, False
    if width_rank == '3m-5.5m未満':
        return (0.0, False) if wide else (2.4, False)
    return 0.0, False


def esc(text):
    return html.escape(str(text), quote=True)


def meters_per_pixel(lat, zoom):
    return 156543.03392 * math.cos(math.radians(lat)) / 2 ** zoom


def world(lat, lon, zoom):
    size = 256 * 2 ** zoom
    sin = math.sin(math.radians(lat))
    return ((lon + 180) / 360 * size,
            (0.5 - math.log((1 + sin) / (1 - sin)) / (4 * math.pi)) * size)


def text_width(text, font_size):
    """全角1.0・半角0.55で文字送りを見積もる。"""
    units = sum(1.0 if unicodedata.east_asian_width(ch) in 'WFA' else 0.55 for ch in text)
    return units * font_size


def wrap_label(text, limit=11):
    """長すぎる施設名を2行に割る。割る位置は括弧・中黒の手前を優先する。"""
    if len(text) <= limit:
        return [text]
    middle = len(text) // 2
    # 区切れる位置を先に集める。全体が括弧でくくられた名前のように1つも無いこともある
    breaks = [i for i in range(2, len(text) - 1)
              if text[i] in '「（(・／/' or text[i - 1] in '」）)・／/']
    best = min(breaks, key=lambda i: abs(i - middle)) if breaks else middle
    return [text[:best], text[best:]]


class TileFetcher:
    """タイルを1枚ずつファイルにキャッシュする。空ファイルは残さない。"""

    def __init__(self, cache):
        self.cache = Path(cache)
        self.fetched = 0
        self.cached = 0
        self.missing = []

    def __call__(self, zoom, x, y):
        path = self.cache / str(zoom) / str(x) / f'{y}.pbf'
        if path.is_file() and path.stat().st_size > 0:
            self.cached += 1
            return path.read_bytes()
        url = ENDPOINT.format(z=zoom, x=x, y=y)
        try:
            request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = response.read()
        except Exception as exc:                      # noqa: BLE001 - 1枚の失敗で全体を止めない
            self.missing.append((zoom, x, y, str(exc)))
            return None
        if not payload:
            # 範囲外・データ無しのタイル。空ファイルを置くと次回も空のまま読んでしまう
            self.missing.append((zoom, x, y, '空のタイル'))
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.pbf.part')
        temporary.write_bytes(payload)
        os.replace(temporary, path)
        self.fetched += 1
        return payload


class Labeller:
    """置けた分だけ描く。重なったら捨てる（完成版も重ねていない）。"""

    def __init__(self, width, height):
        self.width, self.height = width, height
        self.boxes = []

    def reserve(self, box):
        self.boxes.append(box)

    def place(self, x, y, w, h, offsets):
        for dx, dy in offsets:
            # 枠にぴったり付くと紙面で窮屈に見えるので内側に 14px 寄せる
            cx = min(max(x + dx, w / 2 + 14), self.width - w / 2 - 14)
            cy = min(max(y + dy, h / 2 + 14), self.height - h / 2 - 14)
            box = (cx - w / 2 - 3, cy - h / 2 - 3, cx + w / 2 + 3, cy + h / 2 + 3)
            if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]
                   for b in self.boxes):
                self.boxes.append(box)
                return cx, cy
        return None


def collect(fetch, zoom, origin, span, size, wide=False):
    """表示範囲のタイルを読んで、SVG 座標の図形とラベル候補を集める。"""
    x0, y0 = origin
    width, height = size
    scale_x, scale_y = width / span[0], height / span[1]

    def to_svg(wx, wy):
        return (wx - x0) * scale_x, (wy - y0) * scale_y

    shapes = dict(water=[], water_line=[], casing=[], core=[], minor=[], rail=[])
    annotations, seen = [], set()
    tiles = 0
    for tx in range(int(x0 // 256), int((x0 + span[0]) // 256) + 1):
        for ty in range(int(y0 // 256), int((y0 + span[1]) // 256) + 1):
            raw = fetch(zoom, tx, ty)
            if raw is None:
                continue
            tiles += 1
            tile = mvt_mini.decode(raw)

            def paths(name, _tile=tile, _tx=tx, _ty=ty):
                layer = _tile.get(name)
                if not layer:
                    return
                extent = layer['extent']
                for feature in layer['features']:
                    for ring in feature['rings']:
                        if len(ring) < 2:
                            continue
                        points = [to_svg((_tx + px / extent) * 256, (_ty + py / extent) * 256)
                                  for px, py in ring]
                        yield feature['properties'], 'M' + 'L'.join(f'{a:.1f} {b:.1f}' for a, b in points)

            for _, d in paths('WA'):
                shapes['water'].append(d)
            for name in ('WL', 'RvrCL'):
                for _, d in paths(name):
                    shapes['water_line'].append(d)
            for properties, d in paths('RdCL'):
                line_width, cased = road_style(properties.get('vt_rdctg'),
                                               properties.get('vt_rnkwidth'), wide)
                if line_width <= 0:
                    continue
                if cased:
                    shapes['casing'].append((d, line_width + 3.4))
                    shapes['core'].append((d, line_width))
                else:
                    shapes['minor'].append((d, line_width))
            for _, d in paths('RailCL'):
                shapes['rail'].append(d)

            layer = tile.get('Anno')
            if not layer:
                continue
            extent = layer['extent']
            for feature in layer['features']:
                text = feature['properties'].get('vt_text')
                if not text or not feature['rings']:
                    continue
                text = str(text)
                if text.replace('.', '').isdigit():
                    continue                       # 標高の数値
                if text.endswith('）') and '（' in text:
                    continue                       # 町丁名の略記。正式名のほうが別に入っている
                if text in seen:
                    continue
                seen.add(text)
                px, py = feature['rings'][0][0]
                annotations.append((text, *to_svg((tx + px / extent) * 256,
                                                  (ty + py / extent) * 256)))
    return shapes, annotations, tiles


def render(lat, lon, size=(1200, 800), zoom=16, label='現地', stations=(), cache=None,
           fetch=None, max_labels=30, max_towns=8, offline=False):
    """案内図の SVG 文字列と、作図の内訳を返す。"""
    width, height = size
    if not (360 <= width <= 6000 and 200 <= height <= 6000):
        raise ValueError('size は幅360〜6000、高さ200〜6000pxで指定してください')
    if not 10 <= zoom <= 18:
        raise ValueError('zoom は10〜18で指定してください（案内図は16が既定）')
    if fetch is None:
        if offline:
            fetch = lambda *_: None       # noqa: E731 - 通信しない検証用
        elif cache is None:
            raise ValueError('cache か fetch のどちらかが必要です')
        else:
            fetch = TileFetcher(cache)

    # 現地を中心に置き、指定された駅が入るまで広げてから紙面の比率に合わせる
    cx, cy = world(lat, lon, zoom)
    dx = dy = 0.0
    # 枠を広げる根拠にするのは最寄り駅だけ。2駅目が遠いときまで合わせると縮尺が落ちる
    nearest = min(stations, key=lambda s: math.dist(world(s['lat'], s['lon'], zoom), (cx, cy)),
                  default=None)
    if nearest is not None:
        sx, sy = world(nearest['lat'], nearest['lon'], zoom)
        dx, dy = abs(sx - cx), abs(sy - cy)
    if dx == 0.0 and dy == 0.0:
        dx, dy = DEFAULT_SPAN, DEFAULT_SPAN * height / width
    span_x, span_y = dx * 2 * (1 + PAD), dy * 2 * (1 + PAD)
    # 駅が現地と同じ緯度（または経度）だと片方が 0 になる。割り算で比べない
    if span_x * height < span_y * width:
        span_x = span_y * width / height
    else:
        span_y = span_x * height / width
    limit = MAX_WIDTH_M / meters_per_pixel(lat, zoom)
    clipped = span_x > limit
    if clipped:
        span_x, span_y = limit, limit * height / width
    origin = (cx - span_x / 2, cy - span_y / 2)
    scale_x, scale_y = width / span_x, height / span_y

    def to_svg(wx, wy):
        return (wx - origin[0]) * scale_x, (wy - origin[1]) * scale_y

    width_m = span_x * meters_per_pixel(lat, zoom)
    shapes, annotations, tiles = collect(fetch, zoom, origin, (span_x, span_y), size,
                                         wide=width_m > DECLUTTER_WIDTH_M)
    far = [station['name'] for station in stations
           if abs(world(station['lat'], station['lon'], zoom)[0] - cx) > span_x / 2
           or abs(world(station['lat'], station['lon'], zoom)[1] - cy) > span_y / 2]
    if tiles == 0 and not offline:
        raise RuntimeError('地図タイルを1枚も取得できませんでした（通信を確認してください）')

    labeller = Labeller(width, height)
    labeller.reserve((0, 0, 190, 140))                       # 方位記号
    labeller.reserve((width - 340, 0, width, 70))            # 見出しバッジ
    labeller.reserve((width - 380, height - 50, width, height))  # 出典

    drawn = []
    hx, hy = to_svg(cx, cy)
    lx = min(max(hx - 170, 130), width - 130)
    ly = min(max(hy + 120, 80), height - 80)
    drawn.append(f'<path class="leader" d="M{hx:.0f} {hy:.0f}L{lx:.0f} {ly:.0f}"/>'
                 f'<circle cx="{hx:.0f}" cy="{hy:.0f}" r="13" fill="#d7141a" '
                 f'stroke="#fff" stroke-width="4"/>'
                 f'<text class="here" x="{lx:.0f}" y="{ly + 28:.0f}">{esc(label)}</text>')
    labeller.reserve((lx - 120, ly - 24, lx + 120, ly + 60))

    candidates = [(0, station['name'], *to_svg(*world(station['lat'], station['lon'], zoom)), 'station')
                  for station in stations]
    # 駅名は上の候補で置くので、地理院の注記にある同じ駅名（「北朝霞駅」など）は捨てる
    station_names = {station['name'] for station in stations}
    station_names |= {name + '駅' for name in station_names}
    for text, x, y in annotations:
        if text in station_names:
            continue
        # 施設語を含むものだけ施設（黒丸つき）。それ以外は地名として灰色で置く。
        # 「中原後」「三室」のような小字に黒丸が付くと、施設と見分けがつかなくなる
        is_town = not any(word in text for word in FACILITY_WORDS)
        candidates.append((4 if is_town else 1, text, x, y, 'town' if is_town else 'poi'))

    towns = 0
    for priority, name, x, y, kind in sorted(candidates, key=lambda c: (c[0], c[1])):
        if len(drawn) > max_labels:
            break
        if kind == 'town' and towns >= max_towns:
            continue
        if not (0 < x < width and 0 < y < height):
            continue
        font_size = 34 if kind == 'station' else 25
        lines = [name] if kind == 'station' else wrap_label(name)
        box_w = max(text_width(line, font_size) for line in lines) + font_size * .2
        box_h = font_size * 1.3 * len(lines)
        spot = labeller.place(x, y, box_w, box_h,
                              ((0, -font_size * .9 - box_h / 2), (0, font_size * .9 + box_h / 2),
                               (box_w / 2 + font_size * .7, 0), (-box_w / 2 - font_size * .7, 0)))
        if spot is None:
            continue
        sx, sy = spot
        top = sy - box_h / 2 + font_size * 1.0
        css = {'station': 'stname', 'town': 'town', 'poi': 'poi'}[kind]
        spans = ''.join(f'<tspan x="{sx:.0f}" y="{top + i * font_size * 1.3:.0f}">{esc(line)}</tspan>'
                        for i, line in enumerate(lines))
        text_svg = f'<text class="{css}" font-size="{font_size}">{spans}</text>'
        if kind == 'town':
            towns += 1
            drawn.append(text_svg)
            continue
        radius = 11 if kind == 'station' else 5
        dot_class = 'stdot' if kind == 'station' else 'poidot'
        drawn.append(f'<circle class="{dot_class}" cx="{x:.0f}" cy="{y:.0f}" r="{radius}"/>' + text_svg)

    def stroked(group, paths):
        return f'<g class="{group}">' + ''.join(
            f'<path d="{d}" stroke-width="{w:.1f}"/>' for d, w in paths) + '</g>'

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">
<style>
text {{ font-family:'Hiragino Kaku Gothic ProN','Yu Gothic','Meiryo','Noto Sans JP',sans-serif;
  fill:#111; text-anchor:middle; paint-order:stroke fill; stroke:#fff; stroke-width:5px;
  stroke-linejoin:round; }}
.wa {{ fill:#e8ecee; stroke:none; }}
.wl {{ fill:none; stroke:#b9c3c8; stroke-width:3; }}
.casing path {{ fill:none; stroke:#111; stroke-linecap:round; stroke-linejoin:round; }}
.core path {{ fill:none; stroke:#fff; stroke-linecap:round; stroke-linejoin:round; }}
.minor path {{ fill:none; stroke:#3a3a3a; stroke-linecap:round; stroke-linejoin:round; }}
.railbase {{ fill:none; stroke:#111; stroke-width:7; }}
.railtie {{ fill:none; stroke:#fff; stroke-width:5; stroke-dasharray:4 9; }}
.leader {{ stroke:#111; stroke-width:7; fill:none; }}
.here {{ font-size:66px; font-weight:bold; stroke-width:10px; }}
.stname {{ font-weight:bold; }}
.stdot {{ fill:#fff; stroke:#111; stroke-width:5; }}
.poidot {{ fill:#111; stroke:#fff; stroke-width:2.5; }}
.town {{ fill:#555; letter-spacing:2px; }}
.frame {{ fill:none; stroke:#111; stroke-width:2; }}
.badge {{ fill:#111; }}
.badgetx {{ fill:#fff; stroke:none; font-weight:bold; }}
.credit {{ font-size:18px; fill:#444; text-anchor:end; stroke-width:3px; }}
</style>
<rect width="{width}" height="{height}" fill="#fff"/>
{''.join(f'<path class="wa" d="{d}Z"/>' for d in shapes['water'])}
{''.join(f'<path class="wl" d="{d}"/>' for d in shapes['water_line'])}
{stroked('casing', shapes['casing'])}{stroked('core', shapes['core'])}{stroked('minor', shapes['minor'])}
{''.join(f'<path class="railbase" d="{d}"/>' for d in shapes['rail'])}
{''.join(f'<path class="railtie" d="{d}"/>' for d in shapes['rail'])}
{''.join(drawn)}
<g transform="translate(60,90)"><path d="M0 -52L14 0L0 -14L-14 0Z" fill="#111" stroke="#fff" stroke-width="2"/>
<text x="0" y="34" font-size="30" font-weight="bold">N</text></g>
<rect class="badge" x="{width - 330}" y="16" width="314" height="42" rx="2"/>
<text class="badgetx" x="{width - 173}" y="46" font-size="24">GUIDE MAP／現地ご案内図</text>
<text class="credit" x="{width - 10}" y="{height - 16}">{esc(ATTRIBUTION)}</text>
<rect class="frame" x="1" y="1" width="{width - 2}" height="{height - 2}"/>
</svg>
'''
    info = dict(tiles=tiles, labels=len(drawn), zoom=zoom,
                width_m=round(width_m), clipped=clipped, far=far,
                decluttered=width_m > DECLUTTER_WIDTH_M,
                missing=getattr(fetch, 'missing', []),
                fetched=getattr(fetch, 'fetched', None),
                cached=getattr(fetch, 'cached', None))
    return svg, info


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='案内図（SVG）の単体確認用')
    parser.add_argument('lat', type=float)
    parser.add_argument('lon', type=float)
    parser.add_argument('out', type=Path)
    parser.add_argument('--size', default='1200x800')
    parser.add_argument('--zoom', type=int, default=16)
    parser.add_argument('--station', action='append', default=[],
                        help='駅名:緯度,経度')
    options = parser.parse_args()
    extras = []
    for item in options.station:
        name, coordinate = item.rsplit(':', 1)
        a, b = coordinate.split(',')
        extras.append(dict(name=name, lat=float(a), lon=float(b)))
    w, h = (int(v) for v in options.size.lower().split('x'))
    svg_text, detail = render(options.lat, options.lon, (w, h), options.zoom,
                              stations=extras, cache=options.out.parent / '.gsi-vt')
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(svg_text, encoding='utf-8')
    print(detail, '->', options.out.resolve())
