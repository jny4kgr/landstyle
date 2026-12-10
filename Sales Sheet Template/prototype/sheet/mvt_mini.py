"""Mapbox Vector Tile の最小デコーダ（依存なし）。

地理院ベクトルタイルを読むために必要な範囲だけ実装する。
仕様: https://github.com/mapbox/vector-tile-spec/tree/master/2.1
"""


def _varint(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 0x7F) << s
        if not x & 0x80:
            return r, i
        s += 7


def _fields(b, i, end):
    """(field_number, wire_type, value_or_(start,end), next_i) を順に返す。"""
    while i < end:
        key, i = _varint(b, i)
        fn, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(b, i); yield fn, wt, v
        elif wt == 2:
            n, i = _varint(b, i); yield fn, wt, (i, i + n); i += n
        elif wt == 5:
            yield fn, wt, (i, i + 4); i += 4
        elif wt == 1:
            yield fn, wt, (i, i + 8); i += 8
        else:
            raise ValueError(f'未対応の wire type {wt}')


def _value(b, s, e):
    for fn, wt, v in _fields(b, s, e):
        if fn == 1: return b[v[0]:v[1]].decode('utf-8', 'replace')
        if fn == 4: return v
        if fn == 5: return v
        if fn == 6: return (v >> 1) ^ -(v & 1)
        if fn == 7: return bool(v)
        if fn in (2, 3):
            import struct
            raw = b[v[0]:v[1]]
            return struct.unpack('<f' if fn == 2 else '<d', raw)[0]
    return None


def _geometry(b, s, e):
    """コマンド列を [[(x,y),...], ...] に展開する（タイル座標のまま）。"""
    nums = []
    i = s
    while i < e:
        n, i = _varint(b, i); nums.append(n)
    rings, cur, x, y, i = [], [], 0, 0, 0
    while i < len(nums):
        cmd, cnt = nums[i] & 7, nums[i] >> 3; i += 1
        if cmd in (1, 2):
            for _ in range(cnt):
                dx = (nums[i] >> 1) ^ -(nums[i] & 1); i += 1
                dy = (nums[i] >> 1) ^ -(nums[i] & 1); i += 1
                x += dx; y += dy
                if cmd == 1:
                    if cur: rings.append(cur)
                    cur = [(x, y)]
                else:
                    cur.append((x, y))
        elif cmd == 7:
            if cur:
                cur.append(cur[0]); rings.append(cur); cur = []
        else:
            break
    if cur: rings.append(cur)
    return rings


def decode(data):
    """{レイヤ名: {'extent':int, 'features':[{'type':int,'properties':dict,'rings':[...]}]}}"""
    out = {}
    for fn, wt, v in _fields(data, 0, len(data)):
        if fn != 3: continue
        ls, le = v
        name, extent, keys, vals, feats = '', 4096, [], [], []
        for lfn, lwt, lv in _fields(data, ls, le):
            if lfn == 1: name = data[lv[0]:lv[1]].decode('utf-8', 'replace')
            elif lfn == 3: keys.append(data[lv[0]:lv[1]].decode('utf-8', 'replace'))
            elif lfn == 4: vals.append(_value(data, lv[0], lv[1]))
            elif lfn == 5: extent = lv
            elif lfn == 2: feats.append(lv)
        parsed = []
        for fs, fe in feats:
            tags, gtype, rings = [], 0, []
            for ffn, ffwt, ffv in _fields(data, fs, fe):
                if ffn == 2:
                    if ffwt == 2:
                        i = ffv[0]
                        while i < ffv[1]:
                            t, i = _varint(data, i); tags.append(t)
                    else:
                        tags.append(ffv)
                elif ffn == 3: gtype = ffv
                elif ffn == 4: rings = _geometry(data, ffv[0], ffv[1])
            props = {}
            for a in range(0, len(tags) - 1, 2):
                ki, vi = tags[a], tags[a + 1]
                if ki < len(keys) and vi < len(vals): props[keys[ki]] = vals[vi]
            parsed.append({'type': gtype, 'properties': props, 'rings': rings})
        out[name] = {'extent': extent, 'features': parsed}
    return out
