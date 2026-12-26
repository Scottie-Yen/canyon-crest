import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import math
import re
import secrets
import time
from urllib.parse import parse_qs, quote, urlparse
from js import Object, Response as JsResponse, Uint8Array, crypto, fetch as js_fetch
from pyodide.ffi import to_js
from workers import Response, WorkerEntrypoint

try:
    from wra_stations import WRA_WATER_STATIONS
except ImportError:
    from backend.wra_stations import WRA_WATER_STATIONS

try:
    from pyodide.ffi import jsnull
except ImportError:
    jsnull = None

SESSION_COOKIE_NAME = "cc_session"
GUEST_SESSION_TOKEN = "guest_readonly_session"
SESSION_TTL_DEFAULT = 60 * 60 * 24          # 未勾選自動登入：24 小時（瀏覽器關閉即清除）
SESSION_TTL_REMEMBER = 60 * 60 * 24 * 400   # 自動登入：400 天（瀏覽器上限，且每次開啟會自動續期直到登出）
TOGGLEABLE_MODULE_IDS = ("gpx", "topo", "sunriver", "segments", "weather", "notes", "feedback")
PBKDF2_ITERATIONS = 100_000
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.@-]{3,40}$")
ALLOWED_STATUSES = {"pending", "approved", "rejected"}
ALLOWED_ROLES = {"admin", "member", "guest"}
ALLOWED_PERMISSIONS = {"admin", "member", "guest", "suspended"}
ALLOWED_FEEDBACK_STATUSES = {"pending", "resolved", "closed"}
ALLOWED_NOTE_VISIBILITIES = {"private", "shared", "public"}
NOTE_IMAGE_KEY_RE = re.compile(r"/api/notes/media/(notes/images/[a-zA-Z0-9_./-]+)")
OPEN_METEO_MODELS = {
    "best_match": {"label": "綜合預設", "short": "綜合", "api_model": None},
    "ecmwf_ifs025": {"label": "ECMWF 歐洲", "short": "ECMWF", "api_model": "ecmwf_ifs025"},
    "gfs_seamless": {"label": "GFS 美國", "short": "GFS", "api_model": "gfs_seamless"},
    "jma_seamless": {"label": "JMA 日本", "short": "JMA", "api_model": "jma_seamless"},
    "icon_seamless": {"label": "ICON 德國", "short": "ICON", "api_model": "icon_seamless"},
}
COMPARE_MODEL_KEYS = ("ecmwf_ifs025", "gfs_seamless", "jma_seamless", "icon_seamless")
TAIWAN_SNOWLINE_PEAKS = (
    {"id": "xueshan", "name": "雪山主峰", "region": "北部・雪山山脈", "lat": 24.3834, "lon": 121.2314, "ele_m": 3886},
    {"id": "nanhu", "name": "南湖大山", "region": "北部・中央山脈北段", "lat": 24.3611, "lon": 121.4395, "ele_m": 3742},
    {"id": "hehuan", "name": "合歡山／武嶺", "region": "中部・公路雪線指標", "lat": 24.1370, "lon": 121.2756, "ele_m": 3275},
    {"id": "gandruwan", "name": "干卓萬山", "region": "中部・中央山脈中段", "lat": 23.9241, "lon": 121.1160, "ele_m": 3284},
    {"id": "yushan", "name": "玉山主峰", "region": "中南部・全台最高峰", "lat": 23.4700, "lon": 120.9573, "ele_m": 3952},
    {"id": "jiaminghu", "name": "嘉明湖／向陽山", "region": "南部・南二段指標", "lat": 23.2932, "lon": 121.0345, "ele_m": 3603},
    {"id": "beidawu", "name": "北大武山", "region": "南端・高屏百岳指標", "lat": 22.6267, "lon": 120.7611, "ele_m": 3092},
)
MAX_FEEDBACK_IMAGES = 5
MAX_WEATHER_SNAPSHOT_CHARTS = 30
MEMBER_WEATHER_SNAPSHOT_LIMIT = 10
MAX_WEATHER_SNAPSHOT_JSON_BYTES = 2 * 1024 * 1024
ALLOWED_CWA_IMAGE_HOSTS = {
    "www.cwa.gov.tw",
    "opendata.cwa.gov.tw",
    "cwaopendata.s3.ap-northeast-1.amazonaws.com",
    "cwaopendata.s3-ap-northeast-1.amazonaws.com",
    "cwaopendata.s3.amazonaws.com",
}
ALLOWED_IMAGE_TYPES = {
    "image/webp": "webp",
    "image/jpeg": "jpg",
    "image/png": "png",
}
MAX_IMAGE_BYTES = 5 * 1024 * 1024          # 單張壓縮圖上限 5MB
MAX_AVATAR_BYTES = 512 * 1024              # 個人大頭照上限 512KB
MAX_GPX_BYTES = 15 * 1024 * 1024           # 單份 GPX XML 上限 15MB
MAX_TOPO_BYTES = 2 * 1024 * 1024         # 單份 TOPO JSON 上限 2MB
MAX_SUNRIVER_BYTES = 2 * 1024 * 1024     # 單份百岳上河行程 JSON 上限 2MB
MAX_SEGMENT_PLAN_BYTES = 2 * 1024 * 1024 # 單份實測路段行程 JSON 上限 2MB
DATE_YYYY_MM_DD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ALLOWED_GENDERS = {"", "男", "女", "其他"}
ALLOWED_BLOOD_TYPES = {"", "A", "B", "O", "AB", "不清楚"}
PROFILE_FIELD_SPECS = [
    ("real_name", "真實姓名", 60),
    ("gender", "性別", 16),
    ("birth_date", "出生年月日", 20),
    ("nationality", "國籍", 40),
    ("id_number", "身分證字號／護照號碼", 40),
    ("email", "Email", 120),
    ("phone", "手機號碼", 30),
    ("address", "聯絡地址", 200),
    ("emergency_contact_name", "緊急聯絡人", 60),
    ("emergency_contact_relation", "緊急聯絡人關係", 40),
    ("emergency_contact_phone", "緊急聯絡人電話", 30),
    ("blood_type", "血型", 16),
    ("medical_note", "醫療／過敏／病史備註", 500),
    ("safety_note", "保險／衛星通訊／留守備註", 500),
]


def is_nullish(val) -> bool:
    return val is None or val is jsnull


def to_js_obj(data: dict):
    return to_js(data, dict_converter=Object.fromEntries)


def json_response(data, status=200, extra_headers=None):
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }
    if extra_headers:
        headers.update(extra_headers)
    return Response(
        json.dumps(data, ensure_ascii=False),
        status=status,
        headers=headers,
    )


def detect_image_magic_type(raw_bytes: bytes) -> str:
    """檢查上傳檔案真實檔頭魔數（Magic Bytes），防止偽造 Content-Type 上傳非圖片檔案。"""
    if not raw_bytes or len(raw_bytes) < 12:
        return ""
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return ""


def verify_same_origin(request, parsed_url) -> bool:
    """驗證寫入型 API 請求之 Origin / Referer 是否與本站同源，強化 CSRF 防禦。"""
    req_host = (parsed_url.hostname or "").lower()
    req_netloc = (parsed_url.netloc or "").lower()
    is_local_server = req_host in ("127.0.0.1", "localhost")

    def is_allowed_source(raw_url: str) -> bool:
        try:
            src = urlparse(raw_url)
        except Exception:
            return False
        src_host = (src.hostname or "").lower()
        src_netloc = (src.netloc or "").lower()
        if not src_host:
            return False
        if src_netloc == req_netloc:
            return True
        if is_local_server and src_host in ("127.0.0.1", "localhost"):
            return True
        return False

    origin = (request.headers.get("origin") or "").strip()
    if origin:
        if origin.lower() == "null":
            return False
        return is_allowed_source(origin)

    referer = (request.headers.get("referer") or "").strip()
    if referer:
        return is_allowed_source(referer)

    return True


def row_to_dict(row):
    if is_nullish(row) or not row:
        return None
    val = row.to_py() if hasattr(row, "to_py") else row
    if not isinstance(val, dict) or not val:
        return None
    return val


def rows_to_list(result):
    if is_nullish(result) or not result:
        return []
    raw = getattr(result, "results", None)
    if is_nullish(raw) or not raw:
        return []
    data = raw.to_py() if hasattr(raw, "to_py") else list(raw)
    return data if isinstance(data, list) else []


def safe_json_loads(raw_text, fallback):
    try:
        return json.loads(raw_text) if raw_text else fallback
    except Exception:
        return fallback

def extract_descent_m(stats) -> float:
    if not isinstance(stats, dict):
        return 0.0
    for key in ("totalDescent", "totalDescentM", "descent", "descent_m", "elevationLoss"):
        val = stats.get(key)
        if val is not None and val != "":
            try:
                return abs(float(val))
            except (TypeError, ValueError):
                pass
    return 0.0

def sanitize_image_keys(raw_keys) -> list:
    if not isinstance(raw_keys, list):
        return []
    seen = set()
    cleaned = []
    for k in raw_keys:
        if not isinstance(k, str):
            continue
        key = k.strip()
        if key.startswith("gpx/images/") and ".." not in key and key not in seen:
            seen.add(key)
            cleaned.append(key)
    return cleaned


def count_photos(waypoints: list, annotations: list) -> int:
    total = 0
    for group in (waypoints, annotations):
        if not isinstance(group, list):
            continue
        for item in group:
            if isinstance(item, dict) and isinstance(item.get("images"), list):
                total += len(item["images"])
    return total


def xml_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _replace_section_name_and_desc(section_body: str, title: str, description: str) -> str:
    escaped_title = xml_escape(title)
    escaped_desc = xml_escape(description)

    if re.search(r"<name>[\s\S]*?</name>", section_body):
        updated = re.sub(
            r"<name>[\s\S]*?</name>",
            lambda _m: f"<name>{escaped_title}</name>",
            section_body,
            count=1,
        )
    else:
        updated = f"\n    <name>{escaped_title}</name>{section_body}"

    if description:
        if re.search(r"<desc>[\s\S]*?</desc>", updated):
            updated = re.sub(
                r"<desc>[\s\S]*?</desc>",
                lambda _m: f"<desc>{escaped_desc}</desc>",
                updated,
                count=1,
            )
        else:
            updated = re.sub(
                r"(</name>)",
                lambda m: f"{m.group(1)}\n    <desc>{escaped_desc}</desc>",
                updated,
                count=1,
            )
    else:
        updated = re.sub(r"\n?[ \t]*<desc>[\s\S]*?</desc>", "", updated, count=1)

    return updated


def update_gpx_xml_metadata(gpx_xml: str, title: str, description: str) -> str:
    if not gpx_xml:
        return gpx_xml

    updated = re.sub(
        r"(<metadata\b[^>]*>)([\s\S]*?)(</metadata>)",
        lambda m: f"{m.group(1)}{_replace_section_name_and_desc(m.group(2), title, description)}{m.group(3)}",
        gpx_xml,
        count=1,
    )
    updated = re.sub(
        r"(<trk\b[^>]*>)([\s\S]*?)(<trkseg\b|</trk>)",
        lambda m: f"{m.group(1)}{_replace_section_name_and_desc(m.group(2), title, description)}{m.group(3)}",
        updated,
        count=1,
    )
    return updated

def clean_num(val: float):
    r = round(float(val or 0), 1)
    return int(r) if r.is_integer() else r


ALLOWED_LANDMARK_CATEGORIES = {
    "general",
    "trailhead",
    "peak",
    "camp",
    "cabin",
    "fork",
    "water",
    "canyon",
}


def parse_finite_float(val, default=None):
    if val is None or val == "":
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return num


def calc_percentile(sorted_vals: list, pct: float) -> float:
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    if n == 1:
        return float(sorted_vals[0])
    pos = max(0.0, min(1.0, pct)) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo]) * (1.0 - frac) + float(sorted_vals[hi]) * frac


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def validate_landmark_fields(data: dict):
    if not isinstance(data, dict):
        return None, "地標資料格式錯誤"

    name = str(data.get("name", "")).strip()
    if not (1 <= len(name) <= 80):
        return None, "地標名稱需為 1～80 字"

    route_name = str(data.get("route_name", "")).strip()[:80]
    sunriver_name = str(data.get("sunriver_name", "")).strip()[:80]
    note = str(data.get("note", "")).strip()[:300]

    lat = parse_finite_float(data.get("lat"))
    lon = parse_finite_float(data.get("lon"))
    if lat is None or lon is None or not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        return None, "請提供有效的經緯度座標"

    ele_m = parse_finite_float(data.get("ele_m"), 0.0)
    ele_m = max(-500.0, min(9000.0, ele_m))

    radius_raw = parse_finite_float(data.get("radius_m"), 45.0)
    radius_m = int(round(max(15.0, min(300.0, radius_raw))))

    category = str(data.get("category", "general")).strip().lower()
    if category not in ALLOWED_LANDMARK_CATEGORIES:
        category = "general"

    return {
        "name": name,
        "route_name": route_name,
        "sunriver_name": sunriver_name,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "ele_m": round(ele_m, 1),
        "radius_m": radius_m,
        "category": category,
        "note": note,
    }, None


def downsample_packed_coords(packed_points: list, start_idx: int, end_idx: int, max_pts: int = 80) -> list:
    count = end_idx - start_idx + 1
    if count <= 0:
        return []
    if count <= max_pts:
        return [
            [round(float(packed_points[i][0]), 5), round(float(packed_points[i][1]), 5)]
            for i in range(start_idx, end_idx + 1)
        ]
    step = (count - 1) / float(max_pts - 1)
    out = []
    for k in range(max_pts):
        idx = start_idx + int(round(k * step))
        pt = packed_points[idx]
        out.append([round(float(pt[0]), 5), round(float(pt[1]), 5)])
    return out


def build_preview_segments(packed_points: list, max_total_pts: int = 600, max_jump_m: float = 800.0) -> list:
    if not isinstance(packed_points, list) or len(packed_points) < 2:
        return []

    groups = []
    cur_group = []
    cur_seg = None
    for pt in packed_points:
        seg_id = int(pt[8]) if len(pt) >= 9 else 0
        if cur_group:
            prev = cur_group[-1]
            jumped = (
                seg_id != cur_seg
                or haversine_meters(float(prev[0]), float(prev[1]), float(pt[0]), float(pt[1])) > max_jump_m
            )
            if jumped:
                if len(cur_group) >= 2:
                    groups.append(cur_group)
                cur_group = []
        cur_group.append(pt)
        cur_seg = seg_id
    if len(cur_group) >= 2:
        groups.append(cur_group)

    total_pts = sum(len(g) for g in groups)
    if total_pts < 2:
        return []

    out = []
    for grp in groups:
        quota = max(2, int(round((len(grp) / float(total_pts)) * max_total_pts)))
        line = downsample_packed_coords(grp, 0, len(grp) - 1, quota)
        if len(line) >= 2:
            out.append(line)
    return out


def erase_detour_loops(
    packed_points: list,
    start_idx: int,
    end_idx: int,
    join_radius_m: float = 25.0,
    min_loop_dist_m: float = 600.0,
    max_ele_diff_m: float = 12.0,
) -> list:
    """
    自動切除 A → B 之間的中途繞路／支線 O 型環（例如從山屋出發先去撿馬比杉山再回山屋才往主峰）：
    僅當軌跡在某點離開後走了 >= 600m 又精準回到原叉路／山屋（同高度 ±12m、距離 <= 25m）才切除，
    避免把陡坡之字形髮夾彎誤判成繞路而截斷。
    """
    if end_idx <= start_idx:
        return [(start_idx, end_idx)]

    cell_size = 0.00035  # 約 39m
    grid = {}
    for k in range(start_idx, end_idx + 1):
        pt = packed_points[k]
        cx = int(math.floor(float(pt[0]) / cell_size))
        cy = int(math.floor(float(pt[1]) / cell_size))
        grid.setdefault((cx, cy), []).append(k)

    kept_spans = []
    cur_span_start = start_idx
    i = start_idx

    while i < end_idx:
        pt_i = packed_points[i]
        lat_i = float(pt_i[0])
        lon_i = float(pt_i[1])
        ele_i = float(pt_i[2])
        dist_i = float(pt_i[3])
        cx = int(math.floor(lat_i / cell_size))
        cy = int(math.floor(lon_i / cell_size))

        best_j = -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                bucket = grid.get((cx + dx, cy + dy))
                if not bucket:
                    continue
                for j in reversed(bucket):
                    if j <= i + 3 or j <= best_j:
                        break
                    pt_j = packed_points[j]
                    if float(pt_j[3]) - dist_i < min_loop_dist_m:
                        break
                    if abs(float(pt_j[2]) - ele_i) > max_ele_diff_m:
                        continue
                    if haversine_meters(lat_i, lon_i, float(pt_j[0]), float(pt_j[1])) <= join_radius_m:
                        best_j = j
                        break

        if best_j != -1:
            if i > cur_span_start:
                kept_spans.append((cur_span_start, i))
            cur_span_start = best_j
            i = best_j
        else:
            i += 1

    if end_idx >= cur_span_start:
        kept_spans.append((cur_span_start, end_idx))
    return kept_spans or [(start_idx, end_idx)]


def downsample_spans_coords(packed_points: list, spans: list, max_pts: int = 80) -> list:
    indices = []
    for a, b in spans:
        for k in range(a, b + 1):
            if not indices or indices[-1] != k:
                indices.append(k)
    if not indices:
        return []
    if len(indices) <= max_pts:
        return [
            [round(float(packed_points[idx][0]), 5), round(float(packed_points[idx][1]), 5)]
            for idx in indices
        ]
    step = (len(indices) - 1) / float(max_pts - 1)
    out = []
    for k in range(max_pts):
        idx = indices[int(round(k * step))]
        pt = packed_points[idx]
        out.append([round(float(pt[0]), 5), round(float(pt[1]), 5)])
    return out


def extract_segment_between_points(
    packed_points: list,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    radius_m: float = 60.0,
):
    if not isinstance(packed_points, list) or len(packed_points) < 2:
        return None

    lat_margin = radius_m / 80000.0
    lon_margin = radius_m / 70000.0

    def find_passes(target_lat: float, target_lon: float):
        passes = []
        active = None
        for i, pt in enumerate(packed_points):
            if not isinstance(pt, (list, tuple)) or len(pt) < 8:
                continue
            plat = float(pt[0])
            plon = float(pt[1])
            if abs(plat - target_lat) <= lat_margin and abs(plon - target_lon) <= lon_margin:
                d = haversine_meters(plat, plon, target_lat, target_lon)
                if d <= radius_m:
                    if active is None:
                        active = {"idx": i, "min_dist": d}
                    elif d < active["min_dist"]:
                        active["idx"] = i
                        active["min_dist"] = d
                    continue
            if active is not None:
                passes.append(active)
                active = None
        if active is not None:
            passes.append(active)
        return passes

    passes_a = find_passes(from_lat, from_lon)
    passes_b = find_passes(to_lat, to_lon)
    if not passes_a or not passes_b:
        return None

    def evaluate_spans(kept_spans: list, raw_start: int, raw_end: int):
        dist_m = 0.0
        asc_m = 0.0
        desc_m = 0.0
        mov_sec = 0
        ela_sec = 0
        excluded_long_stop_sec = 0
        max_single_gap_m = 0.0
        total_gap_m = 0.0

        # 1. 起點 A／終點 B 半徑 80m 內的停留（如登頂拍照、看日出、山屋整裝／收帳）全部扣除，
        #    避免把山頂／山屋休息時間誤算進出發或抵達該段的行走時間。
        # 2. 途中同一區域（<= 100m）連續停頓 >= 10 分鐘（午餐／大休／山屋過夜）自動扣除，
        #    保留 10 分鐘內的正常沿途喘氣小休，讓時間貼近一般山友的客觀行程時間（比照上河）。
        endpoint_rest_radius_m = 80.0
        long_stop_threshold_sec = 600
        stop_cluster_radius_m = 100.0
        stop_anchor = None
        stop_cluster_pau = 0

        def flush_stop_cluster():
            nonlocal excluded_long_stop_sec, stop_anchor, stop_cluster_pau
            if stop_cluster_pau >= long_stop_threshold_sec:
                excluded_long_stop_sec += stop_cluster_pau
            stop_anchor = None
            stop_cluster_pau = 0

        prev_span_end = None
        for span_a, span_b in kept_spans:
            if span_b <= span_a:
                continue
            if prev_span_end is not None:
                p_last = packed_points[prev_span_end]
                p_next = packed_points[span_a]
                bridge_m = haversine_meters(
                    float(p_last[0]), float(p_last[1]), float(p_next[0]), float(p_next[1])
                )
                if bridge_m > 300.0:
                    total_gap_m += bridge_m
                    if bridge_m > max_single_gap_m:
                        max_single_gap_m = bridge_m
            prev_span_end = span_b

            pt_sa = packed_points[span_a]
            pt_sb = packed_points[span_b]
            dist_m += max(0.0, float(pt_sb[3]) - float(pt_sa[3]))
            asc_m += max(0.0, float(pt_sb[4]) - float(pt_sa[4]))
            desc_m += max(0.0, float(pt_sb[5]) - float(pt_sa[5]))
            mov_sec += max(0, int(round(float(pt_sb[6]) - float(pt_sa[6]))))
            ela_sec += max(0, int(round(float(pt_sb[7]) - float(pt_sa[7]))))

            flush_stop_cluster()
            for k in range(span_a + 1, span_b + 1):
                p_prev = packed_points[k - 1]
                p_curr = packed_points[k]
                prev_lat, prev_lon = float(p_prev[0]), float(p_prev[1])
                curr_lat, curr_lon = float(p_curr[0]), float(p_curr[1])
                step_m = haversine_meters(prev_lat, prev_lon, curr_lat, curr_lon)
                if step_m > 300.0:
                    total_gap_m += step_m
                    if step_m > max_single_gap_m:
                        max_single_gap_m = step_m

                d_ela = max(0, int(round(float(p_curr[7]) - float(p_prev[7]))))
                d_mov = max(0, int(round(float(p_curr[6]) - float(p_prev[6]))))
                d_pau = max(0, d_ela - d_mov)
                if d_pau > 0:
                    near_endpoint = (
                        haversine_meters(prev_lat, prev_lon, from_lat, from_lon) <= endpoint_rest_radius_m
                        or haversine_meters(prev_lat, prev_lon, to_lat, to_lon) <= endpoint_rest_radius_m
                        or haversine_meters(curr_lat, curr_lon, from_lat, from_lon) <= endpoint_rest_radius_m
                        or haversine_meters(curr_lat, curr_lon, to_lat, to_lon) <= endpoint_rest_radius_m
                    )
                    if near_endpoint:
                        flush_stop_cluster()
                        excluded_long_stop_sec += d_pau
                    elif stop_anchor is None:
                        stop_anchor = (prev_lat, prev_lon)
                        stop_cluster_pau = d_pau
                    elif (
                        haversine_meters(stop_anchor[0], stop_anchor[1], curr_lat, curr_lon)
                        <= stop_cluster_radius_m
                    ):
                        stop_cluster_pau += d_pau
                    else:
                        flush_stop_cluster()
                        stop_anchor = (prev_lat, prev_lon)
                        stop_cluster_pau = d_pau
                elif stop_anchor is not None and (
                    haversine_meters(stop_anchor[0], stop_anchor[1], curr_lat, curr_lon)
                    > stop_cluster_radius_m
                ):
                    flush_stop_cluster()
            flush_stop_cluster()

        if dist_m < 20.0 or mov_sec < 10:
            return None
        max_allowed_single_gap = max(1200.0, min(3000.0, dist_m * 0.12))
        if max_single_gap_m > max_allowed_single_gap or total_gap_m > max(250.0, dist_m * 0.15):
            return None
        pure_speed_kmh = (dist_m / 1000.0) / (mov_sec / 3600.0)
        if pure_speed_kmh > 14.0:
            return None

        trip_sec = max(mov_sec, ela_sec - excluded_long_stop_sec)
        trip_speed_kmh = (dist_m / 1000.0) / (trip_sec / 3600.0)
        start_pt = packed_points[kept_spans[0][0]]
        end_pt = packed_points[kept_spans[-1][1]]
        return {
            "start_idx": raw_start,
            "end_idx": raw_end,
            "from_ele_m": round(float(start_pt[2]), 1),
            "to_ele_m": round(float(end_pt[2]), 1),
            "distance_m": round(dist_m, 1),
            "ascent_m": round(asc_m, 1),
            "descent_m": round(desc_m, 1),
            "moving_seconds": trip_sec,
            "pure_moving_seconds": mov_sec,
            "elapsed_seconds": max(trip_sec, ela_sec),
            "paused_seconds": max(0, excluded_long_stop_sec),
            "avg_speed_kmh": round(trip_speed_kmh, 2),
            "slice_coords": downsample_spans_coords(packed_points, kept_spans, 80),
        }

    best = None
    matched_a_indices = set()
    for pb in passes_b:
        latest_a = None
        for ai in range(len(passes_a) - 1, -1, -1):
            if passes_a[ai]["idx"] < pb["idx"]:
                latest_a = passes_a[ai]
                break
        if latest_a is None:
            continue

        # 僅在同一個起點 A 已成功配對到較早的 B 時才跳過後續 B，
        # 避免較早的 B 因訊號缺口驗證失敗而把後面正常的 B 也一起擋掉
        if latest_a["idx"] in matched_a_indices:
            continue

        # 自動切除中途支線繞路／O 型來回，只保留 A → B 最短直達路徑
        kept_spans = erase_detour_loops(packed_points, latest_a["idx"], pb["idx"])
        cand = evaluate_spans(kept_spans, latest_a["idx"], pb["idx"])
        if cand is not None:
            matched_a_indices.add(latest_a["idx"])
            if best is None or cand["distance_m"] < best["distance_m"]:
                best = cand

    if best is not None:
        return best

    # 備援：處理多日合併且順序錯亂（時間戳亦被改寫）的 GPX，
    # 將各連續子段依「sub_seg 切換或單步 > 500m」拆段後自動空間串接
    sub_ranges = []
    sr_start = 0
    for k in range(1, len(packed_points)):
        p_prev = packed_points[k - 1]
        p_curr = packed_points[k]
        seg_prev = int(p_prev[8]) if len(p_prev) >= 9 else 0
        seg_curr = int(p_curr[8]) if len(p_curr) >= 9 else 0
        step_m = haversine_meters(
            float(p_prev[0]), float(p_prev[1]), float(p_curr[0]), float(p_curr[1])
        )
        if seg_curr != seg_prev or step_m > 500.0:
            if k - 1 > sr_start:
                sub_ranges.append((sr_start, k - 1))
            sr_start = k
    if len(packed_points) - 1 > sr_start:
        sub_ranges.append((sr_start, len(packed_points) - 1))

    if len(sub_ranges) < 2:
        return None

    def range_of_idx(idx: int):
        for r_idx, (a, b) in enumerate(sub_ranges):
            if a <= idx <= b:
                return r_idx
        return -1

    adj = {r_idx: [] for r_idx in range(len(sub_ranges))}
    for i, (_, end_i) in enumerate(sub_ranges):
        p_end = packed_points[end_i]
        for j, (start_j, _) in enumerate(sub_ranges):
            if i == j:
                continue
            p_start = packed_points[start_j]
            if haversine_meters(float(p_end[0]), float(p_end[1]), float(p_start[0]), float(p_start[1])) <= 1000.0:
                adj[i].append(j)

    for pa in passes_a:
        ra = range_of_idx(pa["idx"])
        if ra < 0:
            continue
        for pb in passes_b:
            rb = range_of_idx(pb["idx"])
            if rb < 0 or rb == ra:
                continue
            # BFS 找最短串接子段鏈 ra -> ... -> rb
            queue = [[ra]]
            visited = {ra}
            chain = None
            while queue:
                path = queue.pop(0)
                cur = path[-1]
                if cur == rb:
                    chain = path
                    break
                if len(path) >= 6:
                    continue
                for nxt in adj.get(cur, []):
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(path + [nxt])
            if not chain:
                continue

            chained_spans = []
            for pos, r_idx in enumerate(chain):
                r_start, r_end = sub_ranges[r_idx]
                s_a = pa["idx"] if pos == 0 else r_start
                s_b = pb["idx"] if pos == len(chain) - 1 else r_end
                if s_b > s_a:
                    chained_spans.extend(erase_detour_loops(packed_points, s_a, s_b))
                elif pos == len(chain) - 1 and s_b == s_a and chained_spans:
                    # 終點 B 剛好落在末段起點（例如 Day 3 從南湖山屋起走），加入端點供橋接距離檢查
                    chained_spans.append((s_a, s_a))
            if chained_spans:
                valid_spans = [(a, b) for a, b in chained_spans if b > a]
                if not valid_spans:
                    continue
                extra_edge_gap = 0.0
                # 檢查起點 A 到第一段保留起點、以及最後一段終點到終點 B 的邊界橋接空缺
                p_head = packed_points[pa["idx"]]
                p_first = packed_points[valid_spans[0][0]]
                head_m = haversine_meters(
                    float(p_head[0]), float(p_head[1]), float(p_first[0]), float(p_first[1])
                )
                if head_m > 300.0:
                    extra_edge_gap += head_m
                p_last = packed_points[valid_spans[-1][1]]
                p_tail = packed_points[pb["idx"]]
                tail_m = haversine_meters(
                    float(p_last[0]), float(p_last[1]), float(p_tail[0]), float(p_tail[1])
                )
                if tail_m > 300.0:
                    extra_edge_gap += tail_m
                cand = evaluate_spans(valid_spans, pa["idx"], pb["idx"])
                direct_ab_m = haversine_meters(from_lat, from_lon, to_lat, to_lon)
                if (
                    cand is not None
                    and extra_edge_gap <= max(250.0, cand["distance_m"] * 0.12)
                    and cand["distance_m"] <= max(2500.0, direct_ab_m * 3.5)
                ):
                    if best is None or cand["distance_m"] < best["distance_m"]:
                        best = cand

    return best


def find_cross_track_stitched_segment(
    parsed_a: list,
    parsed_b: list,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    max_rad_m: float = 160.0,
):
    """
    跨軌跡岔路自動銜接（2-hop）：
    當 A 與 B 分別位於兩組不同 GPX（例如勝光線與 710 林道線於岔路交會）時，
    自動尋找兩組軌跡的交會岔路 J，分別統計「A → J」與「J → B」實測數據再無縫銜接。
    """
    if not parsed_a or not parsed_b:
        return None

    direct_ab_m = haversine_meters(from_lat, from_lon, to_lat, to_lon)
    max_walk_m = max(12000.0, direct_ab_m * 3.0)

    def find_point_passes(packed: list, target_lat: float, target_lon: float, rad_m: float):
        lat_margin = rad_m / 80000.0
        lon_margin = rad_m / 70000.0
        passes = []
        active = None
        for i, pt in enumerate(packed):
            if not isinstance(pt, (list, tuple)) or len(pt) < 8:
                continue
            plat = float(pt[0])
            plon = float(pt[1])
            if abs(plat - target_lat) <= lat_margin and abs(plon - target_lon) <= lon_margin:
                d = haversine_meters(plat, plon, target_lat, target_lon)
                if d <= rad_m:
                    if active is None:
                        active = {"idx": i, "min_dist": d}
                    elif d < active["min_dist"]:
                        active["idx"] = i
                        active["min_dist"] = d
                    continue
            if active is not None:
                passes.append(active)
                active = None
        if active is not None:
            passes.append(active)
        return passes

    def extract_tight_first_local(packed, lat1, lon1, lat2, lon2):
        radii = []
        for r in (25.0, 45.0, 80.0, max_rad_m):
            if r <= max_rad_m and r not in radii:
                radii.append(r)
        for r in radii:
            seg = extract_segment_between_points(packed, lat1, lon1, lat2, lon2, r)
            if seg is not None:
                return seg
        return None

    # 1. 篩出確實經過 A 的軌跡與確實經過 B 的軌跡
    valid_a = []
    for row, packed in parsed_a:
        if not isinstance(packed, list) or len(packed) < 2:
            continue
        pa = find_point_passes(packed, from_lat, from_lon, max_rad_m)
        if pa:
            valid_a.append((row, packed, pa))

    valid_b = []
    for row, packed in parsed_b:
        if not isinstance(packed, list) or len(packed) < 2:
            continue
        pb = find_point_passes(packed, to_lat, to_lon, max_rad_m)
        if pb:
            valid_b.append((row, packed, pb))

    if not valid_a or not valid_b:
        return None

    # 2. 將 A 下游的連續軌跡點索引進 ~50m 空間網格
    cell_lat = 0.00045
    cell_lon = 0.00050
    grid = {}
    for _, packed, passes_a in valid_a:
        n_pts = len(packed)
        for pa in passes_a:
            start_idx = pa["idx"]
            cum_m = 0.0
            limit_idx = min(n_pts, start_idx + 450)
            for i in range(start_idx + 1, limit_idx):
                p_prev = packed[i - 1]
                p_curr = packed[i]
                if len(p_prev) < 8 or len(p_curr) < 8:
                    break
                step_m = haversine_meters(
                    float(p_prev[0]), float(p_prev[1]), float(p_curr[0]), float(p_curr[1])
                )
                if step_m > 400.0:
                    break
                cum_m += step_m
                if cum_m > max_walk_m:
                    break
                plat = float(p_curr[0])
                plon = float(p_curr[1])
                if (
                    haversine_meters(plat, plon, from_lat, from_lon) < 35.0
                    or haversine_meters(plat, plon, to_lat, to_lon) < 35.0
                ):
                    continue
                ck = (int(plat / cell_lat), int(plon / cell_lon))
                if ck not in grid:
                    grid[ck] = (plat, plon)

    if not grid:
        return None

    # 3. 掃描 B 上游的連續軌跡點，找出與 A 下游交會（<= 60m）的岔路候選點，依 ~150m 聚類去重
    cluster_lat = 0.00135
    cluster_lon = 0.00150
    junction_clusters = {}
    for _, packed, passes_b in valid_b:
        for pb in passes_b:
            end_idx = pb["idx"]
            cum_m = 0.0
            limit_idx = max(0, end_idx - 450)
            for i in range(end_idx - 1, limit_idx - 1, -1):
                p_next = packed[i + 1]
                p_curr = packed[i]
                if len(p_next) < 8 or len(p_curr) < 8:
                    break
                step_m = haversine_meters(
                    float(p_next[0]), float(p_next[1]), float(p_curr[0]), float(p_curr[1])
                )
                if step_m > 400.0:
                    break
                cum_m += step_m
                if cum_m > max_walk_m:
                    break
                plat = float(p_curr[0])
                plon = float(p_curr[1])
                if (
                    haversine_meters(plat, plon, from_lat, from_lon) < 35.0
                    or haversine_meters(plat, plon, to_lat, to_lon) < 35.0
                ):
                    continue
                cx = int(plat / cell_lat)
                cy = int(plon / cell_lon)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        hit = grid.get((cx + dx, cy + dy))
                        if not hit:
                            continue
                        gap_m = haversine_meters(plat, plon, hit[0], hit[1])
                        if gap_m <= 60.0:
                            j_lat = (plat + hit[0]) * 0.5
                            j_lon = (plon + hit[1]) * 0.5
                            heuristic = (
                                haversine_meters(from_lat, from_lon, j_lat, j_lon)
                                + haversine_meters(j_lat, j_lon, to_lat, to_lon)
                            )
                            cl_key = (int(j_lat / cluster_lat), int(j_lon / cluster_lon))
                            prev_best = junction_clusters.get(cl_key)
                            if prev_best is None or heuristic < prev_best[0]:
                                junction_clusters[cl_key] = (heuristic, j_lat, j_lon)

    if not junction_clusters:
        return None

    # 4. 針對最有希望的前 4 個不同岔路，分別用完整實測演算法計算 A→J 與 J→B
    candidates = sorted(junction_clusters.values(), key=lambda x: x[0])[:4]

    def summarize_leg(segs: list):
        mov_vals = sorted(s["moving_seconds"] / 60.0 for s in segs)
        dist_vals = sorted(s["distance_m"] for s in segs)
        asc_vals = sorted(float(s["ascent_m"]) for s in segs)
        desc_vals = sorted(float(s["descent_m"]) for s in segs)
        from_eles = sorted(float(s["from_ele_m"]) for s in segs if s.get("from_ele_m"))
        to_eles = sorted(float(s["to_ele_m"]) for s in segs if s.get("to_ele_m"))
        avg_pau = sum((s["paused_seconds"] / 60.0) for s in segs) / len(segs)
        med_dist = calc_percentile(dist_vals, 0.5)
        rep = min(segs, key=lambda s: abs(s["distance_m"] - med_dist))
        return {
            "count": len(segs),
            "med_mov": calc_percentile(mov_vals, 0.5),
            "p25_mov": calc_percentile(mov_vals, 0.25),
            "p75_mov": calc_percentile(mov_vals, 0.75),
            "min_mov": mov_vals[0],
            "max_mov": mov_vals[-1],
            "med_dist": med_dist,
            "med_asc": calc_percentile(asc_vals, 0.5),
            "med_desc": calc_percentile(desc_vals, 0.5),
            "from_ele": calc_percentile(from_eles, 0.5) if from_eles else None,
            "to_ele": calc_percentile(to_eles, 0.5) if to_eles else None,
            "avg_pau": avg_pau,
            "rep_coords": rep["slice_coords"],
        }

    best_stitched = None
    for _, j_lat, j_lon in candidates:
        leg1_segs = []
        for _, packed, _ in valid_a:
            s1 = extract_tight_first_local(packed, from_lat, from_lon, j_lat, j_lon)
            if s1 is not None:
                leg1_segs.append(s1)
        if not leg1_segs:
            continue

        leg2_segs = []
        for _, packed, _ in valid_b:
            s2 = extract_tight_first_local(packed, j_lat, j_lon, to_lat, to_lon)
            if s2 is not None:
                leg2_segs.append(s2)
        if not leg2_segs:
            continue

        sum1 = summarize_leg(leg1_segs)
        sum2 = summarize_leg(leg2_segs)
        total_dist_m = sum1["med_dist"] + sum2["med_dist"]
        if total_dist_m > max(4000.0, direct_ab_m * 4.0):
            continue

        if best_stitched is None or total_dist_m < best_stitched["total_dist_m"]:
            coords1 = sum1["rep_coords"] or []
            coords2 = sum2["rep_coords"] or []
            merged_coords = list(coords1) + (list(coords2)[1:] if len(coords2) > 1 else list(coords2))
            best_stitched = {
                "total_dist_m": total_dist_m,
                "sample_count": min(sum1["count"], sum2["count"]),
                "summary": {
                    "median_moving_mins": clean_num(sum1["med_mov"] + sum2["med_mov"]),
                    "p25_moving_mins": clean_num(sum1["p25_mov"] + sum2["p25_mov"]),
                    "p75_moving_mins": clean_num(sum1["p75_mov"] + sum2["p75_mov"]),
                    "min_moving_mins": clean_num(sum1["min_mov"] + sum2["min_mov"]),
                    "max_moving_mins": clean_num(sum1["max_mov"] + sum2["max_mov"]),
                    "median_distance_km": round(total_dist_m / 1000.0, 2),
                    "median_ascent_m": int(round(sum1["med_asc"] + sum2["med_asc"])),
                    "median_descent_m": int(round(sum1["med_desc"] + sum2["med_desc"])),
                    "from_ele_m": int(round(sum1["from_ele"])) if sum1["from_ele"] is not None else None,
                    "to_ele_m": int(round(sum2["to_ele"])) if sum2["to_ele"] is not None else None,
                    "avg_paused_mins": clean_num(sum1["avg_pau"] + sum2["avg_pau"]),
                },
                "representative_coords": merged_coords,
                "stitch_info": {
                    "junction_lat": round(j_lat, 5),
                    "junction_lon": round(j_lon, 5),
                    "leg1_samples": sum1["count"],
                    "leg2_samples": sum2["count"],
                    "leg1_mins": clean_num(sum1["med_mov"]),
                    "leg2_mins": clean_num(sum2["med_mov"]),
                },
            }

    return best_stitched


def filter_shortest_route_cluster(match_list: list) -> list:
    """過濾掉與最短直達路線距離相差過大的大繞路／O 型環線，避免少數繞路樣本拉偏中位數與代表路線。"""
    if len(match_list) <= 1:
        return list(match_list)
    min_dist = min(float(m["distance_m"]) for m in match_list)
    max_allowed = max(min_dist * 1.65, min_dist + 600.0)
    filtered = [m for m in match_list if float(m["distance_m"]) <= max_allowed]
    return filtered or list(match_list)


def estimate_forward_from_reverse_matches(rev_matches: list):
    """
    當 A → B 方向無直達實測（或僅有繞一大圈的 O 型環線），
    但 B → A 反方向有直達實測軌跡時，依該段真實距離、反向高低差（上／下坡互換）
    與該路段實際反向腳程倍率推估 A → B 預估行走時間。
    """
    filtered = filter_shortest_route_cluster(rev_matches)
    if not filtered:
        return None

    def alpine_effort_mins(dist_km: float, asc_m: float, desc_m: float) -> float:
        # 台灣高山重裝基準：平路 20 分/km（3 km/h）、爬升 +15 分/100m、下降 +4 分/100m
        return dist_km * 20.0 + (asc_m / 100.0) * 15.0 + (desc_m / 100.0) * 4.0

    est_mov_vals = []
    rev_mov_vals = []
    dist_vals = []
    fwd_asc_vals = []
    fwd_desc_vals = []
    from_ele_vals = []
    to_ele_vals = []

    for rm in filtered:
        d_m = float(rm["distance_m"])
        d_km = d_m / 1000.0
        rev_asc = max(0.0, float(rm["ascent_m"]))
        rev_desc = max(0.0, float(rm["descent_m"]))
        rev_mov_min = max(0.5, float(rm["moving_seconds"]) / 60.0)

        fwd_asc = rev_desc
        fwd_desc = rev_asc

        rev_theo = max(1.0, alpine_effort_mins(d_km, rev_asc, rev_desc))
        fwd_theo = max(1.0, alpine_effort_mins(d_km, fwd_asc, fwd_desc))
        # 以該路段反方向實測腳程校正地形難度（例如碎石陡坡會自然放大倍率）
        terrain_factor = min(1.8, max(0.65, rev_mov_min / rev_theo))
        est_fwd_min = max(1.0, fwd_theo * terrain_factor)

        est_mov_vals.append(est_fwd_min)
        rev_mov_vals.append(rev_mov_min)
        dist_vals.append(d_m)
        fwd_asc_vals.append(fwd_asc)
        fwd_desc_vals.append(fwd_desc)
        # 反向軌跡的終點是 A（from），起點是 B（to）
        if rm.get("to_ele_m"):
            from_ele_vals.append(float(rm["to_ele_m"]))
        if rm.get("from_ele_m"):
            to_ele_vals.append(float(rm["from_ele_m"]))

    est_mov_vals.sort()
    rev_mov_vals.sort()
    dist_vals.sort()
    fwd_asc_vals.sort()
    fwd_desc_vals.sort()
    from_ele_vals.sort()
    to_ele_vals.sort()

    med_dist = calc_percentile(dist_vals, 0.5)
    rep_rev = min(filtered, key=lambda m: abs(float(m["distance_m"]) - med_dist))
    rep_coords = list(reversed(rep_rev.get("slice_coords") or []))

    return {
        "sample_count": len(filtered),
        "summary": {
            "median_moving_mins": clean_num(calc_percentile(est_mov_vals, 0.5)),
            "p25_moving_mins": clean_num(calc_percentile(est_mov_vals, 0.25)),
            "p75_moving_mins": clean_num(calc_percentile(est_mov_vals, 0.75)),
            "min_moving_mins": clean_num(est_mov_vals[0]),
            "max_moving_mins": clean_num(est_mov_vals[-1]),
            "median_distance_km": round(med_dist / 1000.0, 2),
            "median_ascent_m": int(round(calc_percentile(fwd_asc_vals, 0.5))),
            "median_descent_m": int(round(calc_percentile(fwd_desc_vals, 0.5))),
            "from_ele_m": int(round(calc_percentile(from_ele_vals, 0.5))) if from_ele_vals else None,
            "to_ele_m": int(round(calc_percentile(to_ele_vals, 0.5))) if to_ele_vals else None,
            "avg_paused_mins": 0,
        },
        "representative_coords": rep_coords,
        "reverse_estimate_info": {
            "reverse_samples": len(filtered),
            "reverse_median_mins": clean_num(calc_percentile(rev_mov_vals, 0.5)),
        },
    }


def compute_topo_stats(items: list):
    if not isinstance(items, list):
        return 0, 0, 0
    heights = []
    wf_count = 0
    prev_was_traverse = False
    for item in items:
        if isinstance(item, dict) and item.get("type") == "waterfall" and not item.get("hidden"):
            try:
                h = max(0.0, float(item.get("height") or 0))
            except (TypeError, ValueError):
                h = 0.0
            is_bypass = item.get("shape") == "bypass"
            # 若該瀑布全部垂降路線皆有設定岸別中繼站，則單段最長高度取最大分段；若任一岸直下則維持總高
            pitch_h = h
            if not is_bypass and h > 0 and isinstance(item.get("anchors"), list):
                rappel_anchors = [
                    a
                    for a in item["anchors"]
                    if isinstance(a, dict) and a.get("category") not in ("walk", "none")
                ]
                if rappel_anchors and all(
                    isinstance(a.get("relays"), list) and len(a["relays"]) > 0
                    for a in rappel_anchors
                ):
                    max_seg = 0.0
                    for a in rappel_anchors:
                        used = 0.0
                        for r in a["relays"]:
                            if isinstance(r, dict):
                                try:
                                    seg = max(0.0, float(r.get("dropM") or 0))
                                except (TypeError, ValueError):
                                    seg = 0.0
                                max_seg = max(max_seg, seg)
                                used += seg
                        max_seg = max(max_seg, max(0.0, h - used))
                    if max_seg > 0:
                        pitch_h = max_seg
            heights.append(pitch_h)
            tech_tags = item.get("techTags") if isinstance(item.get("techTags"), list) else []
            is_relay = not is_bypass and "中繼站" in tech_tags
            is_traverse = not is_bypass and ("橫移" in tech_tags or item.get("shape") == "traverse")
            if is_relay:
                if wf_count == 0:
                    wf_count = 1
                prev_was_traverse = False
            elif is_traverse:
                if not prev_was_traverse or wf_count == 0:
                    wf_count += 1
                prev_was_traverse = True
            elif is_bypass:
                wf_count += 1
                prev_was_traverse = False
            else:
                if not prev_was_traverse or wf_count == 0:
                    wf_count += 1
                prev_was_traverse = False
    max_drop = clean_num(max(heights)) if heights else 0
    suggested_rope = clean_num(max_drop * 3)
    return wf_count, max_drop, suggested_rope


def compute_sunriver_stats(days: list):
    if not isinstance(days, list):
        return 0, 0, 0, []
    total_sunriver = 0
    total_walking = 0
    centuples = []
    seen_peaks = set()

    for day in days:
        if not isinstance(day, dict):
            continue
        ratios = day.get("ratios") if isinstance(day.get("ratios"), list) else []
        ratio_lookup = {}
        fallback_ratio = 1.0
        for idx, rt in enumerate(ratios):
            if not isinstance(rt, dict):
                continue
            try:
                val = float(rt.get("value") or 0)
            except (TypeError, ValueError):
                val = 0.0
            safe_val = val if val > 0 else 1.0
            if idx == 0:
                fallback_ratio = safe_val
            rt_id = rt.get("id")
            if rt_id:
                ratio_lookup[rt_id] = safe_val

        rows = day.get("rows") if isinstance(day.get("rows"), list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get("type") == "trail":
                try:
                    sr = max(0.0, float(row.get("sunriverTime") or 0))
                except (TypeError, ValueError):
                    sr = 0.0
                mult = ratio_lookup.get(row.get("ratioId"), fallback_ratio)
                total_sunriver += int(round(sr))
                total_walking += int(round(sr * mult))
            if row.get("centuple") and isinstance(row.get("name"), str):
                peak = row["name"].strip()
                if peak and peak not in seen_peaks:
                    seen_peaks.add(peak)
                    centuples.append(peak)

    return len(days), total_sunriver, total_walking, centuples


def get_client_ip(request) -> str:
    for header in ("cf-connecting-ip", "true-client-ip", "x-forwarded-for", "x-real-ip"):
        val = request.headers.get(header)
        if val:
            return str(val).split(",")[0].strip()[:64]
    return "127.0.0.1"


def get_client_location(request) -> str:
    parts = []
    country = request.headers.get("cf-ipcountry")
    cf = getattr(request, "cf", None)
    if not is_nullish(cf):
        try:
            cf_country = getattr(cf, "country", None)
            cf_city = getattr(cf, "city", None)
            if cf_country and not country:
                country = str(cf_country)
            if cf_city:
                parts.append(str(cf_city))
        except Exception:
            pass
    if country and str(country) not in ("XX", "T1"):
        parts.insert(0, str(country))
    return " / ".join(parts) if parts else "本機/未知"


def get_user_agent(request) -> str:
    ua = request.headers.get("user-agent") or ""
    return str(ua).strip()[:300]


async def pbkdf2_sha256_hex(password: str, salt: bytes, iterations: int) -> str:
    pw_u8 = Uint8Array.new(to_js(list(password.encode("utf-8"))))
    salt_u8 = Uint8Array.new(to_js(list(salt)))
    key_material = await crypto.subtle.importKey(
        "raw",
        pw_u8,
        to_js_obj({"name": "PBKDF2"}),
        False,
        to_js(["deriveBits"]),
    )
    bits = await crypto.subtle.deriveBits(
        to_js_obj(
            {
                "name": "PBKDF2",
                "salt": salt_u8,
                "iterations": iterations,
                "hash": "SHA-256",
            }
        ),
        key_material,
        256,
    )
    return bytes(Uint8Array.new(bits).to_py()).hex()


async def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk_hex = await pbkdf2_sha256_hex(password, salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk_hex}"


async def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_str, salt_hex, expected_hex = stored_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk_hex = await pbkdf2_sha256_hex(
            password, bytes.fromhex(salt_hex), int(iters_str)
        )
        return hmac.compare_digest(dk_hex, expected_hex)
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def get_cookie(request, name: str):
    cookie_header = request.headers.get("cookie") or ""
    for part in str(cookie_header).split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() == name:
                return v.strip()
    return None


def build_cookie(value: str, max_age, is_https: bool) -> str:
    parts = [
        f"{SESSION_COOKIE_NAME}={value}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
    ]
    if max_age is not None:
        parts.append(f"Max-Age={max_age}")
        if max_age <= 0:
            parts.append("Expires=Thu, 01 Jan 1970 00:00:00 GMT")
        else:
            exp_dt = datetime.now(timezone.utc) + timedelta(seconds=int(max_age))
            parts.append(f"Expires={exp_dt.strftime('%a, %d %b %Y %H:%M:%S GMT')}")
    if is_https:
        parts.append("Secure")
    return "; ".join(parts)


async def read_json_body(request):
    try:
        raw = await request.text()
        data = json.loads(raw) if raw else {}
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def avatar_url_from_key(key: str) -> str:
    cleaned = str(key or "").strip()
    if cleaned.startswith("avatars/") and ".." not in cleaned:
        return f"/api/profile/avatar/{cleaned}"
    return ""


def build_profile_dict(row) -> dict:
    data = row if isinstance(row, dict) else {}
    out = {}
    for field_key, _, _ in PROFILE_FIELD_SPECS:
        out[field_key] = str(data.get(field_key) or "")
    out["avatar_url"] = avatar_url_from_key(data.get("avatar_r2_key") or "")
    out["updated_at"] = str(data.get("profile_updated_at") or data.get("updated_at") or "")
    return out


TW_TZ = timezone(timedelta(hours=8))
_EXT_CACHE = {}

CWA_COUNTY_FORECAST_IDS = {
    "宜蘭縣": ("F-D0047-001", "F-D0047-003"),
    "桃園市": ("F-D0047-005", "F-D0047-007"),
    "新竹縣": ("F-D0047-009", "F-D0047-011"),
    "苗栗縣": ("F-D0047-013", "F-D0047-015"),
    "彰化縣": ("F-D0047-017", "F-D0047-019"),
    "南投縣": ("F-D0047-021", "F-D0047-023"),
    "雲林縣": ("F-D0047-025", "F-D0047-027"),
    "嘉義縣": ("F-D0047-029", "F-D0047-031"),
    "屏東縣": ("F-D0047-033", "F-D0047-035"),
    "臺東縣": ("F-D0047-037", "F-D0047-039"),
    "花蓮縣": ("F-D0047-041", "F-D0047-043"),
    "澎湖縣": ("F-D0047-045", "F-D0047-047"),
    "基隆市": ("F-D0047-049", "F-D0047-051"),
    "新竹市": ("F-D0047-053", "F-D0047-055"),
    "嘉義市": ("F-D0047-057", "F-D0047-059"),
    "臺北市": ("F-D0047-061", "F-D0047-063"),
    "高雄市": ("F-D0047-065", "F-D0047-067"),
    "新北市": ("F-D0047-069", "F-D0047-071"),
    "臺中市": ("F-D0047-073", "F-D0047-075"),
    "臺南市": ("F-D0047-077", "F-D0047-079"),
    "連江縣": ("F-D0047-081", "F-D0047-083"),
    "金門縣": ("F-D0047-085", "F-D0047-087"),
}


def normalize_tw_county(name: str) -> str:
    return str(name or "").strip().replace("台", "臺")


async def fetch_json_cached(url: str, cache_key: str, ttl_sec: int = 300, headers: dict = None):
    now = time.time()
    cached = _EXT_CACHE.get(cache_key)
    if cached and (now - cached[0]) < ttl_sec:
        return cached[1], None

    try:
        opts = {"method": "GET"}
        if headers:
            opts["headers"] = headers
        resp = await js_fetch(url, to_js_obj(opts))
        status = int(getattr(resp, "status", 0))
        if status < 200 or status >= 300:
            return None, f"上游回應 HTTP {status}"
        raw_text = str(await resp.text())
        data = json.loads(raw_text)
        _EXT_CACHE[cache_key] = (now, data)
        if len(_EXT_CACHE) > 90:
            oldest_key = min(_EXT_CACHE, key=lambda k: _EXT_CACHE[k][0])
            _EXT_CACHE.pop(oldest_key, None)
        return data, None
    except Exception as exc:
        return None, str(exc)


def extract_cwa_image_meta(obj) -> dict:
    """從 CWA fileapi JSON 中遞迴擷取圖片 URL、發布時間與描述"""
    found_url = ""
    found_time = ""
    found_desc = ""

    def walk(node):
        nonlocal found_url, found_time, found_desc
        if isinstance(node, dict):
            for k, v in node.items():
                lk = k.lower()
                if not found_url and lk in ("uri", "producturl", "resourceurl") and isinstance(v, str):
                    if v.startswith("http://") or v.startswith("https://"):
                        found_url = v
                if not found_time and lk in ("datetime", "issuetime", "datatime", "obstime", "sent") and isinstance(v, str) and len(v) >= 10:
                    found_time = v
                if not found_desc and lk in ("resourcedesc", "datasetdescription") and isinstance(v, str) and v.strip():
                    found_desc = v.strip()
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    walk(item)

    walk(obj)
    return {
        "url": found_url,
        "issued_at": found_time,
        "description": found_desc,
    }


def build_direct_rainfall_items() -> list:
    """產生中央氣象署直連雨量圖（半點更新 QZJ8 與整點更新多日累積 QZK8~QZN8）"""
    now_tw = datetime.now(TW_TZ)
    # 預留約 18 分鐘發圖延遲，並附前一時段作為備援 URL
    ref_30 = now_tw - timedelta(minutes=18)
    slot_min = 30 if ref_30.minute >= 30 else 0
    latest_30 = ref_30.replace(minute=slot_min, second=0, microsecond=0)
    prev_30 = latest_30 - timedelta(minutes=30)

    latest_hr = (now_tw - timedelta(minutes=18)).replace(minute=0, second=0, microsecond=0)
    prev_hr = latest_hr - timedelta(hours=1)

    today_00 = now_tw.replace(hour=0, minute=0, second=0, microsecond=0)
    yest_00 = today_00 - timedelta(days=1)

    def fmt_slot(dt_obj):
        return dt_obj.strftime("%Y-%m-%d_%H%M")

    def fmt_md(dt_obj):
        return dt_obj.strftime("%m/%d")

    items = [
        {
            "key": "rain_today",
            "title": f"今日累積（截至 {latest_30.strftime('%H:%M')}）",
            "short_title": "今日雨量",
            "url": f"https://www.cwa.gov.tw/Data/rainfall/{fmt_slot(latest_30)}.QZJ8.jpg",
            "fallback_url": f"https://www.cwa.gov.tw/Data/rainfall/{fmt_slot(prev_30)}.QZJ8.jpg",
            "issued_at": latest_30.strftime("%Y-%m-%d %H:%M"),
        },
        {
            "key": "rain_yesterday",
            "title": f"昨日雨量（{fmt_md(now_tw - timedelta(days=1))}）",
            "short_title": "昨日",
            "url": f"https://www.cwa.gov.tw/Data/rainfall/{fmt_slot(today_00)}.QZJ8.jpg",
            "fallback_url": f"https://www.cwa.gov.tw/Data/rainfall/{(today_00 - timedelta(minutes=30)).strftime('%Y-%m-%d_%H%M')}.QZJ8.jpg",
            "issued_at": (now_tw - timedelta(days=1)).strftime("%Y-%m-%d"),
        },
        {
            "key": "rain_day_before",
            "title": f"前日雨量（{fmt_md(now_tw - timedelta(days=2))}）",
            "short_title": "前日",
            "url": f"https://www.cwa.gov.tw/Data/rainfall/{fmt_slot(yest_00)}.QZJ8.jpg",
            "fallback_url": f"https://www.cwa.gov.tw/Data/rainfall/{(yest_00 - timedelta(minutes=30)).strftime('%Y-%m-%d_%H%M')}.QZJ8.jpg",
            "issued_at": (now_tw - timedelta(days=2)).strftime("%Y-%m-%d"),
        },
    ]

    cum_specs = [
        ("QZK8", 1, "近 2 日累積"),
        ("QZL8", 2, "近 3 日累積"),
        ("QZM8", 3, "近 4 日累積"),
        ("QZN8", 4, "近 5 日累積"),
    ]
    for code, days_back, label in cum_specs:
        start_md = fmt_md(now_tw - timedelta(days=days_back))
        items.append(
            {
                "key": f"rain_{code.lower()}",
                "title": f"{label}（{start_md} 起）",
                "short_title": label,
                "url": f"https://www.cwa.gov.tw/Data/rainfall/{fmt_slot(latest_hr)}.{code}.jpg",
                "fallback_url": f"https://www.cwa.gov.tw/Data/rainfall/{fmt_slot(prev_hr)}.{code}.jpg",
                "issued_at": latest_hr.strftime("%Y-%m-%d %H:%M"),
            }
        )
    return items


def parse_cwa_alerts(data) -> list:
    """解析 CWA W-C0033-001 各縣市天氣特報（相容 REST datastore 結構）"""
    if not isinstance(data, dict):
        return []
    records = data.get("records") if isinstance(data.get("records"), dict) else {}
    locations = records.get("location") if isinstance(records.get("location"), list) else []

    grouped = {}
    for loc in locations:
        if not isinstance(loc, dict):
            continue
        county = str(loc.get("locationName") or "").strip()
        hc = loc.get("hazardConditions") if isinstance(loc.get("hazardConditions"), dict) else {}
        hazards = hc.get("hazards") if isinstance(hc.get("hazards"), list) else []
        for hz in hazards:
            if not isinstance(hz, dict):
                continue
            info = hz.get("info") if isinstance(hz.get("info"), dict) else {}
            valid = hz.get("validTime") if isinstance(hz.get("validTime"), dict) else {}
            phenomena = str(info.get("phenomena") or "").strip()
            significance = str(info.get("significance") or "").strip()
            if not phenomena and not significance:
                continue
            start_t = str(valid.get("startTime") or "").strip()
            end_t = str(valid.get("endTime") or "").strip()
            title = f"{phenomena}{significance}" if significance and significance not in phenomena else (phenomena or significance)
            gkey = (title, start_t, end_t)
            if gkey not in grouped:
                grouped[gkey] = {
                    "title": title,
                    "phenomena": phenomena,
                    "significance": significance,
                    "start_time": start_t,
                    "end_time": end_t,
                    "counties": [],
                }
            if county and county not in grouped[gkey]["counties"]:
                grouped[gkey]["counties"].append(county)

    out = list(grouped.values())
    out.sort(key=lambda a: (0 if ("豪雨" in a["title"] or "颱風" in a["title"]) else 1, a["title"]))
    return out


def clean_cwa_num(val):
    if val is None or val == "":
        return None
    s = str(val).strip()
    if s in ("-99", "-99.0", "-999", "-999.0", "-998", "-998.0", "T", "X", ""):
        return None
    try:
        n = float(s)
        if not math.isfinite(n) or n <= -90.0:
            return None
        return n
    except (TypeError, ValueError):
        return None


def parse_cwa_township_forecast(data, target_lat: float, target_lon: float, target_town: str, is_weekly: bool = False):
    """從單一縣市 F-D0047 JSON 中找出最鄰近鄉鎮並整理逐時／逐日預報"""
    if not isinstance(data, dict):
        return None
    records = data.get("records") if isinstance(data.get("records"), dict) else {}
    locs_root = records.get("Locations") or records.get("locations") or []
    if not isinstance(locs_root, list) or not locs_root:
        return None
    group = locs_root[0] if isinstance(locs_root[0], dict) else {}
    county_name = str(group.get("LocationsName") or group.get("locationsName") or "").strip()
    loc_list = group.get("Location") or group.get("location") or []
    if not isinstance(loc_list, list) or not loc_list:
        return None

    picked = None
    if target_town:
        for loc in loc_list:
            lname = str(loc.get("LocationName") or loc.get("locationName") or "").strip()
            if lname == target_town:
                picked = loc
                break
    if picked is None:
        best_dist = 1e12
        for loc in loc_list:
            lt = parse_finite_float(loc.get("Latitude") or loc.get("latitude"))
            ln = parse_finite_float(loc.get("Longitude") or loc.get("longitude"))
            if lt is None or ln is None:
                continue
            d = haversine_meters(target_lat, target_lon, lt, ln)
            if d < best_dist:
                best_dist = d
                picked = loc
    if picked is None:
        picked = loc_list[0]

    town_name = str(picked.get("LocationName") or picked.get("locationName") or "").strip()
    town_lat = parse_finite_float(picked.get("Latitude") or picked.get("latitude"))
    town_lon = parse_finite_float(picked.get("Longitude") or picked.get("longitude"))
    elements = picked.get("WeatherElement") or picked.get("weatherElement") or []

    # 依元件名稱建立時間查表（相容新版中文 ElementName 與舊版英文 elementName）
    el_map = {}
    for el in elements:
        if not isinstance(el, dict):
            continue
        ename = str(el.get("ElementName") or el.get("elementName") or "").strip()
        times = el.get("Time") or el.get("time") or []
        el_map[ename] = times

    def extract_val(time_entry, preferred_keys=None):
        evs = time_entry.get("ElementValue") or time_entry.get("elementValue") or []
        if isinstance(evs, dict):
            evs = [evs]
        if isinstance(evs, list) and evs:
            first = evs[0]
            if isinstance(first, dict):
                prefs = preferred_keys or (
                    "Weather",
                    "Temperature",
                    "MaxTemperature",
                    "MinTemperature",
                    "ApparentTemperature",
                    "DewPoint",
                    "ProbabilityOfPrecipitation",
                    "WindSpeed",
                    "BeaufortScale",
                    "WindDirection",
                    "RelativeHumidity",
                    "UVIndex",
                    "WeatherDescription",
                    "value",
                )
                for pref in prefs:
                    if pref in first and first[pref] not in (None, ""):
                        return str(first[pref]).strip()
                if not preferred_keys:
                    for v in first.values():
                        if v not in (None, ""):
                            return str(v).strip()
        return ""

    def get_series(*names):
        for n in names:
            if n in el_map and isinstance(el_map[n], list) and el_map[n]:
                return el_map[n]
        return []

    def slot_time_key(t_item):
        return str(
            t_item.get("StartTime")
            or t_item.get("startTime")
            or t_item.get("DataTime")
            or t_item.get("dataTime")
            or ""
        ).strip()

    wx_list = get_series("天氣現象", "Wx")
    pop_list = get_series("3小時降雨機率", "12小時降雨機率", "PoP6h", "PoP12h", "PoP")
    temp_list = get_series("溫度", "平均溫度", "T")
    max_t_list = get_series("最高溫度", "MaxT")
    min_t_list = get_series("最低溫度", "MinT")
    app_t_list = get_series("體感溫度", "最高體感溫度", "AT")
    dew_list = get_series("露點溫度", "平均露點溫度", "Td")
    rh_list = get_series("相對濕度", "平均相對濕度", "RH")
    wind_list = get_series("風速", "WS")
    wdir_list = get_series("風向", "WD")
    uv_list = get_series("紫外線指數", "UVI")

    def build_lookup(series, preferred_keys=None):
        out = []
        for t in series:
            st = slot_time_key(t)
            et = str(t.get("EndTime") or t.get("endTime") or st).strip()
            out.append((st, et, extract_val(t, preferred_keys)))
        return out

    pop_lu = build_lookup(pop_list, ("ProbabilityOfPrecipitation", "value"))
    temp_lu = build_lookup(temp_list, ("Temperature", "value"))
    max_lu = build_lookup(max_t_list, ("MaxTemperature", "value"))
    min_lu = build_lookup(min_t_list, ("MinTemperature", "value"))
    app_lu = build_lookup(app_t_list, ("ApparentTemperature", "MaxApparentTemperature", "value"))
    dew_lu = build_lookup(dew_list, ("DewPoint", "value"))
    rh_lu = build_lookup(rh_list, ("RelativeHumidity", "value"))
    wind_lu = build_lookup(wind_list, ("WindSpeed", "value"))
    bf_lu = build_lookup(wind_list, ("BeaufortScale",))
    wdir_lu = build_lookup(wdir_list, ("WindDirection", "value"))
    uv_lu = build_lookup(uv_list, ("UVIndex", "value"))

    def match_at(lu, start_iso):
        if not lu or not start_iso:
            return ""
        for st, et, val in lu:
            if st == start_iso or (et and st <= start_iso < et):
                return val
        for st, _, val in lu:
            if st[:13] == start_iso[:13]:
                return val
        return ""

    slots = []
    base_series = wx_list or temp_list
    limit = 14 if is_weekly else 24
    for t in base_series[:limit]:
        st = slot_time_key(t)
        et = str(t.get("EndTime") or t.get("endTime") or "").strip()
        wx = extract_val(t, ("Weather", "value")) if base_series is wx_list else ""
        pop = match_at(pop_lu, st)
        if pop in ("-", " ", ""):
            pop = ""
        slots.append(
            {
                "start_time": st,
                "end_time": et,
                "weather": wx,
                "temp": match_at(temp_lu, st),
                "max_temp": match_at(max_lu, st),
                "min_temp": match_at(min_lu, st),
                "apparent_temp": match_at(app_lu, st),
                "dew_point": match_at(dew_lu, st),
                "humidity": match_at(rh_lu, st),
                "pop": pop,
                "wind": match_at(wind_lu, st),
                "beaufort": match_at(bf_lu, st),
                "wind_dir": match_at(wdir_lu, st),
                "uv_index": match_at(uv_lu, st),
            }
        )

    return {
        "county": county_name,
        "town": town_name,
        "town_lat": round(town_lat, 5) if town_lat is not None else None,
        "town_lon": round(town_lon, 5) if town_lon is not None else None,
        "slots": slots,
    }


def attach_open_meteo_precip_to_forecast(forecast_obj, om_data, default_hours: int = 3):
    """將 Open-Meteo 逐時預報降雨量（mm）加總並對應寫入鄉鎮預報各時段"""
    if not isinstance(forecast_obj, dict) or not isinstance(om_data, dict):
        return
    slots = forecast_obj.get("slots")
    if not isinstance(slots, list) or not slots:
        return

    hourly = om_data.get("hourly") if isinstance(om_data.get("hourly"), dict) else {}
    times = hourly.get("time") or []
    precips = hourly.get("precipitation") or []
    if not isinstance(times, list) or not isinstance(precips, list) or not times:
        return

    precip_by_hour = {}
    for idx, t_str in enumerate(times):
        if idx >= len(precips):
            break
        val = parse_finite_float(precips[idx])
        if val is not None and val >= 0:
            precip_by_hour[str(t_str)[:13]] = val  # "YYYY-MM-DDTHH"

    if not precip_by_hour:
        return

    def parse_local_hour(iso_str):
        s = str(iso_str or "").strip().replace(" ", "T")
        if len(s) < 13:
            return None
        try:
            return datetime.strptime(s[:13], "%Y-%m-%dT%H")
        except Exception:
            return None

    for sl in slots:
        if not isinstance(sl, dict):
            continue
        dt_start = parse_local_hour(sl.get("start_time"))
        if dt_start is None:
            continue
        dt_end = parse_local_hour(sl.get("end_time"))
        if dt_end is None or dt_end <= dt_start:
            dt_end = dt_start + timedelta(hours=default_hours)
        span_hours = min(24, max(1, int((dt_end - dt_start).total_seconds() // 3600)))

        total_mm = 0.0
        matched = 0
        for h in range(span_hours):
            key = (dt_start + timedelta(hours=h)).strftime("%Y-%m-%dT%H")
            if key in precip_by_hour:
                total_mm += precip_by_hour[key]
                matched += 1
        if matched > 0:
            sl["precip_mm"] = round(total_mm, 1)


def extract_open_meteo_precip_maps(om_data) -> tuple:
    """從 Open-Meteo 回傳提取逐時雨量 map（YYYY-MM-DDTHH -> mm）與每日累積雨量清單"""
    if not isinstance(om_data, dict):
        return {}, []
    hourly = om_data.get("hourly") if isinstance(om_data.get("hourly"), dict) else {}
    times = hourly.get("time") or []
    precips = hourly.get("precipitation") or []
    if not isinstance(times, list) or not isinstance(precips, list) or not times:
        return {}, []

    hourly_map = {}
    daily_totals = {}
    daily_order = []
    for idx, t_str in enumerate(times):
        if idx >= len(precips):
            break
        val = parse_finite_float(precips[idx])
        if val is None or val < 0:
            continue
        ts = str(t_str)
        h_key = ts[:13]
        d_key = ts[:10]
        hourly_map[h_key] = round(val, 2)
        if d_key not in daily_totals:
            daily_totals[d_key] = 0.0
            daily_order.append(d_key)
        daily_totals[d_key] += val

    daily_list = [
        {"date": d, "mm": round(daily_totals[d], 1)}
        for d in daily_order[:7]
    ]
    return hourly_map, daily_list


def extract_open_meteo_snow_maps(om_data) -> tuple:
    """從 Open-Meteo 回傳提取逐時降雪量 map（YYYY-MM-DDTHH -> cm）、每日累積降雪清單與最大積雪深度（cm）"""
    if not isinstance(om_data, dict):
        return {}, [], None
    hourly = om_data.get("hourly") if isinstance(om_data.get("hourly"), dict) else {}
    times = hourly.get("time") or []
    snows = hourly.get("snowfall") or []
    depths = hourly.get("snow_depth") or []
    if not isinstance(times, list) or not times:
        return {}, [], None

    hourly_map = {}
    daily_totals = {}
    daily_order = []
    max_depth_cm = None

    for idx, t_str in enumerate(times):
        ts = str(t_str)
        h_key = ts[:13]
        d_key = ts[:10]
        if isinstance(snows, list) and idx < len(snows):
            s_val = parse_finite_float(snows[idx])
            if s_val is not None and s_val >= 0:
                hourly_map[h_key] = round(s_val, 2)
                if d_key not in daily_totals:
                    daily_totals[d_key] = 0.0
                    daily_order.append(d_key)
                daily_totals[d_key] += s_val
        if isinstance(depths, list) and idx < len(depths):
            d_val = parse_finite_float(depths[idx])
            if d_val is not None and d_val >= 0:
                cm_val = round(d_val * 100.0, 1)
                if max_depth_cm is None or cm_val > max_depth_cm:
                    max_depth_cm = cm_val

    daily_list = [
        {"date": d, "cm": round(daily_totals[d], 1)}
        for d in daily_order[:7]
    ]
    return hourly_map, daily_list, max_depth_cm


def parse_open_meteo_cloud_profile(data) -> list:
    """解析 Open-Meteo 0~4,200m 五個登山常用等壓面（925/850/800/700/600 hPa）濕度、風速與氣溫"""
    if not isinstance(data, dict):
        return []
    hourly = data.get("hourly") if isinstance(data.get("hourly"), dict) else {}
    times = hourly.get("time") or []
    if not isinstance(times, list) or not times:
        return []

    c_low = hourly.get("cloud_cover_low") or []
    c_mid = hourly.get("cloud_cover_mid") or []
    freeze = hourly.get("freezing_level_height") or []
    t2m = hourly.get("temperature_2m") or []
    td2m = hourly.get("dew_point_2m") or []
    snows = hourly.get("snowfall") or []
    precips = hourly.get("precipitation") or []

    level_keys = ("925hPa", "850hPa", "800hPa", "700hPa", "600hPa")
    rh_map = {k: hourly.get(f"relative_humidity_{k}") or [] for k in level_keys}
    ws_map = {k: hourly.get(f"wind_speed_{k}") or [] for k in level_keys}
    tp_map = {k: hourly.get(f"temperature_{k}") or [] for k in level_keys}

    def at(arr, idx):
        if isinstance(arr, list) and idx < len(arr) and arr[idx] is not None:
            try:
                v = float(arr[idx])
                return v if math.isfinite(v) else None
            except (TypeError, ValueError):
                return None
        return None

    now_iso = datetime.now(TW_TZ).strftime("%Y-%m-%dT%H:00")
    start_idx = 0
    for idx, ts in enumerate(times):
        if str(ts) >= now_iso:
            start_idx = idx
            break

    level_alt_m = [
        ("925hPa", 750.0),
        ("850hPa", 1500.0),
        ("800hPa", 2000.0),
        ("700hPa", 3000.0),
        ("600hPa", 4200.0),
    ]

    slots = []
    for i in range(start_idx, len(times), 3):
        if len(slots) >= 56:
            break
        t_val = at(t2m, i)
        td_val = at(td2m, i)
        lcl_agl = None
        if t_val is not None and td_val is not None:
            lcl_agl = max(0, int(round(125.0 * max(0.0, t_val - td_val))))

        levels = {}
        for k in level_keys:
            rh_v = at(rh_map[k], i)
            ws_v = at(ws_map[k], i)
            tp_v = at(tp_map[k], i)
            levels[k] = {
                "rh": int(round(rh_v)) if rh_v is not None else None,
                "wind_kmh": round(ws_v, 1) if ws_v is not None else None,
                "wind_ms": round(ws_v / 3.6, 1) if ws_v is not None else None,
                "temp": round(tp_v, 1) if tp_v is not None else None,
            }

        # 部分模式（如 ECMWF IFS 0.25°）不直接輸出 800hPa，若 850 與 700 皆有值則線性內插補齊
        lv850 = levels["850hPa"]
        lv800 = levels["800hPa"]
        lv700 = levels["700hPa"]
        if lv800["rh"] is None and lv850["rh"] is not None and lv700["rh"] is not None:
            lv800["rh"] = int(round((lv850["rh"] * 2.0 + lv700["rh"]) / 3.0))
        if lv800["wind_ms"] is None and lv850["wind_ms"] is not None and lv700["wind_ms"] is not None:
            w_ms = round((lv850["wind_ms"] * 2.0 + lv700["wind_ms"]) / 3.0, 1)
            lv800["wind_ms"] = w_ms
            lv800["wind_kmh"] = round(w_ms * 3.6, 1)
        if lv800["temp"] is None and lv850["temp"] is not None and lv700["temp"] is not None:
            lv800["temp"] = round((lv850["temp"] * 2.0 + lv700["temp"]) / 3.0, 1)

        fz = at(freeze, i)
        if fz is None:
            # 若該模式未直接回傳 freezing_level_height，由各高度層氣溫內插推估 0°C 線
            valid_pts = [
                (alt, levels[k]["temp"])
                for k, alt in level_alt_m
                if levels[k]["temp"] is not None
            ]
            for p_idx in range(len(valid_pts) - 1):
                a1, t1 = valid_pts[p_idx]
                a2, t2 = valid_pts[p_idx + 1]
                if t1 >= 0.0 >= t2 and t1 != t2:
                    fz = a1 + (t1 / (t1 - t2)) * (a2 - a1)
                    break
            if fz is None and valid_pts and valid_pts[-1][1] > 0.0:
                fz = valid_pts[-1][0] + (valid_pts[-1][1] / 6.0) * 1000.0

        snow_sum = 0.0
        has_snow = False
        precip_sum = 0.0
        has_precip = False
        for j in range(i, min(i + 3, len(times))):
            sv = at(snows, j)
            if sv is not None and sv >= 0.0:
                snow_sum += sv
                has_snow = True
            pv = at(precips, j)
            if pv is not None and pv >= 0.0:
                precip_sum += pv
                has_precip = True

        slots.append(
            {
                "time": str(times[i]),
                "low": int(round(at(c_low, i))) if at(c_low, i) is not None else None,
                "mid": int(round(at(c_mid, i))) if at(c_mid, i) is not None else None,
                "freezing_m": int(round(fz)) if fz is not None else None,
                "lcl_agl_m": lcl_agl,
                "snowfall_cm": round(snow_sum, 2) if has_snow else None,
                "precip_mm": round(precip_sum, 1) if has_precip else None,
                "levels": levels,
            }
        )
    return slots


def interpolate_upper_temp_at_ele(levels: dict, ele_m: float):
    """依 925/850/800/700/600 hPa 高空氣溫線性內插目標海拔氣溫（°C）"""
    if not isinstance(levels, dict):
        return None
    pts = []
    for k, alt in (
        ("925hPa", 750.0),
        ("850hPa", 1500.0),
        ("800hPa", 2000.0),
        ("700hPa", 3000.0),
        ("600hPa", 4200.0),
    ):
        lv = levels.get(k)
        if isinstance(lv, dict) and lv.get("temp") is not None:
            pts.append((alt, float(lv["temp"])))
    if not pts:
        return None
    if ele_m <= pts[0][0]:
        return round(pts[0][1] + (pts[0][0] - ele_m) * 0.006, 1)
    for idx in range(len(pts) - 1):
        a1, t1 = pts[idx]
        a2, t2 = pts[idx + 1]
        if a1 <= ele_m <= a2 and a2 > a1:
            ratio = (ele_m - a1) / (a2 - a1)
            return round(t1 + ratio * (t2 - t1), 1)
    last_a, last_t = pts[-1]
    return round(last_t - (ele_m - last_a) * 0.006, 1)


def evaluate_canyon_rain_risk(rain_stations: list, weather_stations: list, local_alerts: list) -> dict:
    """依鄰近雨量站近 1h / 24h / 3日累積雨量與警特報計算溪降／溯溪雨量風險燈號"""
    max_1h = 0.0
    max_3h = 0.0
    max_24h = 0.0
    max_3d = 0.0
    ref_station = ""

    # 只採距離 15 km 內的最近站（若全超過則看最近 1 站）
    near_rains = [s for s in rain_stations if s.get("distance_km", 99) <= 15.0] or rain_stations[:1]
    for s in near_rains:
        p1 = s.get("rain_1h") or 0.0
        p3 = s.get("rain_3h") or 0.0
        p24 = s.get("rain_24h") or 0.0
        p3d = s.get("rain_3d") or 0.0
        if p24 >= max_24h:
            ref_station = s.get("name") or ref_station
        max_1h = max(max_1h, p1)
        max_3h = max(max_3h, p3)
        max_24h = max(max_24h, p24)
        max_3d = max(max_3d, p3d)

    for s in weather_stations[:2]:
        if s.get("distance_km", 99) <= 15.0:
            max_24h = max(max_24h, s.get("rain_24h") or 0.0, s.get("rain_now") or 0.0)
            max_3d = max(max_3d, s.get("rain_3d") or 0.0)

    has_severe_alert = any(
        any(k in (a.get("title") or "") for k in ("豪雨", "大豪雨", "超大豪雨", "颱風"))
        for a in local_alerts
    )
    has_rain_alert = any("大雨" in (a.get("title") or "") for a in local_alerts)

    reasons = []
    level = "low"
    label = "雨量偏低（綠燈）"
    summary = "鄰近測站近期降雨不多，下溪前仍請觀察現場水色、流速與上游雲況。"

    if has_severe_alert or max_1h >= 15.0 or max_3h >= 30.0 or max_24h >= 80.0 or max_3d >= 150.0:
        level = "high"
        label = "高風險・不建議下溪（紅燈）"
        if has_severe_alert:
            reasons.append("該縣市發布豪雨或颱風警特報")
        if max_1h >= 15.0:
            reasons.append(f"近 1 小時雨量達 {clean_num(max_1h)} mm")
        if max_3h >= 30.0:
            reasons.append(f"近 3 小時雨量達 {clean_num(max_3h)} mm")
        if max_24h >= 80.0:
            reasons.append(f"近 24 小時雨量達 {clean_num(max_24h)} mm")
        if max_3d >= 150.0:
            reasons.append(f"近 3 日累積雨量達 {clean_num(max_3d)} mm")
        summary = "集水區含水量高或短時強降雨明顯，溪水暴漲與落石風險極高，建議取消或改期。"
    elif has_rain_alert or max_1h >= 5.0 or max_3h >= 15.0 or max_24h >= 30.0 or max_3d >= 80.0:
        level = "medium"
        label = "注意水況・謹慎評估（黃燈）"
        if has_rain_alert:
            reasons.append("該縣市發布大雨特報")
        if max_1h >= 5.0:
            reasons.append(f"近 1 小時雨量 {clean_num(max_1h)} mm")
        if max_3h >= 15.0:
            reasons.append(f"近 3 小時雨量 {clean_num(max_3h)} mm")
        if max_24h >= 30.0:
            reasons.append(f"近 24 小時雨量 {clean_num(max_24h)} mm")
        if max_3d >= 80.0:
            reasons.append(f"近 3 日累積雨量 {clean_num(max_3d)} mm")
        summary = "上游已有一定累積降雨，溪水可能偏大或渾濁，請搭配集水區面積與撤退路線審慎評估。"
    else:
        reasons.append(f"近 1h {clean_num(max_1h)} mm / 24h {clean_num(max_24h)} mm / 3日 {clean_num(max_3d)} mm")

    return {
        "level": level,
        "label": label,
        "summary": summary,
        "reasons": reasons,
        "ref_station": ref_station,
        "max_1h": clean_num(max_1h),
        "max_24h": clean_num(max_24h),
        "max_3d": clean_num(max_3d),
    }


def public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
        "status": user["status"],
        "is_super_admin": bool(user.get("is_super_admin")),
        "is_guest": user.get("role") == "guest",
        "avatar_url": avatar_url_from_key(user.get("avatar_r2_key") or ""),
    }


def can_edit_record(user: dict, owner_id: str) -> bool:
    if not user or user.get("role") == "guest":
        return False
    return user.get("role") == "admin" or owner_id == user.get("id")


def make_guest_user() -> dict:
    return {
        "id": "guest",
        "username": "guest",
        "display_name": "遊客",
        "role": "guest",
        "status": "approved",
        "is_super_admin": 0,
        "avatar_r2_key": "",
        "session_id": "",
        "session_expires_at": 0,
    }


class Default(WorkerEntrypoint):
    def get_media_bucket(self):
        bucket = getattr(self.env, "MEDIA", None)
        return None if is_nullish(bucket) else bucket

    async def _ensure_app_settings_table(self):
        if getattr(self, "_app_settings_table_ready", False):
            return
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
              key TEXT PRIMARY KEY,
              value_json TEXT NOT NULL DEFAULT '{}',
              updated_by TEXT NOT NULL DEFAULT '',
              updated_at TEXT DEFAULT (datetime('now', '+8 hours'))
            )
            """
        ).run()
        self._app_settings_table_ready = True

    async def _get_module_visibility(self) -> tuple:
        default_map = {mod_id: True for mod_id in TOGGLEABLE_MODULE_IDS}
        try:
            await self._ensure_app_settings_table()
            row = row_to_dict(
                await self.env.DB.prepare(
                    "SELECT value_json, updated_at FROM app_settings WHERE key = 'module_visibility' LIMIT 1"
                ).first()
            )
        except Exception:
            row = None

        if not row:
            return default_map, ""

        parsed = safe_json_loads(row.get("value_json"), {})
        if isinstance(parsed, dict):
            for mod_id in TOGGLEABLE_MODULE_IDS:
                if mod_id in parsed:
                    default_map[mod_id] = bool(parsed[mod_id])
        return default_map, str(row.get("updated_at") or "")

    async def get_current_user(self, request):
        raw_token = get_cookie(request, SESSION_COOKIE_NAME)
        if not raw_token:
            return None

        if raw_token == GUEST_SESSION_TOKEN:
            return make_guest_user()

        now = int(time.time())
        row = await self.env.DB.prepare(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.status, u.is_super_admin,
                   COALESCE(p.avatar_r2_key, '') AS avatar_r2_key,
                   s.id AS session_id, s.expires_at AS session_expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            LEFT JOIN user_profiles p ON p.user_id = u.id
            WHERE s.token_hash = ? AND s.expires_at > ? AND u.status = 'approved'
            LIMIT 1
            """
        ).bind(hash_token(raw_token), now).first()
        return row_to_dict(row)

    async def require_login(self, request):
        user = await self.get_current_user(request)
        if not user:
            return None, json_response({"ok": False, "error": "請先登入"}, 401)
        return user, None

    async def require_member(self, request):
        user, err = await self.require_login(request)
        if err:
            return None, err
        if user["role"] == "guest":
            return None, json_response(
                {
                    "ok": False,
                    "error": "遊客帳號僅供查閱與產出資料，無法新增或異動雲端資料，請改用會員帳號登入",
                },
                403,
            )
        return user, None

    async def require_admin(self, request):
        user, err = await self.require_login(request)
        if err:
            return None, err
        if user["role"] != "admin":
            return None, json_response({"ok": False, "error": "權限不足，僅限管理者存取"}, 403)
        return user, None

    # ===== D1 速率限制與安全防護工具 =====
    async def _ensure_rate_limits_table(self):
        if getattr(self, "_rate_limits_table_ready", False):
            return
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS rate_limits (
              bucket_key TEXT PRIMARY KEY,
              count INTEGER NOT NULL DEFAULT 0,
              reset_at INTEGER NOT NULL
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_rate_limits_reset_at ON rate_limits(reset_at)"
        ).run()
        self._rate_limits_table_ready = True

    async def _peek_rate_limit(self, bucket_key: str, max_requests: int):
        """只檢查目前是否已達上限（不增加次數），回傳 (allowed, retry_after_sec)。"""
        try:
            await self._ensure_rate_limits_table()
            now = int(time.time())
            row = row_to_dict(
                await self.env.DB.prepare(
                    "SELECT count, reset_at FROM rate_limits WHERE bucket_key = ? LIMIT 1"
                ).bind(bucket_key).first()
            )
            if row is None:
                return True, 0
            reset_at = int(row.get("reset_at") or 0)
            count = int(row.get("count") or 0)
            if reset_at <= now:
                return True, 0
            if count >= max_requests:
                return False, max(1, reset_at - now)
            return True, 0
        except Exception:
            return True, 0

    async def _consume_rate_limit(self, bucket_key: str, max_requests: int, window_seconds: int):
        """計數並檢查速率限制，回傳 (allowed, retry_after_sec)。"""
        try:
            await self._ensure_rate_limits_table()
            now = int(time.time())
            row = row_to_dict(
                await self.env.DB.prepare(
                    "SELECT count, reset_at FROM rate_limits WHERE bucket_key = ? LIMIT 1"
                ).bind(bucket_key).first()
            )
            if row is None or int(row.get("reset_at") or 0) <= now:
                new_reset = now + int(window_seconds)
                await self.env.DB.prepare(
                    """
                    INSERT INTO rate_limits (bucket_key, count, reset_at)
                    VALUES (?, 1, ?)
                    ON CONFLICT(bucket_key) DO UPDATE SET
                      count = 1,
                      reset_at = excluded.reset_at
                    """
                ).bind(bucket_key, new_reset).run()
                # 偶發順手清理過期計數列，避免資料表累積
                if secrets.randbelow(40) == 0:
                    try:
                        await self.env.DB.prepare(
                            "DELETE FROM rate_limits WHERE reset_at < ?"
                        ).bind(now - 60).run()
                    except Exception:
                        pass
                return True, 0

            cur_count = int(row.get("count") or 0)
            reset_at = int(row.get("reset_at") or (now + window_seconds))
            if cur_count >= max_requests:
                return False, max(1, reset_at - now)

            await self.env.DB.prepare(
                "UPDATE rate_limits SET count = count + 1 WHERE bucket_key = ?"
            ).bind(bucket_key).run()
            return True, 0
        except Exception:
            return True, 0

    async def _clear_rate_limit(self, bucket_key: str):
        try:
            await self._ensure_rate_limits_table()
            await self.env.DB.prepare(
                "DELETE FROM rate_limits WHERE bucket_key = ?"
            ).bind(bucket_key).run()
        except Exception:
            pass

    async def _check_weather_rate_limit(self, request, user: dict):
        ip = get_client_ip(request) or "unknown"
        is_guest = user.get("role") == "guest"
        tier = "guest" if is_guest else "member"
        limit = 30 if is_guest else 80
        allowed, retry_sec = await self._consume_rate_limit(
            f"weather_ext:{tier}:{ip}", limit, 60
        )
        if not allowed:
            return json_response(
                {"ok": False, "error": f"查詢過於頻繁，請於 {retry_sec} 秒後再試"},
                429,
                extra_headers={"Retry-After": str(retry_sec)},
            )
        return None

    async def _read_and_validate_image_upload(
        self,
        request,
        max_bytes: int,
        size_error_msg: str,
        type_error_msg: str = "僅支援真實 WebP、JPG、PNG 圖片格式",
    ):
        content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type not in ALLOWED_IMAGE_TYPES:
            return None, None, None, json_response({"ok": False, "error": type_error_msg}, 400)

        if hasattr(request, "js_object") and hasattr(request.js_object, "arrayBuffer"):
            buf = await request.js_object.arrayBuffer()
        elif hasattr(request, "array_buffer"):
            buf = await request.array_buffer()
        elif hasattr(request, "bytes"):
            buf = await request.bytes()
        else:
            return None, None, None, json_response(
                {"ok": False, "error": "無法讀取上傳的圖片內容"}, 500
            )

        if hasattr(buf, "byteLength"):
            byte_len = int(buf.byteLength)
            if byte_len <= 0 or byte_len > max_bytes:
                return None, None, None, json_response({"ok": False, "error": size_error_msg}, 400)
            header_slice = buf.slice(0, min(16, byte_len))
            header_bytes = bytes(Uint8Array.new(header_slice).to_py())
        else:
            raw_bytes = bytes(buf)
            byte_len = len(raw_bytes)
            if byte_len <= 0 or byte_len > max_bytes:
                return None, None, None, json_response({"ok": False, "error": size_error_msg}, 400)
            header_bytes = raw_bytes[:16]
            buf = to_js(raw_bytes)

        detected_ct = detect_image_magic_type(header_bytes)
        if detected_ct not in ALLOWED_IMAGE_TYPES:
            return None, None, None, json_response({"ok": False, "error": type_error_msg}, 400)

        return buf, detected_ct, ALLOWED_IMAGE_TYPES[detected_ct], None

    async def _get_pending_users_count(self) -> int:
        try:
            row = row_to_dict(
                await self.env.DB.prepare(
                    "SELECT COUNT(*) AS cnt FROM users WHERE status = 'pending'"
                ).first()
            )
            return int((row or {}).get("cnt") or 0)
        except Exception:
            return 0

    async def create_session(self, user_id: str, remember_me: bool, is_https: bool) -> str:
        now = int(time.time())
        await self.env.DB.prepare(
            "DELETE FROM sessions WHERE user_id = ? AND expires_at <= ?"
        ).bind(user_id, now).run()

        ttl = SESSION_TTL_REMEMBER if remember_me else SESSION_TTL_DEFAULT
        session_id = secrets.token_hex(16)
        raw_token = secrets.token_urlsafe(32)
        expires_at = now + ttl

        await self.env.DB.prepare(
            """
            INSERT INTO sessions (id, user_id, token_hash, expires_at)
            VALUES (?, ?, ?, ?)
            """
        ).bind(session_id, user_id, hash_token(raw_token), expires_at).run()

        cookie_max_age = ttl if remember_me else None
        return build_cookie(raw_token, cookie_max_age, is_https)

    # ===== 會員登入／註冊 API =====
    async def handle_register(self, request):
        reg_ip = get_client_ip(request) or "unknown"
        allowed, retry_sec = await self._consume_rate_limit(f"register_ip:{reg_ip}", 5, 3600)
        if not allowed:
            wait_mins = max(1, math.ceil(retry_sec / 60))
            return json_response(
                {"ok": False, "error": f"短時間內註冊申請次數過多，請於 {wait_mins} 分鐘後再試"},
                429,
                extra_headers={"Retry-After": str(retry_sec)},
            )

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        display_name = str(body.get("display_name", "")).strip()
        username = str(body.get("username", "")).strip().lower()
        password = str(body.get("password", ""))
        referral_source = str(body.get("referral_source", "")).strip()
        join_reason = str(body.get("join_reason", "")).strip()

        if not (1 <= len(display_name) <= 30):
            return json_response({"ok": False, "error": "暱稱需為 1～30 字"}, 400)
        if not USERNAME_RE.match(username):
            return json_response(
                {"ok": False, "error": "帳號需為 3～40 碼英數或 _ . @ -"}, 400
            )
        if not (8 <= len(password) <= 128):
            return json_response({"ok": False, "error": "密碼長度需為 8～128 字元"}, 400)
        if not (1 <= len(referral_source) <= 200):
            return json_response({"ok": False, "error": "請填寫從哪裡看到這個網頁"}, 400)
        if not (1 <= len(join_reason) <= 500):
            return json_response({"ok": False, "error": "請填寫加入理由"}, 400)

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id FROM users WHERE username = ? LIMIT 1"
            ).bind(username).first()
        )
        if existing is not None:
            return json_response({"ok": False, "error": "此帳號已被註冊"}, 409)

        user_id = secrets.token_hex(16)
        pw_hash = await hash_password(password)
        reg_ip = get_client_ip(request)
        reg_loc = get_client_location(request)
        reg_ua = get_user_agent(request)

        try:
            await self.env.DB.prepare(
                """
                INSERT INTO users (
                  id, username, display_name, password_hash,
                  referral_source, join_reason,
                  register_ip, register_location, register_user_agent,
                  role, status, is_super_admin
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'member', 'pending', 0)
                """
            ).bind(
                user_id, username, display_name, pw_hash,
                referral_source, join_reason,
                reg_ip, reg_loc, reg_ua,
            ).run()
        except Exception:
            return json_response({"ok": False, "error": "註冊失敗，請稍後再試"}, 500)

        return json_response(
            {
                "ok": True,
                "pending": True,
                "message": "註冊申請已送出，請等待管理者審核通過後再登入。",
            },
            status=201,
        )

    async def handle_login(self, request, is_https: bool):
        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        username = str(body.get("username", "")).strip().lower()
        password = str(body.get("password", ""))
        remember_me = bool(body.get("remember_me", True))

        if not username or not password or len(password) > 128:
            return json_response({"ok": False, "error": "請輸入帳號與密碼"}, 400)

        login_ip = get_client_ip(request) or "unknown"
        ip_fail_key = f"login_fail_ip:{login_ip}"
        user_fail_key = f"login_fail_user:{login_ip}:{username}"

        ok_ip, retry_ip = await self._peek_rate_limit(ip_fail_key, 15)
        ok_user, retry_user = await self._peek_rate_limit(user_fail_key, 6)
        if not ok_ip or not ok_user:
            retry_sec = max(retry_ip, retry_user)
            wait_mins = max(1, math.ceil(retry_sec / 60))
            return json_response(
                {"ok": False, "error": f"登入失敗次數過多，請於 {wait_mins} 分鐘後再試"},
                429,
                extra_headers={"Retry-After": str(retry_sec)},
            )

        row = await self.env.DB.prepare(
            """
            SELECT u.id, u.username, u.display_name, u.password_hash, u.role, u.status, u.is_super_admin,
                   COALESCE(p.avatar_r2_key, '') AS avatar_r2_key
            FROM users u
            LEFT JOIN user_profiles p ON p.user_id = u.id
            WHERE u.username = ?
            LIMIT 1
            """
        ).bind(username).first()
        user = row_to_dict(row)

        if user is None or not await verify_password(password, user["password_hash"]):
            await self._consume_rate_limit(ip_fail_key, 15, 900)
            await self._consume_rate_limit(user_fail_key, 6, 900)
            return json_response({"ok": False, "error": "帳號或密碼錯誤"}, 401)

        if user["status"] == "pending":
            return json_response(
                {"ok": False, "error": "此帳號尚在審核中，請等待管理者同意後再登入"}, 403
            )
        if user["status"] != "approved":
            return json_response(
                {"ok": False, "error": "此帳號未通過審核或已停權，請聯繫管理者"}, 403
            )

        await self._clear_rate_limit(user_fail_key)
        await self.env.DB.prepare(
            """
            UPDATE users
            SET last_login_ip = ?, last_login_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(login_ip, user["id"]).run()

        cookie_header = await self.create_session(user["id"], remember_me, is_https)
        visibility, _ = await self._get_module_visibility()
        pending_users_count = (
            await self._get_pending_users_count()
            if user.get("role") == "admin"
            else 0
        )
        return json_response(
            {
                "ok": True,
                "user": public_user(user),
                "layout_visibility": visibility,
                "pending_users_count": pending_users_count,
            },
            status=200,
            extra_headers={"Set-Cookie": cookie_header},
        )

    async def handle_guest_login(self, request, is_https: bool):
        raw_token = get_cookie(request, SESSION_COOKIE_NAME)
        if raw_token and raw_token != GUEST_SESSION_TOKEN:
            try:
                await self.env.DB.prepare(
                    "DELETE FROM sessions WHERE token_hash = ?"
                ).bind(hash_token(raw_token)).run()
            except Exception:
                pass

        guest_cookie = build_cookie(GUEST_SESSION_TOKEN, None, is_https)
        visibility, _ = await self._get_module_visibility()
        return json_response(
            {
                "ok": True,
                "user": public_user(make_guest_user()),
                "layout_visibility": visibility,
            },
            status=200,
            extra_headers={"Set-Cookie": guest_cookie},
        )

    async def handle_logout(self, request, is_https: bool):
        raw_token = get_cookie(request, SESSION_COOKIE_NAME)
        if raw_token and raw_token != GUEST_SESSION_TOKEN:
            await self.env.DB.prepare(
                "DELETE FROM sessions WHERE token_hash = ?"
            ).bind(hash_token(raw_token)).run()

        expired_cookie = build_cookie("", 0, is_https)
        return json_response(
            {"ok": True, "message": "已登出"},
            status=200,
            extra_headers={"Set-Cookie": expired_cookie},
        )

    async def handle_me(self, request, is_https: bool):
        user = await self.get_current_user(request)
        visibility, _ = await self._get_module_visibility()
        if not user:
            return json_response(
                {
                    "ok": True,
                    "authenticated": False,
                    "user": None,
                    "layout_visibility": visibility,
                }
            )

        extra_headers = None
        raw_token = get_cookie(request, SESSION_COOKIE_NAME)
        sess_id = user.get("session_id")
        sess_exp = int(user.get("session_expires_at") or 0)
        now = int(time.time())
        # 若為持久自動登入（非單次瀏覽器工作階段），距離滿期超過 1 天即自動滑動續期 400 天，直到按登出為止
        if (
            raw_token
            and raw_token != GUEST_SESSION_TOKEN
            and sess_id
            and (sess_exp - now) > SESSION_TTL_DEFAULT
            and sess_exp < (now + SESSION_TTL_REMEMBER - 86400)
        ):
            new_exp = now + SESSION_TTL_REMEMBER
            await self.env.DB.prepare(
                "UPDATE sessions SET expires_at = ? WHERE id = ?"
            ).bind(new_exp, sess_id).run()
            extra_headers = {
                "Set-Cookie": build_cookie(raw_token, SESSION_TTL_REMEMBER, is_https)
            }

        pending_users_count = (
            await self._get_pending_users_count()
            if user.get("role") == "admin"
            else 0
        )
        return json_response(
            {
                "ok": True,
                "authenticated": True,
                "user": public_user(user),
                "layout_visibility": visibility,
                "pending_users_count": pending_users_count,
            },
            extra_headers=extra_headers,
        )

    async def handle_layout_get_visibility(self, request):
        _, err = await self.require_login(request)
        if err:
            return err
        visibility, updated_at = await self._get_module_visibility()
        return json_response(
            {"ok": True, "visibility": visibility, "updated_at": updated_at}
        )

    async def handle_admin_update_layout_visibility(self, request):
        admin_user, err = await self.require_admin(request)
        if err:
            return err
        await self._ensure_app_settings_table()

        body = await read_json_body(request)
        if body is None or not isinstance(body.get("visibility"), dict):
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        current_map, _ = await self._get_module_visibility()
        incoming = body.get("visibility") or {}
        next_map = dict(current_map)
        for mod_id in TOGGLEABLE_MODULE_IDS:
            if mod_id in incoming:
                next_map[mod_id] = bool(incoming[mod_id])

        value_json = json.dumps(next_map, ensure_ascii=False)
        await self.env.DB.prepare(
            """
            INSERT INTO app_settings (key, value_json, updated_by, updated_at)
            VALUES ('module_visibility', ?, ?, datetime('now', '+8 hours'))
            ON CONFLICT(key) DO UPDATE SET
              value_json = excluded.value_json,
              updated_by = excluded.updated_by,
              updated_at = datetime('now', '+8 hours')
            """
        ).bind(value_json, admin_user["id"]).run()

        saved_map, updated_at = await self._get_module_visibility()
        return json_response(
            {
                "ok": True,
                "visibility": saved_map,
                "updated_at": updated_at,
                "message": "已更新版面顯示設定",
            }
        )

    # ===== 氣象與水文整合查詢 API（CWA + WRA + 地名搜尋）=====
    def get_cwa_api_key(self) -> str:
        val = getattr(self.env, "CWA_API_KEY", None)
        if is_nullish(val) or not val:
            return ""
        return str(val).strip()

    async def fetch_cwa_fileapi(self, dataset_id: str, ttl_sec: int = 300):
        api_key = self.get_cwa_api_key()
        if not api_key:
            return None, "尚未設定 CWA_API_KEY"
        url = (
            f"https://opendata.cwa.gov.tw/fileapi/v1/opendataapi/{dataset_id}"
            f"?Authorization={quote(api_key)}&format=JSON"
        )
        return await fetch_json_cached(url, f"cwa_file:{dataset_id}", ttl_sec)

    async def fetch_cwa_rest(self, dataset_id: str, ttl_sec: int = 300):
        api_key = self.get_cwa_api_key()
        if not api_key:
            return None, "尚未設定 CWA_API_KEY"
        url = (
            f"https://opendata.cwa.gov.tw/api/v1/rest/datastore/{dataset_id}"
            f"?Authorization={quote(api_key)}&format=JSON"
        )
        return await fetch_json_cached(url, f"cwa_rest:{dataset_id}", ttl_sec)

    async def handle_weather_overview(self, request):
        _, err = await self.require_login(request)
        if err:
            return err

        api_key = self.get_cwa_api_key()
        alerts = []
        alerts_error = ""
        if api_key:
            alert_data, a_err = await self.fetch_cwa_rest("W-C0033-001", ttl_sec=300)
            if alert_data:
                alerts = parse_cwa_alerts(alert_data)
            elif a_err:
                alerts_error = a_err

        return json_response(
            {
                "ok": True,
                "cwa_configured": bool(api_key),
                "server_time_tw": datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M"),
                "alerts": alerts,
                "alerts_error": alerts_error,
                "rainfall_items": build_direct_rainfall_items(),
            }
        )

    async def handle_weather_category(self, request):
        _, err = await self.require_login(request)
        if err:
            return err

        qs = parse_qs(urlparse(request.url).query)
        cat = (qs.get("cat") or ["radar"])[0].strip().lower()

        if cat == "rainfall":
            return json_response(
                {
                    "ok": True,
                    "category": "rainfall",
                    "cwa_configured": bool(self.get_cwa_api_key()),
                    "items": build_direct_rainfall_items(),
                }
            )

        api_key = self.get_cwa_api_key()
        if not api_key:
            return json_response(
                {
                    "ok": True,
                    "category": cat,
                    "cwa_configured": False,
                    "items": [],
                    "message": "尚未在後端設定 CWA_API_KEY，設定後即可載入此圖資。",
                }
            )

        now_tw = datetime.now(TW_TZ)

        def day_label(offset_days: int) -> str:
            d = now_tw + timedelta(days=offset_days)
            prefix = "昨日" if offset_days == -1 else ("今日" if offset_days == 0 else f"+{offset_days}日")
            return f"{prefix} {d.strftime('%m/%d')}"

        specs_map = {
            "radar": [
                ("O-A0058-003", "台灣鄰近雷達", "台灣鄰近雷達回波（不含地形）"),
                ("O-A0058-001", "大範圍雷達", "大範圍雷達整合回波"),
            ],
            "qpf": [
                ("F-C0035-015", "未來 0–12h", "未來 0–12 小時定量降水預報"),
                ("F-C0035-017", "未來 12–24h", "未來 12–24 小時定量降水預報"),
                ("F-C0035-023", "未來 24–36h", "未來 24–36 小時定量降水預報"),
                ("F-C0035-024", "未來 36–48h", "未來 36–48 小時定量降水預報"),
            ],
            "pressure": [
                ("F-C0035-001", "最新地面天氣圖", "最新地面天氣圖（大圖）"),
                ("F-C0035-006", day_label(0), f"第 0 天 · {day_label(0)}"),
                ("F-C0035-007", day_label(1), f"第 1 天 · {day_label(1)}"),
                ("F-C0035-008", day_label(2), f"第 2 天 · {day_label(2)}"),
                ("F-C0035-009", day_label(3), f"第 3 天 · {day_label(3)}"),
                ("F-C0035-010", day_label(4), f"第 4 天 · {day_label(4)}"),
                ("F-C0035-011", day_label(5), f"第 5 天 · {day_label(5)}"),
                ("F-C0035-012", day_label(6), f"第 6 天 · {day_label(6)}"),
                ("F-C0035-013", day_label(7), f"第 7 天 · {day_label(7)}"),
            ],
            "satellite": [
                ("O-C0042-008", "色調強化", "東亞／台灣色調強化衛星雲圖"),
                ("O-C0042-006", "紅外線", "紅外線衛星雲圖"),
            ],
            "wave": [
                ("F-C0035-020", "波浪分析預報", "海面波浪分析與預報圖"),
            ],
            "typhoon": [
                ("W-C0034-005", "颱風路徑潛勢", "颱風路徑潛勢預報圖"),
            ],
        }

        specs = specs_map.get(cat)
        if not specs:
            return json_response({"ok": False, "error": "不支援的氣象圖資分類"}, 400)

        ttl = 300 if cat in ("radar", "satellite", "typhoon") else 600
        results = await asyncio.gather(
            *[self.fetch_cwa_fileapi(ds_id, ttl_sec=ttl) for ds_id, _, _ in specs]
        )

        items = []
        for (ds_id, short_title, full_title), (raw_json, fetch_err) in zip(specs, results):
            meta = extract_cwa_image_meta(raw_json) if raw_json else {}
            items.append(
                {
                    "key": ds_id,
                    "dataset_id": ds_id,
                    "short_title": short_title,
                    "title": full_title,
                    "url": meta.get("url") or "",
                    "issued_at": meta.get("issued_at") or "",
                    "description": meta.get("description") or "",
                    "error": "" if meta.get("url") else (fetch_err or "目前無最新圖資"),
                }
            )

        return json_response(
            {
                "ok": True,
                "category": cat,
                "cwa_configured": True,
                "items": items,
            }
        )

    async def fetch_open_meteo_for_model(self, lat: float, lon: float, model_key: str = "best_match"):
        spec = OPEN_METEO_MODELS.get(model_key) or OPEN_METEO_MODELS["best_match"]
        safe_key = model_key if model_key in OPEN_METEO_MODELS else "best_match"
        grid_lat = round(lat / 0.05) * 0.05
        grid_lon = round(lon / 0.05) * 0.05
        open_meteo_url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={grid_lat:.3f}&longitude={grid_lon:.3f}"
            "&hourly=precipitation,snowfall,snow_depth,temperature_2m,dew_point_2m,cloud_cover_low,cloud_cover_mid,freezing_level_height,"
            "relative_humidity_925hPa,relative_humidity_850hPa,relative_humidity_800hPa,relative_humidity_700hPa,relative_humidity_600hPa,"
            "wind_speed_925hPa,wind_speed_850hPa,wind_speed_800hPa,wind_speed_700hPa,wind_speed_600hPa,"
            "temperature_925hPa,temperature_850hPa,temperature_800hPa,temperature_700hPa,temperature_600hPa"
            "&timezone=Asia%2FTaipei&forecast_days=8"
        )
        if spec["api_model"]:
            open_meteo_url += f"&models={spec['api_model']}"
        return await fetch_json_cached(
            open_meteo_url,
            f"om_v6:{safe_key}:{grid_lat:.2f},{grid_lon:.2f}",
            ttl_sec=1800,
        )

    async def handle_weather_models(self, request):
        user, err = await self.require_login(request)
        if err:
            return err
        rl_err = await self._check_weather_rate_limit(request, user)
        if rl_err:
            return rl_err

        qs = parse_qs(urlparse(request.url).query)
        lat = parse_finite_float((qs.get("lat") or [""])[0])
        lon = parse_finite_float((qs.get("lon") or [""])[0])
        if lat is None or lon is None or not (18.0 <= lat <= 28.0) or not (117.0 <= lon <= 125.0):
            return json_response(
                {"ok": False, "error": "請提供台灣周邊有效的經緯度座標"},
                400,
            )

        results = await asyncio.gather(
            *[self.fetch_open_meteo_for_model(lat, lon, mk) for mk in COMPARE_MODEL_KEYS]
        )

        models_out = {}
        for mk, (om_data, om_err) in zip(COMPARE_MODEL_KEYS, results):
            spec = OPEN_METEO_MODELS[mk]
            profile = parse_open_meteo_cloud_profile(om_data) if om_data else []
            hourly_precip, daily_precip = extract_open_meteo_precip_maps(om_data)
            hourly_snow, daily_snow, max_snow_depth_cm = extract_open_meteo_snow_maps(om_data)
            models_out[mk] = {
                "key": mk,
                "label": spec["label"],
                "short": spec["short"],
                "ok": bool(profile or daily_precip),
                "error": "" if (profile or daily_precip) else (om_err or "暫無此模式資料"),
                "cloud_profile": profile,
                "hourly_precip": hourly_precip,
                "daily_precip": daily_precip,
                "hourly_snow": hourly_snow,
                "daily_snow": daily_snow,
                "max_snow_depth_cm": max_snow_depth_cm,
            }

        return json_response(
            {
                "ok": True,
                "query": {"lat": round(lat, 5), "lon": round(lon, 5)},
                "models": models_out,
            }
        )

    async def handle_weather_snowline(self, request):
        """全台主要高山 0°C 雪線高度與未來 72 小時降雪／結冰趨勢總覽"""
        user, err = await self.require_login(request)
        if err:
            return err
        rl_err = await self._check_weather_rate_limit(request, user)
        if rl_err:
            return rl_err

        qs = parse_qs(urlparse(request.url).query)
        req_model = (qs.get("model") or ["best_match"])[0].strip()
        model_key = req_model if req_model in OPEN_METEO_MODELS else "best_match"

        api_key = self.get_cwa_api_key()
        peak_coros = [
            self.fetch_open_meteo_for_model(pk["lat"], pk["lon"], model_key)
            for pk in TAIWAN_SNOWLINE_PEAKS
        ]
        if api_key:
            gathered = await asyncio.gather(
                self.fetch_cwa_fileapi("O-A0038-001", ttl_sec=300),
                *peak_coros,
            )
            temp_raw, temp_err = gathered[0]
            results = gathered[1:]
        else:
            temp_raw, temp_err = None, "尚未設定 CWA_API_KEY"
            results = await asyncio.gather(*peak_coros)

        temp_meta = extract_cwa_image_meta(temp_raw) if temp_raw else {}
        cwa_temp_map = {
            "key": "O-A0038-001",
            "dataset_id": "O-A0038-001",
            "short_title": "即時溫度分布圖",
            "title": "中央氣象署・全台灣即時溫度分布圖",
            "url": temp_meta.get("url") or "",
            "issued_at": temp_meta.get("issued_at") or "",
            "description": temp_meta.get("description") or "",
            "error": "" if temp_meta.get("url") else (temp_err or "目前無最新溫度分布圖"),
        }

        peaks_out = []
        lowest_now_m = None
        lowest_now_peak = ""
        lowest_72h_m = None
        lowest_72h_peak = ""
        lowest_72h_time = ""
        snow_peak_count = 0

        for pk, (om_data, om_err) in zip(TAIWAN_SNOWLINE_PEAKS, results):
            ele_m = float(pk["ele_m"])
            profile = parse_open_meteo_cloud_profile(om_data) if om_data else []
            _, _, max_depth_cm = extract_open_meteo_snow_maps(om_data)
            slots_72h = profile[:24]

            cur_slot = slots_72h[0] if slots_72h else None
            cur_fz = cur_slot.get("freezing_m") if cur_slot else None
            cur_peak_temp = (
                interpolate_upper_temp_at_ele(cur_slot.get("levels"), ele_m)
                if cur_slot
                else None
            )

            min_fz_72h = None
            min_fz_72h_time = ""
            min_t700_72h = None
            min_peak_temp_72h = None
            direct_snow_72h = 0.0
            est_snow_72h = 0.0
            has_sleet_72h = False
            timeline_72h = []

            for sl in slots_72h:
                fz = sl.get("freezing_m")
                levels = sl.get("levels") or {}
                t700 = (levels.get("700hPa") or {}).get("temp")
                pk_t = interpolate_upper_temp_at_ele(levels, ele_m)
                s_cm = sl.get("snowfall_cm") or 0.0
                p_mm = sl.get("precip_mm") or 0.0

                if fz is not None and (min_fz_72h is None or fz < min_fz_72h):
                    min_fz_72h = fz
                    min_fz_72h_time = sl.get("time") or ""
                if t700 is not None and (min_t700_72h is None or t700 < min_t700_72h):
                    min_t700_72h = t700
                if pk_t is not None and (min_peak_temp_72h is None or pk_t < min_peak_temp_72h):
                    min_peak_temp_72h = pk_t

                direct_snow_72h += s_cm
                is_snow_cold = (fz is not None and ele_m >= fz - 150) or (
                    pk_t is not None and pk_t <= 1.0
                )
                is_sleet_cold = (fz is not None and ele_m >= fz - 400) or (
                    pk_t is not None and pk_t <= 2.5
                )

                slot_est_snow = 0.0
                if s_cm > 0.0:
                    slot_est_snow = max(s_cm, p_mm) if (p_mm > 0.0 and is_snow_cold) else s_cm
                elif p_mm >= 0.1 and is_snow_cold:
                    # 高山網格常低估峰頂高度，0°C 線附近降水以約 1mm ≈ 1cm 估算潛在降雪
                    slot_est_snow = p_mm
                est_snow_72h += slot_est_snow

                if p_mm >= 0.1 and is_sleet_cold:
                    has_sleet_72h = True

                timeline_72h.append(
                    {
                        "time": sl.get("time") or "",
                        "freezing_m": fz,
                        "temp_700": t700,
                        "peak_temp": pk_t,
                        "precip_mm": sl.get("precip_mm"),
                        "snow_cm": round(slot_est_snow, 1) if slot_est_snow > 0 else 0.0,
                        "direct_snow_cm": sl.get("snowfall_cm"),
                    }
                )

            min_fz_7d = None
            min_fz_7d_time = ""
            for sl in profile:
                fz = sl.get("freezing_m")
                if fz is not None and (min_fz_7d is None or fz < min_fz_7d):
                    min_fz_7d = fz
                    min_fz_7d_time = sl.get("time") or ""

            direct_snow_72h = round(direct_snow_72h, 1)
            est_snow_72h = round(est_snow_72h, 1)
            has_freeze_72h = (
                (min_fz_72h is not None and ele_m >= min_fz_72h - 150)
                or (min_peak_temp_72h is not None and min_peak_temp_72h <= 1.0)
            )

            if direct_snow_72h >= 0.1 or est_snow_72h >= 0.2:
                snow_risk = "snow"
            elif has_sleet_72h:
                snow_risk = "sleet"
            elif has_freeze_72h:
                snow_risk = "frost"
            else:
                snow_risk = "none"

            if snow_risk in ("snow", "sleet"):
                snow_peak_count += 1
            if cur_fz is not None and (lowest_now_m is None or cur_fz < lowest_now_m):
                lowest_now_m = cur_fz
                lowest_now_peak = pk["name"]
            if min_fz_72h is not None and (lowest_72h_m is None or min_fz_72h < lowest_72h_m):
                lowest_72h_m = min_fz_72h
                lowest_72h_peak = pk["name"]
                lowest_72h_time = min_fz_72h_time

            peaks_out.append(
                {
                    "id": pk["id"],
                    "name": pk["name"],
                    "region": pk["region"],
                    "lat": pk["lat"],
                    "lon": pk["lon"],
                    "ele_m": pk["ele_m"],
                    "ok": bool(profile),
                    "error": "" if profile else (om_err or "暫無高空資料"),
                    "current_freezing_m": cur_fz,
                    "current_peak_temp": cur_peak_temp,
                    "min_freezing_72h_m": min_fz_72h,
                    "min_freezing_72h_time": min_fz_72h_time,
                    "min_freezing_7d_m": min_fz_7d,
                    "min_freezing_7d_time": min_fz_7d_time,
                    "min_temp_700hpa_72h": min_t700_72h,
                    "min_peak_temp_72h": min_peak_temp_72h,
                    "direct_snow_cm_72h": direct_snow_72h,
                    "est_snow_cm_72h": est_snow_72h,
                    "max_snow_depth_cm": max_depth_cm,
                    "snow_risk": snow_risk,
                    "timeline_72h": timeline_72h,
                }
            )

        return json_response(
            {
                "ok": True,
                "cwa_configured": bool(api_key),
                "cwa_temp_map": cwa_temp_map,
                "model": model_key,
                "model_label": OPEN_METEO_MODELS[model_key]["label"],
                "generated_at": datetime.now(TW_TZ).isoformat(),
                "summary": {
                    "lowest_now_m": lowest_now_m,
                    "lowest_now_peak": lowest_now_peak,
                    "lowest_72h_m": lowest_72h_m,
                    "lowest_72h_peak": lowest_72h_peak,
                    "lowest_72h_time": lowest_72h_time,
                    "snow_peak_count": snow_peak_count,
                },
                "peaks": peaks_out,
            }
        )

    async def handle_weather_point(self, request):
        user, err = await self.require_login(request)
        if err:
            return err
        rl_err = await self._check_weather_rate_limit(request, user)
        if rl_err:
            return rl_err

        qs = parse_qs(urlparse(request.url).query)
        lat = parse_finite_float((qs.get("lat") or [""])[0])
        lon = parse_finite_float((qs.get("lon") or [""])[0])
        if lat is None or lon is None or not (18.0 <= lat <= 28.0) or not (117.0 <= lon <= 125.0):
            return json_response(
                {"ok": False, "error": "請提供台灣周邊有效的經緯度座標（緯度 18~28、經度 117~125）"},
                400,
            )

        req_model = (qs.get("model") or ["best_match"])[0].strip()
        model_key = req_model if req_model in OPEN_METEO_MODELS else "best_match"
        api_key = self.get_cwa_api_key()

        wra_task = fetch_json_cached(
            "https://opendata.wra.gov.tw/api/v2/73c4c3de-4045-4765-abeb-89f9f9cd5ff0?size=2000",
            "wra:realtime_waterlevel",
            ttl_sec=300,
        )
        om_task = self.fetch_open_meteo_for_model(lat, lon, model_key)

        if api_key:
            (
                (a03_data, a03_err),
                (a01_data, a01_err),
                (a02_data, a02_err),
                (alert_data, _),
                (wra_data, wra_err),
                (om_data, om_err),
            ) = await asyncio.gather(
                self.fetch_cwa_fileapi("O-A0003-001", ttl_sec=300),
                self.fetch_cwa_fileapi("O-A0001-001", ttl_sec=300),
                self.fetch_cwa_fileapi("O-A0002-001", ttl_sec=300),
                self.fetch_cwa_rest("W-C0033-001", ttl_sec=300),
                wra_task,
                om_task,
            )
        else:
            a03_data = a01_data = a02_data = alert_data = None
            a03_err = a01_err = a02_err = "尚未設定 CWA_API_KEY"
            (wra_data, wra_err), (om_data, om_err) = await asyncio.gather(wra_task, om_task)

        # 1. 解析雨量站（O-A0002-001）
        a02_stations_by_name = {}
        rain_candidates = []
        a02_list = (
            (a02_data or {}).get("cwaopendata", {}).get("dataset", {}).get("Station", [])
            if isinstance(a02_data, dict)
            else []
        )
        if isinstance(a02_list, list):
            for st in a02_list:
                if not isinstance(st, dict):
                    continue
                sname = str(st.get("StationName") or "").strip()
                if sname:
                    a02_stations_by_name[sname] = st
                geo = st.get("GeoInfo") if isinstance(st.get("GeoInfo"), dict) else {}
                coords = geo.get("Coordinates") if isinstance(geo.get("Coordinates"), list) else []
                wgs = next((c for c in coords if c.get("CoordinateName") == "WGS84"), None) or (
                    coords[1] if len(coords) > 1 else (coords[0] if coords else None)
                )
                if not isinstance(wgs, dict):
                    continue
                slat = parse_finite_float(wgs.get("StationLatitude"))
                slon = parse_finite_float(wgs.get("StationLongitude"))
                if slat is None or slon is None:
                    continue
                dist_km = haversine_meters(lat, lon, slat, slon) / 1000.0
                re_el = st.get("RainfallElement") if isinstance(st.get("RainfallElement"), dict) else {}
                rain_candidates.append(
                    {
                        "name": sname,
                        "county": str(geo.get("CountyName") or ""),
                        "town": str(geo.get("TownName") or ""),
                        "lat": round(slat, 5),
                        "lon": round(slon, 5),
                        "altitude_m": clean_cwa_num(geo.get("StationAltitude")),
                        "distance_km": round(dist_km, 2),
                        "obs_time": str((st.get("ObsTime") or {}).get("DateTime") or ""),
                        "rain_now": clean_cwa_num((re_el.get("Now") or {}).get("Precipitation")),
                        "rain_10m": clean_cwa_num((re_el.get("Past10Min") or {}).get("Precipitation")),
                        "rain_1h": clean_cwa_num((re_el.get("Past1hr") or {}).get("Precipitation")),
                        "rain_3h": clean_cwa_num((re_el.get("Past3hr") or {}).get("Precipitation")),
                        "rain_6h": clean_cwa_num((re_el.get("Past6hr") or {}).get("Precipitation")),
                        "rain_12h": clean_cwa_num((re_el.get("Past12hr") or {}).get("Precipitation")),
                        "rain_24h": clean_cwa_num((re_el.get("Past24hr") or {}).get("Precipitation")),
                        "rain_2d": clean_cwa_num((re_el.get("Past2days") or {}).get("Precipitation")),
                        "rain_3d": clean_cwa_num((re_el.get("Past3days") or {}).get("Precipitation")),
                    }
                )
        rain_candidates.sort(key=lambda x: x["distance_km"])
        nearest_rain = rain_candidates[:3]

        # 2. 解析氣象觀測站（O-A0003-001 + O-A0001-001）
        station_map = {}
        for src_label, src_data in (("局屬", a03_data), ("自動", a01_data)):
            st_list = (
                (src_data or {}).get("cwaopendata", {}).get("dataset", {}).get("Station", [])
                if isinstance(src_data, dict)
                else []
            )
            if isinstance(st_list, list):
                for st in st_list:
                    if isinstance(st, dict) and st.get("StationName"):
                        station_map[st["StationName"]] = (src_label, st)

        weather_candidates = []
        for src_label, st in station_map.values():
            geo = st.get("GeoInfo") if isinstance(st.get("GeoInfo"), dict) else {}
            coords = geo.get("Coordinates") if isinstance(geo.get("Coordinates"), list) else []
            wgs = next((c for c in coords if c.get("CoordinateName") == "WGS84"), None) or (
                coords[1] if len(coords) > 1 else (coords[0] if coords else None)
            )
            if not isinstance(wgs, dict):
                continue
            slat = parse_finite_float(wgs.get("StationLatitude"))
            slon = parse_finite_float(wgs.get("StationLongitude"))
            if slat is None or slon is None:
                continue
            dist_km = haversine_meters(lat, lon, slat, slon) / 1000.0
            weather_candidates.append((dist_km, src_label, st, slat, slon))

        weather_candidates.sort(key=lambda x: x[0])
        nearest_weather = []
        for dist_km, src_label, st, slat, slon in weather_candidates[:3]:
            geo = st.get("GeoInfo") or {}
            we = st.get("WeatherElement") or {}
            daily = we.get("DailyExtreme") or {}
            high_info = (daily.get("DailyHigh") or {}).get("TemperatureInfo") or {}
            low_info = (daily.get("DailyLow") or {}).get("TemperatureInfo") or {}

            sname = str(st.get("StationName") or "").strip()
            a02_match = a02_stations_by_name.get(sname) or a02_stations_by_name.get(sname.replace("A", ""))
            rain_1h = rain_3h = rain_24h = rain_2d = rain_3d = None
            rain_source = ""
            if a02_match:
                re_el = a02_match.get("RainfallElement") or {}
                rain_1h = clean_cwa_num((re_el.get("Past1hr") or {}).get("Precipitation"))
                rain_3h = clean_cwa_num((re_el.get("Past3hr") or {}).get("Precipitation"))
                rain_24h = clean_cwa_num((re_el.get("Past24hr") or {}).get("Precipitation"))
                rain_2d = clean_cwa_num((re_el.get("Past2days") or {}).get("Precipitation"))
                rain_3d = clean_cwa_num((re_el.get("Past3days") or {}).get("Precipitation"))
                rain_source = str(a02_match.get("StationName") or "")
            else:
                # 若無同名雨量站，自動配對 3 km 內最近的雨量站補齊雨量
                for rc in rain_candidates[:20]:
                    if haversine_meters(slat, slon, rc["lat"], rc["lon"]) <= 3000.0:
                        rain_1h = rc["rain_1h"]
                        rain_3h = rc["rain_3h"]
                        rain_24h = rc["rain_24h"]
                        rain_2d = rc["rain_2d"]
                        rain_3d = rc["rain_3d"]
                        rain_source = rc["name"]
                        break

            weather_str = str(we.get("Weather") or "").strip()
            if weather_str in ("-99", "-99.0", "-999", ""):
                weather_str = "不明"

            nearest_weather.append(
                {
                    "name": sname,
                    "source_type": src_label,
                    "county": str(geo.get("CountyName") or ""),
                    "town": str(geo.get("TownName") or ""),
                    "distance_km": round(dist_km, 2),
                    "lat": round(slat, 5),
                    "lon": round(slon, 5),
                    "altitude_m": clean_cwa_num(geo.get("StationAltitude")),
                    "obs_time": str((st.get("ObsTime") or {}).get("DateTime") or ""),
                    "weather": weather_str,
                    "temp": clean_cwa_num(we.get("AirTemperature")),
                    "temp_high": clean_cwa_num(high_info.get("AirTemperature")),
                    "temp_low": clean_cwa_num(low_info.get("AirTemperature")),
                    "humidity": clean_cwa_num(we.get("RelativeHumidity")),
                    "wind_speed": clean_cwa_num(we.get("WindSpeed")),
                    "rain_now": clean_cwa_num((we.get("Now") or {}).get("Precipitation")),
                    "rain_1h": rain_1h,
                    "rain_3h": rain_3h,
                    "rain_24h": rain_24h,
                    "rain_2d": rain_2d,
                    "rain_3d": rain_3d,
                    "rain_source": rain_source,
                }
            )

        # 3. 推斷所在縣市鄉鎮，抓取該縣市 3 天逐時 & 1 週鄉鎮預報
        detected_county = ""
        detected_town = ""
        if nearest_weather:
            detected_county = normalize_tw_county(nearest_weather[0].get("county") or "")
            detected_town = str(nearest_weather[0].get("town") or "").strip()
        elif nearest_rain:
            detected_county = normalize_tw_county(nearest_rain[0].get("county") or "")
            detected_town = str(nearest_rain[0].get("town") or "").strip()

        forecast_3d = None
        forecast_7d = None
        if api_key and detected_county in CWA_COUNTY_FORECAST_IDS:
            ds_3d, ds_7d = CWA_COUNTY_FORECAST_IDS[detected_county]
            (f3_raw, _), (f7_raw, _) = await asyncio.gather(
                self.fetch_cwa_rest(ds_3d, ttl_sec=1800),
                self.fetch_cwa_rest(ds_7d, ttl_sec=1800),
            )
            if f3_raw:
                forecast_3d = parse_cwa_township_forecast(f3_raw, lat, lon, detected_town, is_weekly=False)
                attach_open_meteo_precip_to_forecast(forecast_3d, om_data, default_hours=3)
            if f7_raw:
                forecast_7d = parse_cwa_township_forecast(f7_raw, lat, lon, detected_town, is_weekly=True)
                attach_open_meteo_precip_to_forecast(forecast_7d, om_data, default_hours=12)

        # 4. 篩選該縣市相關警特報
        all_alerts = parse_cwa_alerts(alert_data) if alert_data else []
        local_alerts = [
            a for a in all_alerts
            if detected_county and any(normalize_tw_county(c) == detected_county for c in a.get("counties", []))
        ]

        # 5. 解析水利署即時水位站（最近 3 站）
        wra_live_map = {}
        if isinstance(wra_data, list):
            for rec in wra_data:
                if isinstance(rec, dict) and rec.get("stationid"):
                    wra_live_map[str(rec["stationid"]).strip()] = rec

        wra_candidates = []
        for sid, sname, river, slat, slon in WRA_WATER_STATIONS:
            dist_km = haversine_meters(lat, lon, slat, slon) / 1000.0
            live = wra_live_map.get(sid)
            wl_val = parse_finite_float(live.get("waterlevel")) if isinstance(live, dict) else None
            wra_candidates.append(
                {
                    "station_id": sid,
                    "name": sname,
                    "river": river,
                    "distance_km": round(dist_km, 2),
                    "lat": slat,
                    "lon": slon,
                    "water_level_m": round(wl_val, 2) if wl_val is not None else None,
                    "obs_time": str(live.get("datetime") or "") if isinstance(live, dict) else "",
                    "has_live": wl_val is not None,
                }
            )
        wra_candidates.sort(key=lambda x: x["distance_km"])
        # 優先取最近 3 個有即時水位的測站；若無則退回距離最近 3 站
        wra_with_live = [w for w in wra_candidates if w["has_live"]][:3]
        nearest_water_levels = wra_with_live if wra_with_live else wra_candidates[:3]

        risk = evaluate_canyon_rain_risk(nearest_rain, nearest_weather, local_alerts)
        cloud_profile = parse_open_meteo_cloud_profile(om_data) if om_data else []
        om_hourly_precip, om_daily_precip = extract_open_meteo_precip_maps(om_data)
        om_hourly_snow, om_daily_snow, om_max_snow_depth_cm = extract_open_meteo_snow_maps(om_data)

        cwa_errors = [e for e in (a03_err, a01_err, a02_err) if e and e != "尚未設定 CWA_API_KEY"]

        return json_response(
            {
                "ok": True,
                "cwa_configured": bool(api_key),
                "open_meteo_model": model_key,
                "query": {"lat": round(lat, 5), "lon": round(lon, 5)},
                "location_hint": {
                    "county": detected_county,
                    "town": detected_town,
                },
                "risk": risk,
                "local_alerts": local_alerts,
                "weather_stations": nearest_weather,
                "rain_stations": nearest_rain,
                "water_levels": nearest_water_levels,
                "forecast_3d": forecast_3d,
                "forecast_7d": forecast_7d,
                "cloud_profile": cloud_profile,
                "open_meteo_hourly_precip": om_hourly_precip,
                "open_meteo_daily_precip": om_daily_precip,
                "open_meteo_hourly_snow": om_hourly_snow,
                "open_meteo_daily_snow": om_daily_snow,
                "open_meteo_max_snow_depth_cm": om_max_snow_depth_cm,
                "warnings": {
                    "cwa": cwa_errors[0] if cwa_errors else "",
                    "wra": wra_err or "",
                    "open_meteo": om_err or "",
                },
            }
        )

    async def handle_weather_search_places(self, request):
        user, err = await self.require_login(request)
        if err:
            return err
        rl_err = await self._check_weather_rate_limit(request, user)
        if rl_err:
            return rl_err

        qs = parse_qs(urlparse(request.url).query)
        q = (qs.get("q") or [""])[0].strip()
        if len(q) < 1 or len(q) > 80:
            return json_response({"ok": True, "results": []})

        results = []
        seen_keys = set()

        def add_result(name, subtitle, lat, lon, source):
            r_lat = round(float(lat), 5)
            r_lon = round(float(lon), 5)
            key = f"{name}:{round(r_lat, 3)}:{round(r_lon, 3)}"
            if key in seen_keys:
                return
            seen_keys.add(key)
            results.append(
                {
                    "name": name,
                    "subtitle": subtitle,
                    "lat": r_lat,
                    "lon": r_lon,
                    "source": source,
                }
            )

        # 1. 搜尋站內路段地標（segment_landmarks）與眾包軌跡中心點（segment_tracks）
        like_q = f"%{q}%"
        try:
            lm_rows = rows_to_list(
                await self.env.DB.prepare(
                    """
                    SELECT name, route_name, lat, lon, ele_m
                    FROM segment_landmarks
                    WHERE name LIKE ? OR route_name LIKE ?
                    ORDER BY updated_at DESC
                    LIMIT 6
                    """
                ).bind(like_q, like_q).all()
            )
            for r in lm_rows:
                sub = r.get("route_name") or (f"海拔 {int(round(float(r.get('ele_m') or 0)))}m" if r.get("ele_m") else "站內地標")
                add_result(r["name"], sub, r["lat"], r["lon"], "站內地標")

            trk_rows = rows_to_list(
                await self.env.DB.prepare(
                    """
                    SELECT title, route_name, min_lat, max_lat, min_lon, max_lon
                    FROM segment_tracks
                    WHERE title LIKE ? OR route_name LIKE ?
                    ORDER BY created_at DESC
                    LIMIT 5
                    """
                ).bind(like_q, like_q).all()
            )
            for r in trk_rows:
                clat = (float(r["min_lat"]) + float(r["max_lat"])) / 2.0
                clon = (float(r["min_lon"]) + float(r["max_lon"])) / 2.0
                add_result(r["title"], r.get("route_name") or "站內實測軌跡", clat, clon, "站內軌跡")
        except Exception:
            pass

        # 2. 透過 OpenStreetMap Nominatim 查詢台灣地名（伺服器端代理，避免 CORS）
        if len(q) >= 2:
            nom_url = (
                "https://nominatim.openstreetmap.org/search"
                f"?format=json&countrycodes=tw&accept-language=zh-TW&limit=6&q={quote(q)}"
            )
            nom_data, _ = await fetch_json_cached(
                nom_url,
                f"osm:{q.lower()}",
                ttl_sec=600,
                headers={"User-Agent": "CanyonCrest/1.0 (https://canyon-crest.tw-outdoor.workers.dev)"},
            )
            if isinstance(nom_data, list):
                for item in nom_data:
                    if not isinstance(item, dict):
                        continue
                    lat = parse_finite_float(item.get("lat"))
                    lon = parse_finite_float(item.get("lon"))
                    if lat is None or lon is None:
                        continue
                    disp = str(item.get("display_name") or "").strip()
                    parts = [p.strip() for p in disp.split(",") if p.strip()]
                    short_name = str(item.get("name") or (parts[0] if parts else q)).strip()
                    sub = " · ".join(parts[1:4]) if len(parts) > 1 else "台灣地名"
                    add_result(short_name, sub, lat, lon, "OSM 地名")

        return json_response({"ok": True, "results": results[:12]})

    async def _list_user_weather_history(self, user_id: str) -> list:
        rows = rows_to_list(
            await self.env.DB.prepare(
                """
                SELECT id, label, lat, lon, updated_at
                FROM user_weather_history
                WHERE user_id = ?
                ORDER BY updated_at DESC
                LIMIT 5
                """
            ).bind(user_id).all()
        )
        return [
            {
                "id": r["id"],
                "label": r["label"],
                "lat": round(float(r["lat"]), 5),
                "lon": round(float(r["lon"]), 5),
                "updated_at": r.get("updated_at") or "",
            }
            for r in rows
        ]

    async def handle_weather_history_list(self, request):
        user, err = await self.require_login(request)
        if err:
            return err
        if user["role"] == "guest":
            return json_response({"ok": True, "history": []})
        history = await self._list_user_weather_history(user["id"])
        return json_response({"ok": True, "history": history})

    async def handle_weather_history_save(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        lat = parse_finite_float(body.get("lat"))
        lon = parse_finite_float(body.get("lon"))
        if lat is None or lon is None or not (18.0 <= lat <= 28.0) or not (117.0 <= lon <= 125.0):
            return json_response({"ok": False, "error": "座標超出台灣有效範圍"}, 400)

        label = str(body.get("label") or "").strip()[:48]
        if not label:
            label = f"{lat:.4f}, {lon:.4f}"

        existing_rows = await self._list_user_weather_history(user["id"])
        match_id = None
        for row in existing_rows:
            if row["label"] == label or (
                abs(row["lat"] - lat) < 0.0015 and abs(row["lon"] - lon) < 0.0015
            ):
                match_id = row["id"]
                break

        if match_id:
            await self.env.DB.prepare(
                """
                UPDATE user_weather_history
                SET label = ?, lat = ?, lon = ?, updated_at = datetime('now', '+8 hours')
                WHERE id = ? AND user_id = ?
                """
            ).bind(label, round(lat, 5), round(lon, 5), match_id, user["id"]).run()
        else:
            new_id = secrets.token_hex(16)
            await self.env.DB.prepare(
                """
                INSERT INTO user_weather_history (id, user_id, label, lat, lon, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now', '+8 hours'))
                """
            ).bind(new_id, user["id"], label, round(lat, 5), round(lon, 5)).run()

            # 只保留最新 5 筆查詢紀錄
            await self.env.DB.prepare(
                """
                DELETE FROM user_weather_history
                WHERE user_id = ?
                  AND id NOT IN (
                    SELECT id FROM user_weather_history
                    WHERE user_id = ?
                    ORDER BY updated_at DESC
                    LIMIT 5
                  )
                """
            ).bind(user["id"], user["id"]).run()

        history = await self._list_user_weather_history(user["id"])
        return json_response({"ok": True, "history": history})

    async def handle_weather_history_delete(self, request, history_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self.env.DB.prepare(
            "DELETE FROM user_weather_history WHERE id = ? AND user_id = ?"
        ).bind(history_id, user["id"]).run()
        history = await self._list_user_weather_history(user["id"])
        return json_response({"ok": True, "history": history})

    # ===== 個人資訊與大頭照 API =====
    async def handle_profile_get(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        row = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT avatar_r2_key, real_name, gender, birth_date, nationality, id_number,
                       email, phone, address,
                       emergency_contact_name, emergency_contact_relation, emergency_contact_phone,
                       blood_type, medical_note, safety_note,
                       updated_at AS profile_updated_at
                FROM user_profiles
                WHERE user_id = ?
                LIMIT 1
                """
            ).bind(user["id"]).first()
        ) or {}

        profile = build_profile_dict(row)
        profile["display_name"] = user["display_name"]
        profile["username"] = user["username"]
        return json_response(
            {"ok": True, "user": public_user(user), "profile": profile}
        )

    async def handle_profile_update(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        new_display_name = str(body.get("display_name", "")).strip()
        if not (1 <= len(new_display_name) <= 30):
            return json_response({"ok": False, "error": "暱稱需為 1～30 字"}, 400)

        cleaned = {}
        for field_key, label, max_len in PROFILE_FIELD_SPECS:
            raw_val = body.get(field_key, "")
            val = "" if raw_val is None else str(raw_val).strip()
            if len(val) > max_len:
                return json_response(
                    {"ok": False, "error": f"「{label}」最多 {max_len} 字"}, 400
                )
            cleaned[field_key] = val

        if cleaned["gender"] not in ALLOWED_GENDERS:
            return json_response({"ok": False, "error": "性別選項無效"}, 400)
        if cleaned["blood_type"] not in ALLOWED_BLOOD_TYPES:
            return json_response({"ok": False, "error": "血型選項無效"}, 400)
        if cleaned["birth_date"] and not DATE_YYYY_MM_DD_RE.match(cleaned["birth_date"]):
            return json_response(
                {"ok": False, "error": "出生年月日格式需為 YYYY-MM-DD"}, 400
            )
        if cleaned["email"]:
            em = cleaned["email"]
            if any(ch.isspace() for ch in em) or "@" not in em or "." not in em.split("@", 1)[1]:
                return json_response({"ok": False, "error": "Email 格式不正確"}, 400)

        old_profile_row = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT avatar_r2_key, real_name, gender, birth_date, nationality, id_number,
                       email, phone, address,
                       emergency_contact_name, emergency_contact_relation, emergency_contact_phone,
                       blood_type, medical_note, safety_note
                FROM user_profiles
                WHERE user_id = ?
                LIMIT 1
                """
            ).bind(user["id"]).first()
        ) or {}

        old_display_name = str(user["display_name"] or "")
        changes = []
        name_changed = new_display_name != old_display_name
        if name_changed:
            changes.append(
                {
                    "field": "display_name",
                    "label": "暱稱",
                    "old": old_display_name,
                    "new": new_display_name,
                }
            )

        for field_key, label, _ in PROFILE_FIELD_SPECS:
            old_val = str(old_profile_row.get(field_key) or "")
            new_val = cleaned[field_key]
            if new_val != old_val:
                changes.append(
                    {
                        "field": field_key,
                        "label": label,
                        "old": old_val,
                        "new": new_val,
                    }
                )

        if name_changed:
            await self.env.DB.prepare(
                """
                UPDATE users
                SET display_name = ?, updated_at = datetime('now', '+8 hours')
                WHERE id = ?
                """
            ).bind(new_display_name, user["id"]).run()

        avatar_r2_key = str(old_profile_row.get("avatar_r2_key") or "")
        await self.env.DB.prepare(
            """
            INSERT INTO user_profiles (
              user_id, avatar_r2_key, real_name, gender, birth_date, nationality, id_number,
              email, phone, address,
              emergency_contact_name, emergency_contact_relation, emergency_contact_phone,
              blood_type, medical_note, safety_note, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '+8 hours'))
            ON CONFLICT(user_id) DO UPDATE SET
              real_name = excluded.real_name,
              gender = excluded.gender,
              birth_date = excluded.birth_date,
              nationality = excluded.nationality,
              id_number = excluded.id_number,
              email = excluded.email,
              phone = excluded.phone,
              address = excluded.address,
              emergency_contact_name = excluded.emergency_contact_name,
              emergency_contact_relation = excluded.emergency_contact_relation,
              emergency_contact_phone = excluded.emergency_contact_phone,
              blood_type = excluded.blood_type,
              medical_note = excluded.medical_note,
              safety_note = excluded.safety_note,
              updated_at = datetime('now', '+8 hours')
            """
        ).bind(
            user["id"],
            avatar_r2_key,
            cleaned["real_name"],
            cleaned["gender"],
            cleaned["birth_date"],
            cleaned["nationality"],
            cleaned["id_number"],
            cleaned["email"],
            cleaned["phone"],
            cleaned["address"],
            cleaned["emergency_contact_name"],
            cleaned["emergency_contact_relation"],
            cleaned["emergency_contact_phone"],
            cleaned["blood_type"],
            cleaned["medical_note"],
            cleaned["safety_note"],
        ).run()

        if changes:
            log_id = secrets.token_hex(16)
            await self.env.DB.prepare(
                """
                INSERT INTO user_profile_logs (
                  id, user_id, username, old_display_name, new_display_name, changes_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """
            ).bind(
                log_id,
                user["id"],
                user["username"],
                old_display_name if name_changed else "",
                new_display_name if name_changed else "",
                json.dumps(changes, ensure_ascii=False),
            ).run()

        updated_user = dict(user)
        updated_user["display_name"] = new_display_name
        updated_user["avatar_r2_key"] = avatar_r2_key

        saved_row = dict(cleaned)
        saved_row["avatar_r2_key"] = avatar_r2_key
        profile_out = build_profile_dict(saved_row)
        profile_out["display_name"] = new_display_name
        profile_out["username"] = user["username"]

        return json_response(
            {
                "ok": True,
                "changed": len(changes) > 0,
                "user": public_user(updated_user),
                "profile": profile_out,
            }
        )

    async def handle_profile_upload_avatar(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response(
                {"ok": False, "error": "尚未在 wrangler.jsonc 設定 MEDIA (R2) 儲存空間"}, 500
            )

        buf, content_type, ext, img_err = await self._read_and_validate_image_upload(
            request,
            MAX_AVATAR_BYTES,
            "大頭照壓縮後須小於 512 KB",
            "大頭照僅支援真實 WebP、JPG、PNG 圖片格式",
        )
        if img_err:
            return img_err

        old_row = row_to_dict(
            await self.env.DB.prepare(
                "SELECT avatar_r2_key FROM user_profiles WHERE user_id = ? LIMIT 1"
            ).bind(user["id"]).first()
        ) or {}
        old_key = str(old_row.get("avatar_r2_key") or "")

        new_key = f"avatars/{user['id']}/{secrets.token_hex(16)}.{ext}"
        await bucket.put(
            new_key,
            buf,
            to_js_obj({"httpMetadata": {"contentType": content_type}}),
        )

        await self.env.DB.prepare(
            """
            INSERT INTO user_profiles (user_id, avatar_r2_key, updated_at)
            VALUES (?, ?, datetime('now', '+8 hours'))
            ON CONFLICT(user_id) DO UPDATE SET
              avatar_r2_key = excluded.avatar_r2_key,
              updated_at = datetime('now', '+8 hours')
            """
        ).bind(user["id"], new_key).run()

        if old_key and old_key != new_key and old_key.startswith("avatars/") and ".." not in old_key:
            try:
                await bucket.delete(old_key)
            except Exception:
                pass

        await self.env.DB.prepare(
            """
            INSERT INTO user_profile_logs (
              id, user_id, username, old_display_name, new_display_name, changes_json
            )
            VALUES (?, ?, ?, '', '', ?)
            """
        ).bind(
            secrets.token_hex(16),
            user["id"],
            user["username"],
            json.dumps(
                [
                    {
                        "field": "avatar",
                        "label": "個人大頭照",
                        "old": "舊頭貼" if old_key else "",
                        "new": "已更新頭貼",
                    }
                ],
                ensure_ascii=False,
            ),
        ).run()

        updated_user = dict(user)
        updated_user["avatar_r2_key"] = new_key
        return json_response(
            {
                "ok": True,
                "avatar_url": avatar_url_from_key(new_key),
                "user": public_user(updated_user),
            },
            status=201,
        )

    async def handle_profile_delete_avatar(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        old_row = row_to_dict(
            await self.env.DB.prepare(
                "SELECT avatar_r2_key FROM user_profiles WHERE user_id = ? LIMIT 1"
            ).bind(user["id"]).first()
        ) or {}
        old_key = str(old_row.get("avatar_r2_key") or "")

        if old_key:
            bucket = self.get_media_bucket()
            if bucket is not None and old_key.startswith("avatars/") and ".." not in old_key:
                try:
                    await bucket.delete(old_key)
                except Exception:
                    pass
            await self.env.DB.prepare(
                """
                UPDATE user_profiles
                SET avatar_r2_key = '', updated_at = datetime('now', '+8 hours')
                WHERE user_id = ?
                """
            ).bind(user["id"]).run()

            await self.env.DB.prepare(
                """
                INSERT INTO user_profile_logs (
                  id, user_id, username, old_display_name, new_display_name, changes_json
                )
                VALUES (?, ?, ?, '', '', ?)
                """
            ).bind(
                secrets.token_hex(16),
                user["id"],
                user["username"],
                json.dumps(
                    [
                        {
                            "field": "avatar",
                            "label": "個人大頭照",
                            "old": "原頭貼",
                            "new": "已移除",
                        }
                    ],
                    ensure_ascii=False,
                ),
            ).run()

        updated_user = dict(user)
        updated_user["avatar_r2_key"] = ""
        return json_response(
            {"ok": True, "avatar_url": "", "user": public_user(updated_user)}
        )

    async def handle_profile_get_avatar(self, request, avatar_key: str):
        _, err = await self.require_login(request)
        if err:
            return err

        if not avatar_key.startswith("avatars/") or ".." in avatar_key:
            return json_response({"ok": False, "error": "無效的頭貼路徑"}, 400)

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        obj = await bucket.get(avatar_key)
        if is_nullish(obj):
            return json_response({"ok": False, "error": "找不到頭貼"}, 404)

        content_type = "image/webp"
        http_meta = getattr(obj, "httpMetadata", None)
        if not is_nullish(http_meta):
            meta_ct = getattr(http_meta, "contentType", None)
            if not is_nullish(meta_ct) and str(meta_ct):
                content_type = str(meta_ct)

        return JsResponse.new(
            obj.body,
            to_js_obj(
                {
                    "status": 200,
                    "headers": {
                        "Content-Type": content_type,
                        "Cache-Control": "private, max-age=31536000, immutable",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                    },
                }
            ),
        )

    # ===== 管理者後台 API =====
    async def handle_admin_list_users(self, request):
        _, err = await self.require_admin(request)
        if err:
            return err

        result = await self.env.DB.prepare(
            """
            SELECT u.id, u.username, u.display_name, u.referral_source, u.join_reason,
                   u.register_ip, u.register_location, u.register_user_agent,
                   u.last_login_ip, u.last_login_at,
                   u.role, u.status, u.is_super_admin, u.created_at, u.updated_at,
                   COALESCE(p.avatar_r2_key, '') AS avatar_r2_key,
                   COALESCE(p.real_name, '') AS real_name,
                   COALESCE(p.gender, '') AS gender,
                   COALESCE(p.birth_date, '') AS birth_date,
                   COALESCE(p.nationality, '') AS nationality,
                   COALESCE(p.id_number, '') AS id_number,
                   COALESCE(p.email, '') AS email,
                   COALESCE(p.phone, '') AS phone,
                   COALESCE(p.address, '') AS address,
                   COALESCE(p.emergency_contact_name, '') AS emergency_contact_name,
                   COALESCE(p.emergency_contact_relation, '') AS emergency_contact_relation,
                   COALESCE(p.emergency_contact_phone, '') AS emergency_contact_phone,
                   COALESCE(p.blood_type, '') AS blood_type,
                   COALESCE(p.medical_note, '') AS medical_note,
                   COALESCE(p.safety_note, '') AS safety_note,
                   COALESCE(p.updated_at, '') AS profile_updated_at
            FROM users u
            LEFT JOIN user_profiles p ON p.user_id = u.id
            ORDER BY
              CASE u.status
                WHEN 'pending' THEN 0
                WHEN 'approved' THEN 1
                ELSE 2
              END,
              u.created_at DESC
            """
        ).all()
        raw_users = rows_to_list(result)

        logs_result = await self.env.DB.prepare(
            """
            SELECT user_id, old_display_name, new_display_name, created_at
            FROM user_profile_logs
            ORDER BY created_at DESC
            """
        ).all()
        log_rows = rows_to_list(logs_result)

        change_counts = {}
        nick_change_counts = {}
        past_nicks_map = {}
        for lr in log_rows:
            uid = lr.get("user_id")
            if not uid:
                continue
            change_counts[uid] = change_counts.get(uid, 0) + 1
            old_dn = str(lr.get("old_display_name") or "").strip()
            new_dn = str(lr.get("new_display_name") or "").strip()
            if old_dn and old_dn != new_dn:
                nick_change_counts[uid] = nick_change_counts.get(uid, 0) + 1
                arr = past_nicks_map.setdefault(uid, [])
                if old_dn not in arr:
                    arr.append(old_dn)

        users = []
        for u in raw_users:
            uid = u["id"]
            profile = build_profile_dict(u)
            has_profile = any(
                bool(profile.get(k))
                for k, _, _ in PROFILE_FIELD_SPECS
            )
            cur_dn = str(u.get("display_name") or "").strip()
            prev_nicks = [n for n in past_nicks_map.get(uid, []) if n != cur_dn]
            users.append(
                {
                    "id": uid,
                    "username": u["username"],
                    "display_name": u["display_name"],
                    "avatar_url": profile["avatar_url"],
                    "referral_source": u.get("referral_source") or "",
                    "join_reason": u.get("join_reason") or "",
                    "register_ip": u.get("register_ip") or "",
                    "register_location": u.get("register_location") or "",
                    "register_user_agent": u.get("register_user_agent") or "",
                    "last_login_ip": u.get("last_login_ip") or "",
                    "last_login_at": u.get("last_login_at") or "",
                    "role": u.get("role") or "member",
                    "status": u.get("status") or "pending",
                    "is_super_admin": bool(u.get("is_super_admin")),
                    "created_at": u.get("created_at") or "",
                    "updated_at": u.get("updated_at") or "",
                    "profile": profile,
                    "has_profile": has_profile,
                    "profile_change_count": change_counts.get(uid, 0),
                    "nickname_change_count": nick_change_counts.get(uid, 0),
                    "previous_display_names": prev_nicks,
                }
            )
        return json_response({"ok": True, "users": users})

    async def _get_admin_profile_logs_last_seen(self, admin_user_id: str) -> str:
        await self._ensure_app_settings_table()
        setting_key = f"admin_profile_logs_seen:{admin_user_id}"
        row = row_to_dict(
            await self.env.DB.prepare(
                "SELECT value_json FROM app_settings WHERE key = ? LIMIT 1"
            )
            .bind(setting_key)
            .first()
        )
        if not row:
            return ""
        parsed = safe_json_loads(row.get("value_json"), {})
        if isinstance(parsed, dict):
            return str(parsed.get("last_seen_at") or "").strip()
        return ""

    async def handle_admin_profile_logs(self, request):
        admin_user, err = await self.require_admin(request)
        if err:
            return err

        qs = parse_qs(urlparse(request.url).query)
        target_user_id = (qs.get("user_id") or [""])[0].strip()
        nickname_only = (qs.get("nickname_only") or [""])[0].strip().lower() in ("1", "true")

        last_seen_at = await self._get_admin_profile_logs_last_seen(admin_user["id"])

        where_parts = []
        params = []
        if target_user_id:
            where_parts.append("l.user_id = ?")
            params.append(target_user_id)
        if nickname_only:
            where_parts.append("l.old_display_name <> '' AND l.old_display_name <> l.new_display_name")

        where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
        sql = f"""
            SELECT l.id, l.user_id, l.username,
                   l.old_display_name, l.new_display_name, l.changes_json, l.created_at,
                   COALESCE(u.display_name, '') AS current_display_name,
                   COALESCE(p.avatar_r2_key, '') AS avatar_r2_key
            FROM user_profile_logs l
            LEFT JOIN users u ON u.id = l.user_id
            LEFT JOIN user_profiles p ON p.user_id = l.user_id
            {where_sql}
            ORDER BY l.created_at DESC
            LIMIT 200
        """
        stmt = self.env.DB.prepare(sql)
        if params:
            stmt = stmt.bind(*params)
        result = await stmt.all()
        rows = rows_to_list(result)

        logs = []
        unread_count = 0
        for r in rows:
            old_dn = str(r.get("old_display_name") or "")
            new_dn = str(r.get("new_display_name") or "")
            created_at = str(r.get("created_at") or "")
            is_unread = bool(created_at and (not last_seen_at or created_at > last_seen_at))
            if is_unread:
                unread_count += 1
            logs.append(
                {
                    "id": r["id"],
                    "user_id": r["user_id"],
                    "username": r.get("username") or "",
                    "current_display_name": r.get("current_display_name") or "",
                    "avatar_url": avatar_url_from_key(r.get("avatar_r2_key") or ""),
                    "old_display_name": old_dn,
                    "new_display_name": new_dn,
                    "nickname_changed": bool(old_dn and old_dn != new_dn),
                    "changes": safe_json_loads(r.get("changes_json"), []),
                    "created_at": created_at,
                    "is_unread": is_unread,
                }
            )
        return json_response(
            {
                "ok": True,
                "logs": logs,
                "last_seen_at": last_seen_at,
                "unread_count": unread_count,
            }
        )

    async def handle_admin_profile_logs_mark_read(self, request):
        admin_user, err = await self.require_admin(request)
        if err:
            return err

        await self._ensure_app_settings_table()
        latest_row = row_to_dict(
            await self.env.DB.prepare(
                "SELECT MAX(created_at) AS max_created_at FROM user_profile_logs"
            ).first()
        )
        max_log_at = str((latest_row or {}).get("max_created_at") or "").strip()
        now_tw = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S")
        seen_at = max(max_log_at, now_tw) if max_log_at else now_tw

        setting_key = f"admin_profile_logs_seen:{admin_user['id']}"
        await (
            self.env.DB.prepare(
                """
                INSERT INTO app_settings (key, value_json, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """
            )
            .bind(
                setting_key,
                json.dumps({"last_seen_at": seen_at}, ensure_ascii=False),
                admin_user["id"],
                now_tw,
            )
            .run()
        )
        return json_response(
            {
                "ok": True,
                "last_seen_at": seen_at,
                "unread_count": 0,
            }
        )

    async def handle_admin_update_status(self, request):
        _, err = await self.require_admin(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        target_id = str(body.get("user_id", "")).strip()
        next_status = str(body.get("status", "")).strip()

        if not target_id or next_status not in ALLOWED_STATUSES:
            return json_response({"ok": False, "error": "無效的狀態參數"}, 400)

        row = await self.env.DB.prepare(
            "SELECT id, is_super_admin FROM users WHERE id = ? LIMIT 1"
        ).bind(target_id).first()
        target = row_to_dict(row)
        if target is None:
            return json_response({"ok": False, "error": "找不到該會員"}, 404)
        if target["is_super_admin"]:
            return json_response({"ok": False, "error": "最高權限帳號不可變更狀態"}, 403)

        await self.env.DB.prepare(
            """
            UPDATE users
            SET status = ?, updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(next_status, target_id).run()

        if next_status != "approved":
            await self.env.DB.prepare(
                "DELETE FROM sessions WHERE user_id = ?"
            ).bind(target_id).run()

        return json_response({"ok": True, "message": "已更新帳號狀態"})

    async def handle_admin_update_permission(self, request):
        admin_user, err = await self.require_admin(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        target_id = str(body.get("user_id", "")).strip()
        permission = str(body.get("permission", "")).strip().lower()

        if not target_id or permission not in ALLOWED_PERMISSIONS:
            return json_response({"ok": False, "error": "無效的權限選項"}, 400)

        row = await self.env.DB.prepare(
            "SELECT id, role, status, is_super_admin FROM users WHERE id = ? LIMIT 1"
        ).bind(target_id).first()
        target = row_to_dict(row)
        if target is None:
            return json_response({"ok": False, "error": "找不到該會員"}, 404)
        if target["is_super_admin"]:
            return json_response({"ok": False, "error": "最高管理者帳號不可變更權限"}, 403)
        if target["id"] == admin_user["id"]:
            return json_response({"ok": False, "error": "不可修改目前登入帳號自己的權限"}, 403)

        if permission == "suspended":
            next_role = "member"
            next_status = "rejected"
        else:
            next_role = permission
            next_status = "approved"

        await self.env.DB.prepare(
            """
            UPDATE users
            SET role = ?, status = ?, updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(next_role, next_status, target_id).run()

        if next_status != "approved":
            await self.env.DB.prepare(
                "DELETE FROM sessions WHERE user_id = ?"
            ).bind(target_id).run()

        label_map = {
            "admin": "管理員",
            "member": "一般會員",
            "guest": "遊客（唯讀）",
            "suspended": "停權",
        }
        return json_response(
            {
                "ok": True,
                "role": next_role,
                "status": next_status,
                "permission": permission,
                "message": f"已將會員權限更新為「{label_map[permission]}」",
            }
        )

    async def handle_admin_reset_password(self, request):
        admin_user, err = await self.require_admin(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        target_id = str(body.get("user_id", "")).strip()
        new_password = str(body.get("new_password", ""))

        if not target_id or not (8 <= len(new_password) <= 128):
            return json_response({"ok": False, "error": "新密碼長度需為 8～128 字元"}, 400)

        row = await self.env.DB.prepare(
            "SELECT id, is_super_admin FROM users WHERE id = ? LIMIT 1"
        ).bind(target_id).first()
        target = row_to_dict(row)
        if target is None:
            return json_response({"ok": False, "error": "找不到該會員"}, 404)
        if target["is_super_admin"] and target["id"] != admin_user["id"]:
            return json_response({"ok": False, "error": "不可修改最高權限帳號密碼"}, 403)

        pw_hash = await hash_password(new_password)
        await self.env.DB.prepare(
            """
            UPDATE users
            SET password_hash = ?, updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(pw_hash, target_id).run()

        await self.env.DB.prepare(
            "DELETE FROM sessions WHERE user_id = ?"
        ).bind(target_id).run()

        return json_response({"ok": True, "message": "密碼已重設，對方需重新登入"})

    # ===== GPX 共享紀錄庫與 R2 圖檔 API =====
    async def handle_gpx_upload_image(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response(
                {"ok": False, "error": "尚未在 wrangler.jsonc 設定 MEDIA (R2) 儲存空間"}, 500
            )

        buf, content_type, ext, img_err = await self._read_and_validate_image_upload(
            request,
            MAX_IMAGE_BYTES,
            "單張圖片不可為空且須小於 5 MB",
        )
        if img_err:
            return img_err

        key = f"gpx/images/{user['id']}/{secrets.token_hex(16)}.{ext}"
        await bucket.put(
            key,
            buf,
            to_js_obj({"httpMetadata": {"contentType": content_type}}),
        )
        return json_response(
            {"ok": True, "key": key, "url": f"/api/gpx/media/{key}"},
            status=201,
        )

    async def handle_gpx_get_media(self, request, media_key: str):
        _, err = await self.require_login(request)
        if err:
            return err

        if not media_key.startswith("gpx/images/") or ".." in media_key:
            return json_response({"ok": False, "error": "無效的圖片路徑"}, 400)

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        obj = await bucket.get(media_key)
        if is_nullish(obj):
            return json_response({"ok": False, "error": "找不到圖片"}, 404)

        content_type = "image/webp"
        http_meta = getattr(obj, "httpMetadata", None)
        if not is_nullish(http_meta):
            meta_ct = getattr(http_meta, "contentType", None)
            if not is_nullish(meta_ct) and str(meta_ct):
                content_type = str(meta_ct)

        return JsResponse.new(
            obj.body,
            to_js_obj(
                {
                    "status": 200,
                    "headers": {
                        "Content-Type": content_type,
                        "Cache-Control": "private, max-age=31536000, immutable",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                    },
                }
            ),
        )

    async def handle_gpx_list_records(self, request):
        user, err = await self.require_login(request)
        if err:
            return err

        result = await self.env.DB.prepare(
            """
            SELECT r.id, r.user_id, r.title, r.description,
                   r.stats_json, r.photo_count, r.distance_km, r.ascent_m,
                   r.created_at, r.updated_at,
                   u.display_name AS author_name, u.username AS author_username
            FROM gpx_records r
            JOIN users u ON u.id = r.user_id
            ORDER BY r.updated_at DESC, r.created_at DESC
            """
        ).all()
        rows = rows_to_list(result)
        records = []
        for r in rows:
            stats = safe_json_loads(r.get("stats_json"), {})
            records.append(
                {
                    "id": r["id"],
                    "user_id": r["user_id"],
                    "title": r["title"],
                    "description": r.get("description") or "",
                    "author_name": r.get("author_name") or "未知會員",
                    "author_username": r.get("author_username") or "",
                    "stats": stats,
                    "photo_count": int(r.get("photo_count") or 0),
                    "distance_km": float(r.get("distance_km") or 0),
                    "ascent_m": float(r.get("ascent_m") or 0),
                    "descent_m": extract_descent_m(stats),
                    "created_at": r.get("created_at") or "",
                    "updated_at": r.get("updated_at") or "",
                    "is_mine": r["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, r["user_id"]),
                }
            )
        return json_response({"ok": True, "records": records})

    async def handle_gpx_get_record(self, request, record_id: str):
        user, err = await self.require_login(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        row = await self.env.DB.prepare(
            """
            SELECT r.*, u.display_name AS author_name, u.username AS author_username
            FROM gpx_records r
            JOIN users u ON u.id = r.user_id
            WHERE r.id = ?
            LIMIT 1
            """
        ).bind(record_id).first()
        rec = row_to_dict(row)
        if rec is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡紀錄"}, 404)

        gpx_obj = await bucket.get(rec["gpx_r2_key"])
        if is_nullish(gpx_obj):
            return json_response({"ok": False, "error": "找不到對應的 GPX 軌跡檔案"}, 404)

        gpx_xml = str(await gpx_obj.text())
        stats = safe_json_loads(rec.get("stats_json"), {})
        return json_response(
            {
                "ok": True,
                "record": {
                    "id": rec["id"],
                    "user_id": rec["user_id"],
                    "title": rec["title"],
                    "description": rec.get("description") or "",
                    "author_name": rec.get("author_name") or "未知會員",
                    "author_username": rec.get("author_username") or "",
                    "stats": stats,
                    "waypoints": safe_json_loads(rec.get("waypoints_json"), []),
                    "annotations": safe_json_loads(rec.get("annotations_json"), []),
                    "photo_count": int(rec.get("photo_count") or 0),
                    "distance_km": float(rec.get("distance_km") or 0),
                    "ascent_m": float(rec.get("ascent_m") or 0),
                    "descent_m": extract_descent_m(stats),
                    "created_at": rec.get("created_at") or "",
                    "updated_at": rec.get("updated_at") or "",
                    "is_mine": rec["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, rec["user_id"]),
                    "gpx_xml": gpx_xml,
                },
            }
        )

    async def handle_gpx_create_record(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response(
                {"ok": False, "error": "尚未在 wrangler.jsonc 設定 MEDIA (R2) 儲存空間"}, 500
            )

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        description = str(body.get("description", "")).strip()[:1000]
        gpx_xml = str(body.get("gpx_xml", ""))
        stats = body.get("stats") if isinstance(body.get("stats"), dict) else {}
        waypoints = body.get("waypoints") if isinstance(body.get("waypoints"), list) else []
        annotations = body.get("annotations") if isinstance(body.get("annotations"), list) else []
        image_keys = sanitize_image_keys(body.get("image_keys"))

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "路線名稱需為 1～100 字"}, 400)
        if not gpx_xml or len(gpx_xml.encode("utf-8")) > MAX_GPX_BYTES:
            return json_response({"ok": False, "error": "GPX 檔案內容無效或超過大小上限"}, 400)

        record_id = secrets.token_hex(16)
        gpx_key = f"gpx/tracks/{record_id}.gpx"
        await bucket.put(
            gpx_key,
            gpx_xml,
            to_js_obj({"httpMetadata": {"contentType": "application/gpx+xml; charset=utf-8"}}),
        )

        photo_count = count_photos(waypoints, annotations)
        distance_km = float(stats.get("totalDistanceKm") or 0)
        ascent_m = float(stats.get("totalAscent") or 0)

        await self.env.DB.prepare(
            """
            INSERT INTO gpx_records (
              id, user_id, title, description, gpx_r2_key,
              stats_json, waypoints_json, annotations_json, image_keys_json,
              photo_count, distance_km, ascent_m
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            record_id,
            user["id"],
            title,
            description,
            gpx_key,
            json.dumps(stats, ensure_ascii=False),
            json.dumps(waypoints, ensure_ascii=False),
            json.dumps(annotations, ensure_ascii=False),
            json.dumps(image_keys, ensure_ascii=False),
            photo_count,
            distance_km,
            ascent_m,
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT created_at, updated_at FROM gpx_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": user["id"],
                    "title": title,
                    "description": description,
                    "author_name": user["display_name"],
                    "author_username": user["username"],
                    "stats": stats,
                    "photo_count": photo_count,
                    "distance_km": distance_km,
                    "ascent_m": ascent_m,
                    "descent_m": extract_descent_m(stats),
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                    "is_mine": True,
                    "can_edit": True,
                },
            },
            status=201,
        )

    async def handle_gpx_update_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT r.*, u.display_name AS author_name, u.username AS author_username
                FROM gpx_records r
                JOIN users u ON u.id = r.user_id
                WHERE r.id = ?
                LIMIT 1
                """
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以修改此紀錄"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        description = str(body.get("description", "")).strip()[:1000]
        gpx_xml = str(body.get("gpx_xml", ""))
        stats = body.get("stats") if isinstance(body.get("stats"), dict) else {}
        waypoints = body.get("waypoints") if isinstance(body.get("waypoints"), list) else []
        annotations = body.get("annotations") if isinstance(body.get("annotations"), list) else []
        new_image_keys = sanitize_image_keys(body.get("image_keys"))

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "路線名稱需為 1～100 字"}, 400)
        if not gpx_xml or len(gpx_xml.encode("utf-8")) > MAX_GPX_BYTES:
            return json_response({"ok": False, "error": "GPX 檔案內容無效或超過大小上限"}, 400)

        await bucket.put(
            existing["gpx_r2_key"],
            gpx_xml,
            to_js_obj({"httpMetadata": {"contentType": "application/gpx+xml; charset=utf-8"}}),
        )

        # 清理已被使用者移除的舊圖檔，避免佔用 R2 空間
        old_image_keys = set(safe_json_loads(existing.get("image_keys_json"), []))
        removed_keys = old_image_keys - set(new_image_keys)
        for old_key in removed_keys:
            if isinstance(old_key, str) and old_key.startswith("gpx/images/"):
                try:
                    await bucket.delete(old_key)
                except Exception:
                    pass

        photo_count = count_photos(waypoints, annotations)
        distance_km = float(stats.get("totalDistanceKm") or 0)
        ascent_m = float(stats.get("totalAscent") or 0)

        await self.env.DB.prepare(
            """
            UPDATE gpx_records
            SET title = ?, description = ?, stats_json = ?,
                waypoints_json = ?, annotations_json = ?, image_keys_json = ?,
                photo_count = ?, distance_km = ?, ascent_m = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            title,
            description,
            json.dumps(stats, ensure_ascii=False),
            json.dumps(waypoints, ensure_ascii=False),
            json.dumps(annotations, ensure_ascii=False),
            json.dumps(new_image_keys, ensure_ascii=False),
            photo_count,
            distance_km,
            ascent_m,
            record_id,
        ).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                "SELECT updated_at FROM gpx_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": existing["user_id"],
                    "title": title,
                    "description": description,
                    "author_name": existing.get("author_name") or "未知會員",
                    "author_username": existing.get("author_username") or "",
                    "stats": stats,
                    "photo_count": photo_count,
                    "distance_km": distance_km,
                    "ascent_m": ascent_m,
                    "descent_m": extract_descent_m(stats),
                    "created_at": existing.get("created_at") or "",
                    "updated_at": updated.get("updated_at") or "",
                    "is_mine": existing["user_id"] == user["id"],
                    "can_edit": True,
                },
            }
        )

    async def handle_gpx_patch_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT r.*, u.display_name AS author_name, u.username AS author_username
                FROM gpx_records r
                JOIN users u ON u.id = r.user_id
                WHERE r.id = ?
                LIMIT 1
                """
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以修改此紀錄"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        description = str(body.get("description", "")).strip()[:1000]

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "路線名稱需為 1～100 字"}, 400)

        await self.env.DB.prepare(
            """
            UPDATE gpx_records
            SET title = ?, description = ?, updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(title, description, record_id).run()

        # 同步更新 R2 內 GPX XML 的路線名稱與備註，確保直接下載 .gpx 時也反映最新資訊
        bucket = self.get_media_bucket()
        if bucket is not None and existing.get("gpx_r2_key"):
            try:
                gpx_obj = await bucket.get(existing["gpx_r2_key"])
                if not is_nullish(gpx_obj):
                    raw_xml = str(await gpx_obj.text())
                    next_xml = update_gpx_xml_metadata(raw_xml, title, description)
                    if next_xml and next_xml != raw_xml:
                        await bucket.put(
                            existing["gpx_r2_key"],
                            next_xml,
                            to_js_obj(
                                {
                                    "httpMetadata": {
                                        "contentType": "application/gpx+xml; charset=utf-8"
                                    }
                                }
                            ),
                        )
            except Exception:
                pass

        updated = row_to_dict(
            await self.env.DB.prepare(
                "SELECT updated_at FROM gpx_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}
        stats = safe_json_loads(existing.get("stats_json"), {})

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": existing["user_id"],
                    "title": title,
                    "description": description,
                    "author_name": existing.get("author_name") or "未知會員",
                    "author_username": existing.get("author_username") or "",
                    "stats": stats,
                    "photo_count": int(existing.get("photo_count") or 0),
                    "distance_km": float(existing.get("distance_km") or 0),
                    "ascent_m": float(existing.get("ascent_m") or 0),
                    "descent_m": extract_descent_m(stats),
                    "created_at": existing.get("created_at") or "",
                    "updated_at": updated.get("updated_at") or "",
                    "is_mine": existing["user_id"] == user["id"],
                    "can_edit": True,
                },
            }
        )

    async def handle_gpx_delete_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id, gpx_r2_key, image_keys_json FROM gpx_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以刪除此紀錄"}, 403)

        bucket = self.get_media_bucket()
        if bucket is not None:
            keys_to_delete = [existing["gpx_r2_key"]]
            keys_to_delete.extend(safe_json_loads(existing.get("image_keys_json"), []))
            for key in keys_to_delete:
                if isinstance(key, str) and key.startswith("gpx/"):
                    try:
                        await bucket.delete(key)
                    except Exception:
                        pass

        await self.env.DB.prepare(
            "DELETE FROM gpx_records WHERE id = ?"
        ).bind(record_id).run()

        return json_response({"ok": True, "message": "已刪除紀錄與相關圖檔"})

    # ===== TOPO 剖面圖共享紀錄庫 API =====
    async def handle_topo_list_records(self, request):
        user, err = await self.require_login(request)
        if err:
            return err

        result = await self.env.DB.prepare(
            """
            SELECT r.id, r.user_id, r.title, r.note,
                   r.waterfall_count, r.max_drop_m, r.suggested_rope_m,
                   r.created_at, r.updated_at,
                   u.display_name AS author_name, u.username AS author_username
            FROM topo_records r
            JOIN users u ON u.id = r.user_id
            ORDER BY r.updated_at DESC, r.created_at DESC
            """
        ).all()
        rows = rows_to_list(result)
        records = []
        for r in rows:
            records.append(
                {
                    "id": r["id"],
                    "user_id": r["user_id"],
                    "title": r["title"],
                    "note": r.get("note") or "",
                    "author_name": r.get("author_name") or "未知會員",
                    "author_username": r.get("author_username") or "",
                    "waterfall_count": int(r.get("waterfall_count") or 0),
                    "max_drop_m": clean_num(r.get("max_drop_m") or 0),
                    "suggested_rope_m": clean_num(r.get("suggested_rope_m") or 0),
                    "created_at": r.get("created_at") or "",
                    "updated_at": r.get("updated_at") or "",
                    "is_mine": r["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, r["user_id"]),
                }
            )
        return json_response({"ok": True, "records": records})

    async def handle_topo_get_record(self, request, record_id: str):
        user, err = await self.require_login(request)
        if err:
            return err

        row = await self.env.DB.prepare(
            """
            SELECT r.*, u.display_name AS author_name, u.username AS author_username
            FROM topo_records r
            JOIN users u ON u.id = r.user_id
            WHERE r.id = ?
            LIMIT 1
            """
        ).bind(record_id).first()
        rec = row_to_dict(row)
        if rec is None:
            return json_response({"ok": False, "error": "找不到這筆 TOPO 紀錄"}, 404)

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": rec["id"],
                    "user_id": rec["user_id"],
                    "title": rec["title"],
                    "note": rec.get("note") or "",
                    "author_name": rec.get("author_name") or "未知會員",
                    "author_username": rec.get("author_username") or "",
                    "items": safe_json_loads(rec.get("items_json"), []),
                    "waterfall_count": int(rec.get("waterfall_count") or 0),
                    "max_drop_m": clean_num(rec.get("max_drop_m") or 0),
                    "suggested_rope_m": clean_num(rec.get("suggested_rope_m") or 0),
                    "created_at": rec.get("created_at") or "",
                    "updated_at": rec.get("updated_at") or "",
                    "is_mine": rec["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, rec["user_id"]),
                },
            }
        )

    async def handle_topo_create_record(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        note = str(body.get("note", "")).strip()[:500]
        items = body.get("items")

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "路線名稱需為 1～100 字"}, 400)
        if not isinstance(items, list) or len(items) == 0:
            return json_response({"ok": False, "error": "TOPO 節點資料不可為空"}, 400)

        items_json = json.dumps(items, ensure_ascii=False)
        if len(items_json.encode("utf-8")) > MAX_TOPO_BYTES:
            return json_response({"ok": False, "error": "TOPO 資料超過大小上限"}, 400)

        wf_count, max_drop, suggested_rope = compute_topo_stats(items)
        record_id = secrets.token_hex(16)

        await self.env.DB.prepare(
            """
            INSERT INTO topo_records (
              id, user_id, title, note, items_json,
              waterfall_count, max_drop_m, suggested_rope_m
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            record_id,
            user["id"],
            title,
            note,
            items_json,
            wf_count,
            max_drop,
            suggested_rope,
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT created_at, updated_at FROM topo_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": user["id"],
                    "title": title,
                    "note": note,
                    "author_name": user["display_name"],
                    "author_username": user["username"],
                    "waterfall_count": wf_count,
                    "max_drop_m": max_drop,
                    "suggested_rope_m": suggested_rope,
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                    "is_mine": True,
                    "can_edit": True,
                },
            },
            status=201,
        )

    async def handle_topo_update_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT r.*, u.display_name AS author_name, u.username AS author_username
                FROM topo_records r
                JOIN users u ON u.id = r.user_id
                WHERE r.id = ?
                LIMIT 1
                """
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆 TOPO 紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以修改此紀錄"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        note = str(body.get("note", "")).strip()[:500]
        items = body.get("items")

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "路線名稱需為 1～100 字"}, 400)
        if not isinstance(items, list) or len(items) == 0:
            return json_response({"ok": False, "error": "TOPO 節點資料不可為空"}, 400)

        items_json = json.dumps(items, ensure_ascii=False)
        if len(items_json.encode("utf-8")) > MAX_TOPO_BYTES:
            return json_response({"ok": False, "error": "TOPO 資料超過大小上限"}, 400)

        wf_count, max_drop, suggested_rope = compute_topo_stats(items)

        await self.env.DB.prepare(
            """
            UPDATE topo_records
            SET title = ?, note = ?, items_json = ?,
                waterfall_count = ?, max_drop_m = ?, suggested_rope_m = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            title,
            note,
            items_json,
            wf_count,
            max_drop,
            suggested_rope,
            record_id,
        ).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                "SELECT updated_at FROM topo_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": existing["user_id"],
                    "title": title,
                    "note": note,
                    "author_name": existing.get("author_name") or "未知會員",
                    "author_username": existing.get("author_username") or "",
                    "waterfall_count": wf_count,
                    "max_drop_m": max_drop,
                    "suggested_rope_m": suggested_rope,
                    "created_at": existing.get("created_at") or "",
                    "updated_at": updated.get("updated_at") or "",
                    "is_mine": existing["user_id"] == user["id"],
                    "can_edit": True,
                },
            }
        )

    async def handle_topo_delete_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id FROM topo_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆 TOPO 紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以刪除此紀錄"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM topo_records WHERE id = ?"
        ).bind(record_id).run()

        return json_response({"ok": True, "message": "已刪除 TOPO 紀錄"})

    # ===== 百岳上河行程共享紀錄庫 API =====
    async def handle_sunriver_list_records(self, request):
        user, err = await self.require_login(request)
        if err:
            return err

        result = await self.env.DB.prepare(
            """
            SELECT r.id, r.user_id, r.title, r.note, r.start_date,
                   r.day_count, r.total_sunriver_mins, r.total_walking_mins,
                   r.centuples_json, r.created_at, r.updated_at,
                   u.display_name AS author_name, u.username AS author_username
            FROM sunriver_records r
            JOIN users u ON u.id = r.user_id
            ORDER BY r.updated_at DESC, r.created_at DESC
            """
        ).all()
        rows = rows_to_list(result)
        records = []
        for r in rows:
            centuples = safe_json_loads(r.get("centuples_json"), [])
            if not isinstance(centuples, list):
                centuples = []
            records.append(
                {
                    "id": r["id"],
                    "user_id": r["user_id"],
                    "title": r["title"],
                    "note": r.get("note") or "",
                    "start_date": r.get("start_date") or "",
                    "author_name": r.get("author_name") or "未知會員",
                    "author_username": r.get("author_username") or "",
                    "day_count": int(r.get("day_count") or 0),
                    "total_sunriver_mins": int(r.get("total_sunriver_mins") or 0),
                    "total_walking_mins": int(r.get("total_walking_mins") or 0),
                    "centuples": centuples,
                    "created_at": r.get("created_at") or "",
                    "updated_at": r.get("updated_at") or "",
                    "is_mine": r["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, r["user_id"]),
                }
            )
        return json_response({"ok": True, "records": records})

    async def handle_sunriver_get_record(self, request, record_id: str):
        user, err = await self.require_login(request)
        if err:
            return err

        row = await self.env.DB.prepare(
            """
            SELECT r.*, u.display_name AS author_name, u.username AS author_username
            FROM sunriver_records r
            JOIN users u ON u.id = r.user_id
            WHERE r.id = ?
            LIMIT 1
            """
        ).bind(record_id).first()
        rec = row_to_dict(row)
        if rec is None:
            return json_response({"ok": False, "error": "找不到這筆行程紀錄"}, 404)

        centuples = safe_json_loads(rec.get("centuples_json"), [])
        if not isinstance(centuples, list):
            centuples = []

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": rec["id"],
                    "user_id": rec["user_id"],
                    "title": rec["title"],
                    "note": rec.get("note") or "",
                    "start_date": rec.get("start_date") or "",
                    "author_name": rec.get("author_name") or "未知會員",
                    "author_username": rec.get("author_username") or "",
                    "days": safe_json_loads(rec.get("days_json"), []),
                    "day_count": int(rec.get("day_count") or 0),
                    "total_sunriver_mins": int(rec.get("total_sunriver_mins") or 0),
                    "total_walking_mins": int(rec.get("total_walking_mins") or 0),
                    "centuples": centuples,
                    "created_at": rec.get("created_at") or "",
                    "updated_at": rec.get("updated_at") or "",
                    "is_mine": rec["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, rec["user_id"]),
                },
            }
        )

    async def handle_sunriver_create_record(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        note = str(body.get("note", "")).strip()[:500]
        start_date = str(body.get("start_date", "")).strip()[:20]
        days = body.get("days")

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "行程名稱需為 1～100 字"}, 400)
        if not isinstance(days, list) or len(days) == 0:
            return json_response({"ok": False, "error": "行程天數資料不可為空"}, 400)

        days_json = json.dumps(days, ensure_ascii=False)
        if len(days_json.encode("utf-8")) > MAX_SUNRIVER_BYTES:
            return json_response({"ok": False, "error": "行程資料超過大小上限"}, 400)

        day_count, total_sr, total_walk, centuples = compute_sunriver_stats(days)
        centuples_json = json.dumps(centuples, ensure_ascii=False)
        record_id = secrets.token_hex(16)

        await self.env.DB.prepare(
            """
            INSERT INTO sunriver_records (
              id, user_id, title, note, start_date, days_json,
              day_count, total_sunriver_mins, total_walking_mins, centuples_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            record_id,
            user["id"],
            title,
            note,
            start_date,
            days_json,
            day_count,
            total_sr,
            total_walk,
            centuples_json,
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT created_at, updated_at FROM sunriver_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": user["id"],
                    "title": title,
                    "note": note,
                    "start_date": start_date,
                    "author_name": user["display_name"],
                    "author_username": user["username"],
                    "day_count": day_count,
                    "total_sunriver_mins": total_sr,
                    "total_walking_mins": total_walk,
                    "centuples": centuples,
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                    "is_mine": True,
                    "can_edit": True,
                },
            },
            status=201,
        )

    async def handle_sunriver_update_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT r.*, u.display_name AS author_name, u.username AS author_username
                FROM sunriver_records r
                JOIN users u ON u.id = r.user_id
                WHERE r.id = ?
                LIMIT 1
                """
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆行程紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以修改此紀錄"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        note = str(body.get("note", "")).strip()[:500]
        start_date = str(body.get("start_date", "")).strip()[:20]
        days = body.get("days")

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "行程名稱需為 1～100 字"}, 400)
        if not isinstance(days, list) or len(days) == 0:
            return json_response({"ok": False, "error": "行程天數資料不可為空"}, 400)

        days_json = json.dumps(days, ensure_ascii=False)
        if len(days_json.encode("utf-8")) > MAX_SUNRIVER_BYTES:
            return json_response({"ok": False, "error": "行程資料超過大小上限"}, 400)

        day_count, total_sr, total_walk, centuples = compute_sunriver_stats(days)
        centuples_json = json.dumps(centuples, ensure_ascii=False)

        await self.env.DB.prepare(
            """
            UPDATE sunriver_records
            SET title = ?, note = ?, start_date = ?, days_json = ?,
                day_count = ?, total_sunriver_mins = ?, total_walking_mins = ?,
                centuples_json = ?, updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            title,
            note,
            start_date,
            days_json,
            day_count,
            total_sr,
            total_walk,
            centuples_json,
            record_id,
        ).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                "SELECT updated_at FROM sunriver_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": existing["user_id"],
                    "title": title,
                    "note": note,
                    "start_date": start_date,
                    "author_name": existing.get("author_name") or "未知會員",
                    "author_username": existing.get("author_username") or "",
                    "day_count": day_count,
                    "total_sunriver_mins": total_sr,
                    "total_walking_mins": total_walk,
                    "centuples": centuples,
                    "created_at": existing.get("created_at") or "",
                    "updated_at": updated.get("updated_at") or "",
                    "is_mine": existing["user_id"] == user["id"],
                    "can_edit": True,
                },
            }
        )

    async def handle_sunriver_delete_record(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id FROM sunriver_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆行程紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以刪除此紀錄"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM sunriver_records WHERE id = ?"
        ).bind(record_id).run()

        return json_response({"ok": True, "message": "已刪除行程紀錄"})

    # ------------------------------------------------------------------
    # 路段實測資料庫：地標與眾包樣本 API
    # ------------------------------------------------------------------
    async def handle_segments_list_landmarks(self, request):
        user, err = await self.require_login(request)
        if err:
            return err

        rows = rows_to_list(
            await self.env.DB.prepare(
                """
                SELECT
                  l.id, l.name, l.route_name, l.sunriver_name,
                  l.lat, l.lon, l.ele_m, l.radius_m, l.category, l.note,
                  l.created_by, l.created_at, l.updated_at,
                  u.display_name AS author_name
                FROM segment_landmarks l
                LEFT JOIN users u ON u.id = l.created_by
                ORDER BY l.route_name ASC, l.name ASC
                """
            ).all()
        )
        landmarks = []
        for row in rows:
            is_mine = row.get("created_by") == user["id"]
            landmarks.append(
                {
                    "id": row["id"],
                    "name": row.get("name") or "",
                    "route_name": row.get("route_name") or "",
                    "sunriver_name": row.get("sunriver_name") or "",
                    "lat": float(row.get("lat") or 0),
                    "lon": float(row.get("lon") or 0),
                    "ele_m": float(row.get("ele_m") or 0),
                    "radius_m": int(row.get("radius_m") or 45),
                    "category": row.get("category") or "general",
                    "note": row.get("note") or "",
                    "created_by": row.get("created_by") or "",
                    "author_name": row.get("author_name") or "未知會員",
                    "created_at": row.get("created_at") or "",
                    "updated_at": row.get("updated_at") or "",
                    "is_mine": is_mine,
                    "can_edit": user["role"] != "guest" and (is_mine or user["role"] == "admin"),
                }
            )
        return json_response({"ok": True, "landmarks": landmarks})

    async def handle_segments_create_landmark(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        cleaned, val_err = validate_landmark_fields(body)
        if val_err:
            return json_response({"ok": False, "error": val_err}, 400)

        landmark_id = secrets.token_hex(16)
        await self.env.DB.prepare(
            """
            INSERT INTO segment_landmarks (
              id, name, route_name, sunriver_name,
              lat, lon, ele_m, radius_m, category, note, created_by
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            landmark_id,
            cleaned["name"],
            cleaned["route_name"],
            cleaned["sunriver_name"],
            cleaned["lat"],
            cleaned["lon"],
            cleaned["ele_m"],
            cleaned["radius_m"],
            cleaned["category"],
            cleaned["note"],
            user["id"],
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT created_at, updated_at FROM segment_landmarks WHERE id = ? LIMIT 1"
            ).bind(landmark_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "landmark": {
                    "id": landmark_id,
                    **cleaned,
                    "created_by": user["id"],
                    "author_name": user["display_name"],
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                    "is_mine": True,
                    "can_edit": True,
                },
            },
            201,
        )

    async def handle_segments_batch_create_landmarks(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        raw_list = body.get("landmarks")
        if not isinstance(raw_list, list) or len(raw_list) == 0:
            return json_response({"ok": False, "error": "請至少提供一個地標"}, 400)
        if len(raw_list) > 100:
            return json_response({"ok": False, "error": "單次最多匯入 100 個地標"}, 400)

        existing = rows_to_list(
            await self.env.DB.prepare(
                "SELECT id, name, sunriver_name, lat, lon FROM segment_landmarks"
            ).all()
        )

        created = []
        skipped_count = 0
        for raw_item in raw_list:
            cleaned, val_err = validate_landmark_fields(raw_item)
            if val_err:
                skipped_count += 1
                continue

            is_dup = False
            for ex in existing:
                ex_lat = float(ex.get("lat") or 0)
                ex_lon = float(ex.get("lon") or 0)
                dist = haversine_meters(cleaned["lat"], cleaned["lon"], ex_lat, ex_lon)
                if cleaned["name"] == (ex.get("name") or "") and dist <= 30.0:
                    is_dup = True
                    break
                if (
                    cleaned["sunriver_name"]
                    and cleaned["sunriver_name"] == (ex.get("sunriver_name") or "")
                    and dist <= 120.0
                ):
                    is_dup = True
                    break

            if is_dup:
                skipped_count += 1
                continue

            landmark_id = secrets.token_hex(16)
            await self.env.DB.prepare(
                """
                INSERT INTO segment_landmarks (
                  id, name, route_name, sunriver_name,
                  lat, lon, ele_m, radius_m, category, note, created_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(
                landmark_id,
                cleaned["name"],
                cleaned["route_name"],
                cleaned["sunriver_name"],
                cleaned["lat"],
                cleaned["lon"],
                cleaned["ele_m"],
                cleaned["radius_m"],
                cleaned["category"],
                cleaned["note"],
                user["id"],
            ).run()

            lm_obj = {
                "id": landmark_id,
                **cleaned,
                "created_by": user["id"],
                "author_name": user["display_name"],
                "is_mine": True,
                "can_edit": True,
            }
            created.append(lm_obj)
            existing.append(lm_obj)

        return json_response(
            {
                "ok": True,
                "created": created,
                "created_count": len(created),
                "skipped_count": skipped_count,
            },
            201,
        )

    async def handle_segments_update_landmark(self, request, landmark_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT l.*, u.display_name AS author_name
                FROM segment_landmarks l
                LEFT JOIN users u ON u.id = l.created_by
                WHERE l.id = ?
                LIMIT 1
                """
            ).bind(landmark_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這個地標"}, 404)
        if user["role"] != "admin" and existing["created_by"] != user["id"]:
            return json_response({"ok": False, "error": "只有建立者或管理者可以修改此地標"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        cleaned, val_err = validate_landmark_fields(body)
        if val_err:
            return json_response({"ok": False, "error": val_err}, 400)

        await self.env.DB.prepare(
            """
            UPDATE segment_landmarks
            SET name = ?, route_name = ?, sunriver_name = ?,
                lat = ?, lon = ?, ele_m = ?, radius_m = ?, category = ?, note = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            cleaned["name"],
            cleaned["route_name"],
            cleaned["sunriver_name"],
            cleaned["lat"],
            cleaned["lon"],
            cleaned["ele_m"],
            cleaned["radius_m"],
            cleaned["category"],
            cleaned["note"],
            landmark_id,
        ).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                "SELECT updated_at FROM segment_landmarks WHERE id = ? LIMIT 1"
            ).bind(landmark_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "landmark": {
                    "id": landmark_id,
                    **cleaned,
                    "created_by": existing["created_by"],
                    "author_name": existing.get("author_name") or "未知會員",
                    "created_at": existing.get("created_at") or "",
                    "updated_at": updated.get("updated_at") or "",
                    "is_mine": existing["created_by"] == user["id"],
                    "can_edit": True,
                },
            }
        )

    async def handle_segments_delete_landmark(self, request, landmark_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, created_by FROM segment_landmarks WHERE id = ? LIMIT 1"
            ).bind(landmark_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這個地標"}, 404)
        if user["role"] != "admin" and existing["created_by"] != user["id"]:
            return json_response({"ok": False, "error": "只有建立者或管理者可以刪除此地標"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM segment_samples WHERE from_landmark_id = ? OR to_landmark_id = ?"
        ).bind(landmark_id, landmark_id).run()
        await self.env.DB.prepare(
            "DELETE FROM segment_landmarks WHERE id = ?"
        ).bind(landmark_id).run()

        return json_response({"ok": True, "message": "已刪除地標及其關聯樣本"})

    async def handle_segments_stats(self, request):
        _, err = await self.require_login(request)
        if err:
            return err

        rows = rows_to_list(
            await self.env.DB.prepare(
                """
                SELECT
                  s.from_landmark_id, s.to_landmark_id,
                  s.distance_m, s.ascent_m, s.descent_m,
                  s.moving_seconds, s.elapsed_seconds, s.paused_seconds,
                  s.recorded_at, s.created_at,
                  fl.name AS from_name, fl.route_name AS from_route,
                  fl.sunriver_name AS from_sunriver_name,
                  fl.lat AS from_lat, fl.lon AS from_lon, fl.ele_m AS from_ele_m,
                  tl.name AS to_name, tl.route_name AS to_route,
                  tl.sunriver_name AS to_sunriver_name,
                  tl.lat AS to_lat, tl.lon AS to_lon, tl.ele_m AS to_ele_m
                FROM segment_samples s
                JOIN segment_landmarks fl ON fl.id = s.from_landmark_id
                JOIN segment_landmarks tl ON tl.id = s.to_landmark_id
                """
            ).all()
        )

        groups = {}
        for row in rows:
            key = (row["from_landmark_id"], row["to_landmark_id"])
            g = groups.get(key)
            if g is None:
                g = {
                    "from_landmark_id": row["from_landmark_id"],
                    "to_landmark_id": row["to_landmark_id"],
                    "from_name": row.get("from_name") or "",
                    "to_name": row.get("to_name") or "",
                    "from_route": row.get("from_route") or "",
                    "to_route": row.get("to_route") or "",
                    "from_sunriver_name": row.get("from_sunriver_name") or "",
                    "to_sunriver_name": row.get("to_sunriver_name") or "",
                    "from_lat": float(row.get("from_lat") or 0),
                    "from_lon": float(row.get("from_lon") or 0),
                    "from_ele_m": float(row.get("from_ele_m") or 0),
                    "to_lat": float(row.get("to_lat") or 0),
                    "to_lon": float(row.get("to_lon") or 0),
                    "to_ele_m": float(row.get("to_ele_m") or 0),
                    "moving_mins": [],
                    "elapsed_mins": [],
                    "paused_mins": [],
                    "distance_m": [],
                    "ascent_m": [],
                    "descent_m": [],
                    "latest_date": "",
                }
                groups[key] = g

            g["moving_mins"].append(float(row.get("moving_seconds") or 0) / 60.0)
            g["elapsed_mins"].append(float(row.get("elapsed_seconds") or 0) / 60.0)
            g["paused_mins"].append(float(row.get("paused_seconds") or 0) / 60.0)
            g["distance_m"].append(float(row.get("distance_m") or 0))
            g["ascent_m"].append(float(row.get("ascent_m") or 0))
            g["descent_m"].append(float(row.get("descent_m") or 0))
            rec = str(row.get("recorded_at") or row.get("created_at") or "")
            if rec > g["latest_date"]:
                g["latest_date"] = rec

        segments = []
        for g in groups.values():
            mov = sorted(g["moving_mins"])
            ela = sorted(g["elapsed_mins"])
            dist = sorted(g["distance_m"])
            asc = sorted(g["ascent_m"])
            desc = sorted(g["descent_m"])
            count = len(mov)
            avg_paused = sum(g["paused_mins"]) / count if count else 0.0

            segments.append(
                {
                    "from_landmark_id": g["from_landmark_id"],
                    "to_landmark_id": g["to_landmark_id"],
                    "from_name": g["from_name"],
                    "to_name": g["to_name"],
                    "from_route": g["from_route"],
                    "to_route": g["to_route"],
                    "from_sunriver_name": g["from_sunriver_name"],
                    "to_sunriver_name": g["to_sunriver_name"],
                    "from_lat": g["from_lat"],
                    "from_lon": g["from_lon"],
                    "from_ele_m": g["from_ele_m"],
                    "to_lat": g["to_lat"],
                    "to_lon": g["to_lon"],
                    "to_ele_m": g["to_ele_m"],
                    "sample_count": count,
                    "median_moving_mins": clean_num(calc_percentile(mov, 0.5)),
                    "p25_moving_mins": clean_num(calc_percentile(mov, 0.25)),
                    "p75_moving_mins": clean_num(calc_percentile(mov, 0.75)),
                    "min_moving_mins": clean_num(mov[0]),
                    "max_moving_mins": clean_num(mov[-1]),
                    "median_elapsed_mins": clean_num(calc_percentile(ela, 0.5)),
                    "avg_paused_mins": clean_num(avg_paused),
                    "median_distance_km": round(calc_percentile(dist, 0.5) / 1000.0, 2),
                    "median_ascent_m": int(round(calc_percentile(asc, 0.5))),
                    "median_descent_m": int(round(calc_percentile(desc, 0.5))),
                    "latest_recorded_at": g["latest_date"],
                }
            )

        segments.sort(
            key=lambda x: (-x["sample_count"], x["from_route"], x["from_name"], x["to_name"])
        )
        return json_response(
            {
                "ok": True,
                "segments": segments,
                "total_samples": len(rows),
                "segment_count": len(segments),
            }
        )

    async def handle_segments_list_samples(self, request):
        user, err = await self.require_login(request)
        if err:
            return err

        qs = parse_qs(urlparse(request.url).query)
        mine_only = qs.get("mine", ["0"])[0] == "1"
        from_id = (qs.get("from_id", [""])[0] or "").strip()
        to_id = (qs.get("to_id", [""])[0] or "").strip()

        where_clauses = []
        binds = []
        if mine_only:
            where_clauses.append("s.user_id = ?")
            binds.append(user["id"])
        if from_id:
            where_clauses.append("s.from_landmark_id = ?")
            binds.append(from_id)
        if to_id:
            where_clauses.append("s.to_landmark_id = ?")
            binds.append(to_id)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        sql = f"""
            SELECT
              s.id, s.user_id, s.batch_id, s.source_filename,
              s.from_landmark_id, s.to_landmark_id,
              s.distance_m, s.ascent_m, s.descent_m,
              s.moving_seconds, s.elapsed_seconds, s.paused_seconds,
              s.recorded_at, s.note, s.created_at,
              fl.name AS from_name, tl.name AS to_name,
              u.display_name AS author_name
            FROM segment_samples s
            JOIN segment_landmarks fl ON fl.id = s.from_landmark_id
            JOIN segment_landmarks tl ON tl.id = s.to_landmark_id
            LEFT JOIN users u ON u.id = s.user_id
            {where_sql}
            ORDER BY s.created_at DESC
            LIMIT 200
        """
        stmt = self.env.DB.prepare(sql)
        if binds:
            stmt = stmt.bind(*binds)
        rows = rows_to_list(await stmt.all())

        samples = []
        for row in rows:
            is_mine = row.get("user_id") == user["id"]
            samples.append(
                {
                    "id": row["id"],
                    "user_id": row.get("user_id") or "",
                    "batch_id": row.get("batch_id") or "",
                    "source_filename": row.get("source_filename") or "",
                    "from_landmark_id": row["from_landmark_id"],
                    "to_landmark_id": row["to_landmark_id"],
                    "from_name": row.get("from_name") or "",
                    "to_name": row.get("to_name") or "",
                    "distance_m": round(float(row.get("distance_m") or 0), 1),
                    "ascent_m": round(float(row.get("ascent_m") or 0), 1),
                    "descent_m": round(float(row.get("descent_m") or 0), 1),
                    "moving_seconds": int(row.get("moving_seconds") or 0),
                    "elapsed_seconds": int(row.get("elapsed_seconds") or 0),
                    "paused_seconds": int(row.get("paused_seconds") or 0),
                    "recorded_at": row.get("recorded_at") or "",
                    "note": row.get("note") or "",
                    "author_name": row.get("author_name") or "未知會員",
                    "created_at": row.get("created_at") or "",
                    "is_mine": is_mine,
                    "can_edit": user["role"] != "guest" and (is_mine or user["role"] == "admin"),
                }
            )
        return json_response({"ok": True, "samples": samples})

    async def handle_segments_batch_create_samples(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        source_filename = str(body.get("source_filename", "")).strip()[:160]
        batch_note = str(body.get("note", "")).strip()[:300]
        raw_samples = body.get("samples")
        if not isinstance(raw_samples, list) or len(raw_samples) == 0:
            return json_response({"ok": False, "error": "請至少勾選一段有效的路段樣本"}, 400)
        if len(raw_samples) > 100:
            return json_response({"ok": False, "error": "單次最多上傳 100 筆路段樣本"}, 400)

        lm_rows = rows_to_list(
            await self.env.DB.prepare("SELECT id FROM segment_landmarks").all()
        )
        valid_lm_ids = {r["id"] for r in lm_rows}

        cleaned_samples = []
        for idx, item in enumerate(raw_samples):
            if not isinstance(item, dict):
                return json_response({"ok": False, "error": f"第 {idx + 1} 筆樣本格式錯誤"}, 400)
            from_id = str(item.get("from_landmark_id", "")).strip()
            to_id = str(item.get("to_landmark_id", "")).strip()
            if not from_id or not to_id or from_id == to_id:
                return json_response({"ok": False, "error": f"第 {idx + 1} 筆起終點無效"}, 400)
            if from_id not in valid_lm_ids or to_id not in valid_lm_ids:
                return json_response(
                    {"ok": False, "error": f"第 {idx + 1} 筆包含不存在的地標，請重新整理後再試"},
                    400,
                )

            dist_m = parse_finite_float(item.get("distance_m"))
            asc_m = parse_finite_float(item.get("ascent_m"), 0.0)
            desc_m = parse_finite_float(item.get("descent_m"), 0.0)
            mov_s = parse_finite_float(item.get("moving_seconds"))
            ela_s = parse_finite_float(item.get("elapsed_seconds"))
            pau_s = parse_finite_float(item.get("paused_seconds"), 0.0)

            if dist_m is None or not (10.0 <= dist_m <= 500000.0):
                return json_response({"ok": False, "error": f"第 {idx + 1} 筆距離超出合理範圍"}, 400)
            if asc_m is None or not (0.0 <= asc_m <= 30000.0) or desc_m is None or not (0.0 <= desc_m <= 30000.0):
                return json_response({"ok": False, "error": f"第 {idx + 1} 筆爬升／下降超出合理範圍"}, 400)
            if mov_s is None or not (10.0 <= mov_s <= 86400.0 * 7):
                return json_response({"ok": False, "error": f"第 {idx + 1} 筆純移動時間超出合理範圍"}, 400)
            if ela_s is None or ela_s < mov_s:
                ela_s = mov_s + max(0.0, pau_s or 0.0)
            pau_s = max(0.0, pau_s if pau_s is not None else (ela_s - mov_s))

            recorded_at = str(item.get("recorded_at", "")).strip()[:40]
            item_note = str(item.get("note", "")).strip()[:300] or batch_note

            cleaned_samples.append(
                {
                    "from_landmark_id": from_id,
                    "to_landmark_id": to_id,
                    "distance_m": round(dist_m, 1),
                    "ascent_m": round(asc_m, 1),
                    "descent_m": round(desc_m, 1),
                    "moving_seconds": int(round(mov_s)),
                    "elapsed_seconds": int(round(ela_s)),
                    "paused_seconds": int(round(pau_s)),
                    "recorded_at": recorded_at,
                    "note": item_note,
                }
            )

        batch_id = secrets.token_hex(12)
        for s in cleaned_samples:
            sample_id = secrets.token_hex(16)
            await self.env.DB.prepare(
                """
                INSERT INTO segment_samples (
                  id, user_id, batch_id, source_filename,
                  from_landmark_id, to_landmark_id,
                  distance_m, ascent_m, descent_m,
                  moving_seconds, elapsed_seconds, paused_seconds,
                  recorded_at, note
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(
                sample_id,
                user["id"],
                batch_id,
                source_filename,
                s["from_landmark_id"],
                s["to_landmark_id"],
                s["distance_m"],
                s["ascent_m"],
                s["descent_m"],
                s["moving_seconds"],
                s["elapsed_seconds"],
                s["paused_seconds"],
                s["recorded_at"],
                s["note"],
            ).run()

        return json_response(
            {
                "ok": True,
                "batch_id": batch_id,
                "inserted_count": len(cleaned_samples),
                "message": f"已成功貢獻 {len(cleaned_samples)} 筆路段實測數據",
            },
            201,
        )

    async def handle_segments_delete_sample(self, request, sample_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id FROM segment_samples WHERE id = ? LIMIT 1"
            ).bind(sample_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆樣本"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以刪除此樣本"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM segment_samples WHERE id = ?"
        ).bind(sample_id).run()

        return json_response({"ok": True, "message": "已刪除樣本"})

    # ------------------------------------------------------------------
    # 路段實測軌跡池（免預先標點，支援地圖任意點兩點即時眾包查詢）
    # ------------------------------------------------------------------
    async def handle_segments_list_tracks(self, request):
        user, err = await self.require_login(request)
        if err:
            return err

        rows = rows_to_list(
            await self.env.DB.prepare(
                """
                SELECT
                  t.id, t.user_id, t.title, t.route_name, t.source_filename,
                  t.recorded_at, t.note,
                  t.min_lat, t.max_lat, t.min_lon, t.max_lon,
                  t.total_distance_m, t.total_ascent_m, t.total_descent_m,
                  t.total_moving_seconds, t.total_elapsed_seconds, t.total_paused_seconds,
                  t.point_count, t.preview_coords_json, t.created_at,
                  u.display_name AS author_name
                FROM segment_tracks t
                LEFT JOIN users u ON u.id = t.user_id
                ORDER BY t.created_at DESC
                LIMIT 500
                """
            ).all()
        )
        tracks = []
        total_km = 0.0
        for row in rows:
            is_mine = row.get("user_id") == user["id"]
            dist_m = float(row.get("total_distance_m") or 0)
            total_km += dist_m / 1000.0
            tracks.append(
                {
                    "id": row["id"],
                    "user_id": row.get("user_id") or "",
                    "title": row.get("title") or "未命名軌跡",
                    "route_name": row.get("route_name") or "",
                    "source_filename": row.get("source_filename") or "",
                    "recorded_at": row.get("recorded_at") or "",
                    "note": row.get("note") or "",
                    "min_lat": float(row.get("min_lat") or 0),
                    "max_lat": float(row.get("max_lat") or 0),
                    "min_lon": float(row.get("min_lon") or 0),
                    "max_lon": float(row.get("max_lon") or 0),
                    "total_distance_km": round(dist_m / 1000.0, 2),
                    "total_ascent_m": int(round(float(row.get("total_ascent_m") or 0))),
                    "total_descent_m": int(round(float(row.get("total_descent_m") or 0))),
                    "total_moving_seconds": int(row.get("total_moving_seconds") or 0),
                    "total_elapsed_seconds": int(row.get("total_elapsed_seconds") or 0),
                    "total_paused_seconds": int(row.get("total_paused_seconds") or 0),
                    "point_count": int(row.get("point_count") or 0),
                    "preview_coords": safe_json_loads(row.get("preview_coords_json"), []),
                    "author_name": row.get("author_name") or "未知會員",
                    "created_at": row.get("created_at") or "",
                    "is_mine": is_mine,
                    "can_edit": user["role"] != "guest" and (is_mine or user["role"] == "admin"),
                }
            )
        return json_response(
            {
                "ok": True,
                "tracks": tracks,
                "track_count": len(tracks),
                "total_distance_km": round(total_km, 1),
            }
        )

    async def handle_segments_create_track(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        if not (1 <= len(title) <= 120):
            return json_response({"ok": False, "error": "軌跡名稱需為 1～120 字"}, 400)

        route_name = str(body.get("route_name", "")).strip()[:80]
        source_filename = str(body.get("source_filename", "")).strip()[:160]
        recorded_at = str(body.get("recorded_at", "")).strip()[:40]
        note = str(body.get("note", "")).strip()[:300]

        raw_points = body.get("points")
        if not isinstance(raw_points, list) or len(raw_points) < 2:
            return json_response({"ok": False, "error": "有效軌跡點不足"}, 400)
        if len(raw_points) > 3500:
            return json_response({"ok": False, "error": "壓縮後點數超過上限（3500 點）"}, 400)

        cleaned_points = []
        min_lat = 90.0
        max_lat = -90.0
        min_lon = 180.0
        max_lon = -180.0

        for pt in raw_points:
            if not isinstance(pt, (list, tuple)) or len(pt) < 8:
                return json_response({"ok": False, "error": "軌跡點格式錯誤"}, 400)
            lat = parse_finite_float(pt[0])
            lon = parse_finite_float(pt[1])
            ele = parse_finite_float(pt[2], 0.0)
            c_dist = parse_finite_float(pt[3], 0.0)
            c_asc = parse_finite_float(pt[4], 0.0)
            c_desc = parse_finite_float(pt[5], 0.0)
            c_mov = parse_finite_float(pt[6], 0.0)
            c_ela = parse_finite_float(pt[7], 0.0)
            sub_seg = int(parse_finite_float(pt[8], 0.0) or 0) if len(pt) >= 9 else 0
            if (
                lat is None
                or lon is None
                or not (-90.0 <= lat <= 90.0)
                or not (-180.0 <= lon <= 180.0)
            ):
                return json_response({"ok": False, "error": "軌跡包含無效的經緯度座標"}, 400)
            lat = round(lat, 6)
            lon = round(lon, 6)
            if lat < min_lat:
                min_lat = lat
            if lat > max_lat:
                max_lat = lat
            if lon < min_lon:
                min_lon = lon
            if lon > max_lon:
                max_lon = lon
            cleaned_points.append(
                [
                    lat,
                    lon,
                    round(ele, 1),
                    int(round(max(0.0, c_dist))),
                    int(round(max(0.0, c_asc))),
                    int(round(max(0.0, c_desc))),
                    int(round(max(0.0, c_mov))),
                    int(round(max(0.0, c_ela))),
                    max(0, sub_seg),
                ]
            )

        last_pt = cleaned_points[-1]
        total_dist_m = float(last_pt[3])
        total_asc_m = float(last_pt[4])
        total_desc_m = float(last_pt[5])
        total_mov_s = int(last_pt[6])
        total_ela_s = max(total_mov_s, int(last_pt[7]))
        total_pau_s = max(0, total_ela_s - total_mov_s)

        if total_dist_m < 20.0:
            return json_response({"ok": False, "error": "純移動距離過短（需至少 20 公尺）"}, 400)
        if total_mov_s < 10:
            return json_response(
                {"ok": False, "error": "此 GPX 缺少有效時間資訊，無法作為行走時間實測軌跡"},
                400,
            )

        points_json = json.dumps(cleaned_points, separators=(",", ":"))
        if len(points_json.encode("utf-8")) > 512 * 1024:
            return json_response({"ok": False, "error": "軌跡資料超過大小上限（512KB）"}, 400)

        preview_coords = build_preview_segments(cleaned_points, 600, 800.0)
        preview_coords_json = json.dumps(preview_coords, separators=(",", ":"))

        track_id = secrets.token_hex(16)
        await self.env.DB.prepare(
            """
            INSERT INTO segment_tracks (
              id, user_id, title, route_name, source_filename, recorded_at, note,
              min_lat, max_lat, min_lon, max_lon,
              total_distance_m, total_ascent_m, total_descent_m,
              total_moving_seconds, total_elapsed_seconds, total_paused_seconds,
              point_count, preview_coords_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            track_id,
            user["id"],
            title,
            route_name,
            source_filename,
            recorded_at,
            note,
            min_lat,
            max_lat,
            min_lon,
            max_lon,
            total_dist_m,
            total_asc_m,
            total_desc_m,
            total_mov_s,
            total_ela_s,
            total_pau_s,
            len(cleaned_points),
            preview_coords_json,
        ).run()

        await self.env.DB.prepare(
            "INSERT INTO segment_track_points (track_id, points_json) VALUES (?, ?)"
        ).bind(track_id, points_json).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT created_at FROM segment_tracks WHERE id = ? LIMIT 1"
            ).bind(track_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "track": {
                    "id": track_id,
                    "user_id": user["id"],
                    "title": title,
                    "route_name": route_name,
                    "source_filename": source_filename,
                    "recorded_at": recorded_at,
                    "note": note,
                    "min_lat": min_lat,
                    "max_lat": max_lat,
                    "min_lon": min_lon,
                    "max_lon": max_lon,
                    "total_distance_km": round(total_dist_m / 1000.0, 2),
                    "total_ascent_m": int(round(total_asc_m)),
                    "total_descent_m": int(round(total_desc_m)),
                    "total_moving_seconds": total_mov_s,
                    "total_elapsed_seconds": total_ela_s,
                    "total_paused_seconds": total_pau_s,
                    "point_count": len(cleaned_points),
                    "preview_coords": preview_coords,
                    "author_name": user["display_name"],
                    "created_at": saved.get("created_at") or "",
                    "is_mine": True,
                    "can_edit": True,
                },
            },
            201,
        )

    async def handle_segments_update_track(self, request, track_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id, title, route_name, note FROM segment_tracks WHERE id = ? LIMIT 1"
            ).bind(track_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以修改此軌跡"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        next_title = existing.get("title") or "未命名軌跡"
        if "title" in body:
            raw_title = str(body.get("title") or "").strip()
            if not (1 <= len(raw_title) <= 120):
                return json_response({"ok": False, "error": "軌跡名稱需為 1～120 字"}, 400)
            next_title = raw_title

        next_route = existing.get("route_name") or ""
        if "route_name" in body:
            next_route = str(body.get("route_name") or "").strip()[:80]

        next_note = existing.get("note") or ""
        if "note" in body:
            next_note = str(body.get("note") or "").strip()[:300]

        await self.env.DB.prepare(
            "UPDATE segment_tracks SET title = ?, route_name = ?, note = ? WHERE id = ?"
        ).bind(next_title, next_route, next_note, track_id).run()

        return json_response(
            {
                "ok": True,
                "track": {
                    "id": track_id,
                    "title": next_title,
                    "route_name": next_route,
                    "note": next_note,
                },
            }
        )

    async def handle_segments_delete_track(self, request, track_id: str):
        user, err = await self.require_member(request)
        if err:
            return err

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id FROM segment_tracks WHERE id = ? LIMIT 1"
            ).bind(track_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以刪除此軌跡"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM segment_track_points WHERE track_id = ?"
        ).bind(track_id).run()
        await self.env.DB.prepare(
            "DELETE FROM segment_tracks WHERE id = ?"
        ).bind(track_id).run()

        return json_response({"ok": True, "message": "已刪除實測軌跡"})

    async def handle_segments_download_track(self, request, track_id: str):
        _, err = await self.require_login(request)
        if err:
            return err

        row = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT t.id, t.title, t.route_name, t.recorded_at, t.note, p.points_json
                FROM segment_tracks t
                JOIN segment_track_points p ON p.track_id = t.id
                WHERE t.id = ?
                LIMIT 1
                """
            ).bind(track_id).first()
        )
        if row is None:
            return json_response({"ok": False, "error": "找不到這筆軌跡"}, 404)

        pts = safe_json_loads(row.get("points_json"), [])
        if not isinstance(pts, list) or len(pts) < 2:
            return json_response({"ok": False, "error": "軌跡點資料無效"}, 404)

        def xml_esc(text: str) -> str:
            return (
                str(text or "")
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )

        title = str(row.get("title") or "track").strip()
        desc_parts = [p for p in (row.get("route_name"), row.get("note")) if p]
        desc = " · ".join(str(p).strip() for p in desc_parts)

        # 依 recorded_at 建立基準起始時間（UTC），讓匯出 GPX 保留相對時間差
        base_dt = None
        rec_at = str(row.get("recorded_at") or "").strip()
        if len(rec_at) >= 10:
            try:
                base_dt = datetime.strptime(rec_at[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                base_dt = None

        segments_map = []
        cur_seg_id = None
        cur_seg_pts = []
        for pt in pts:
            if not isinstance(pt, (list, tuple)) or len(pt) < 3:
                continue
            seg_id = int(pt[8]) if len(pt) >= 9 else 0
            if cur_seg_pts and seg_id != cur_seg_id:
                segments_map.append(cur_seg_pts)
                cur_seg_pts = []
            cur_seg_id = seg_id
            cur_seg_pts.append(pt)
        if cur_seg_pts:
            segments_map.append(cur_seg_pts)

        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<gpx version="1.1" creator="CanyonCrest" xmlns="http://www.topografix.com/GPX/1/1">',
            "  <trk>",
            f"    <name>{xml_esc(title)}</name>",
        ]
        if desc:
            lines.append(f"    <desc>{xml_esc(desc)}</desc>")
        for seg_pts in segments_map:
            lines.append("    <trkseg>")
            for pt in seg_pts:
                lat = float(pt[0])
                lon = float(pt[1])
                ele = float(pt[2])
                c_ela = int(round(float(pt[7]))) if len(pt) >= 8 else 0
                if base_dt is not None:
                    ts_str = (base_dt + timedelta(seconds=max(0, c_ela))).strftime("%Y-%m-%dT%H:%M:%SZ")
                    lines.append(
                        f'      <trkpt lat="{lat:.6f}" lon="{lon:.6f}"><ele>{ele:.1f}</ele><time>{ts_str}</time></trkpt>'
                    )
                else:
                    lines.append(
                        f'      <trkpt lat="{lat:.6f}" lon="{lon:.6f}"><ele>{ele:.1f}</ele></trkpt>'
                    )
            lines.append("    </trkseg>")
        lines.extend(["  </trk>", "</gpx>"])
        gpx_xml = "\n".join(lines)

        return json_response(
            {
                "ok": True,
                "filename": f"{title}.gpx",
                "gpx_xml": gpx_xml,
            }
        )

    async def handle_segments_query_points(self, request):
        _, err = await self.require_login(request)
        if err:
            return err

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        from_lat = parse_finite_float(body.get("from_lat"))
        from_lon = parse_finite_float(body.get("from_lon"))
        to_lat = parse_finite_float(body.get("to_lat"))
        to_lon = parse_finite_float(body.get("to_lon"))
        if None in (from_lat, from_lon, to_lat, to_lon):
            return json_response({"ok": False, "error": "請提供有效的起點與終點座標"}, 400)
        if not (-90.0 <= from_lat <= 90.0 and -90.0 <= to_lat <= 90.0):
            return json_response({"ok": False, "error": "緯度超出範圍"}, 400)
        if not (-180.0 <= from_lon <= 180.0 and -180.0 <= to_lon <= 180.0):
            return json_response({"ok": False, "error": "經度超出範圍"}, 400)

        radius_raw = parse_finite_float(body.get("radius_m"), 80.0)
        base_radius_m = max(25.0, min(250.0, radius_raw))
        max_auto_radius_m = max(base_radius_m, 160.0)
        pad_deg = (max_auto_radius_m / 111000.0) + 0.002

        rows = rows_to_list(
            await self.env.DB.prepare(
                """
                SELECT
                  t.id, t.title, t.route_name, t.recorded_at, t.note,
                  u.display_name AS author_name,
                  p.points_json
                FROM segment_tracks t
                JOIN segment_track_points p ON p.track_id = t.id
                LEFT JOIN users u ON u.id = t.user_id
                WHERE t.min_lat <= ? AND t.max_lat >= ?
                  AND t.min_lon <= ? AND t.max_lon >= ?
                  AND t.min_lat <= ? AND t.max_lat >= ?
                  AND t.min_lon <= ? AND t.max_lon >= ?
                ORDER BY t.created_at DESC
                LIMIT 200
                """
            ).bind(
                from_lat + pad_deg,
                from_lat - pad_deg,
                from_lon + pad_deg,
                from_lon - pad_deg,
                to_lat + pad_deg,
                to_lat - pad_deg,
                to_lon + pad_deg,
                to_lon - pad_deg,
            ).all()
        )

        parsed_rows = [
            (row, safe_json_loads(row.get("points_json"), []))
            for row in rows
        ]

        def extract_tight_first(packed, lat1, lon1, lat2, lon2, max_rad_m: float):
            # 優先以緊密半徑（25m → 45m）比對，避免在陡坡之字彎誤抓到上方相鄰彎道而跳段
            radii = []
            for r in (25.0, 45.0, max_rad_m):
                if r <= max_rad_m and r not in radii:
                    radii.append(r)
            for r in radii:
                seg = extract_segment_between_points(packed, lat1, lon1, lat2, lon2, r)
                if seg is not None:
                    return seg
            return None

        direct_ab_m = haversine_meters(from_lat, from_lon, to_lat, to_lon)

        def build_match_entry(row, seg):
            return {
                "track_id": row["id"],
                "title": row.get("title") or "未命名軌跡",
                "route_name": row.get("route_name") or "",
                "recorded_at": row.get("recorded_at") or "",
                "note": row.get("note") or "",
                "author_name": row.get("author_name") or "未知會員",
                "distance_km": round(seg["distance_m"] / 1000.0, 2),
                "distance_m": seg["distance_m"],
                "ascent_m": int(round(seg["ascent_m"])),
                "descent_m": int(round(seg["descent_m"])),
                "from_ele_m": int(round(float(seg.get("from_ele_m") or 0))),
                "to_ele_m": int(round(float(seg.get("to_ele_m") or 0))),
                "moving_mins": clean_num(seg["moving_seconds"] / 60.0),
                "moving_seconds": seg["moving_seconds"],
                "paused_mins": clean_num(seg["paused_seconds"] / 60.0),
                "avg_speed_kmh": seg["avg_speed_kmh"],
                "slice_coords": seg["slice_coords"],
            }

        def run_match_pass(rad_m: float):
            found_matches = []
            rev_matches = []
            for row, packed in parsed_rows:
                seg = extract_tight_first(
                    packed, from_lat, from_lon, to_lat, to_lon, rad_m
                )
                if seg is not None:
                    found_matches.append(build_match_entry(row, seg))
                # 若沒有正向命中，或正向疑似為大繞路 O 型環線，也同步檢查反方向直達路徑
                if seg is None or float(seg["distance_m"]) > max(direct_ab_m * 2.2, 600.0):
                    rev = extract_tight_first(
                        packed, to_lat, to_lon, from_lat, from_lon, rad_m
                    )
                    if rev is not None:
                        rev_matches.append(build_match_entry(row, rev))
            return found_matches, rev_matches

        used_radius_m = base_radius_m
        matches, rev_matches = run_match_pass(used_radius_m)
        if not matches and used_radius_m < max_auto_radius_m:
            used_radius_m = max_auto_radius_m
            wider_matches, wider_rev_matches = run_match_pass(used_radius_m)
            if wider_matches:
                matches = wider_matches
            if len(wider_rev_matches) > len(rev_matches):
                rev_matches = wider_rev_matches

        # 過濾掉與最短直達路線相差過大的 O 型大繞路
        matches = filter_shortest_route_cluster(matches)
        rev_matches = filter_shortest_route_cluster(rev_matches)
        reverse_count = len(rev_matches)

        min_rev_dist = (
            min(float(m["distance_m"]) for m in rev_matches) if rev_matches else None
        )
        # 若正向唯一命中的是大繞路（比反向直達遠超過 2.2 倍且多出 800m 以上），捨棄大繞路改採近路推估
        if matches and min_rev_dist is not None:
            min_fwd_dist = min(float(m["distance_m"]) for m in matches)
            if min_fwd_dist > max(min_rev_dist * 2.2, min_rev_dist + 800.0):
                matches = []

        if not matches:
            # 跨軌跡岔路自動銜接（2-hop）：當 A、B 分屬不同路線 GPX 但於岔路交會時自動銜接
            rows_a_res, rows_b_res = await asyncio.gather(
                self.env.DB.prepare(
                    """
                    SELECT t.id, t.title, p.points_json
                    FROM segment_tracks t
                    JOIN segment_track_points p ON p.track_id = t.id
                    WHERE t.min_lat <= ? AND t.max_lat >= ?
                      AND t.min_lon <= ? AND t.max_lon >= ?
                    ORDER BY t.created_at DESC
                    LIMIT 80
                    """
                ).bind(
                    from_lat + pad_deg,
                    from_lat - pad_deg,
                    from_lon + pad_deg,
                    from_lon - pad_deg,
                ).all(),
                self.env.DB.prepare(
                    """
                    SELECT t.id, t.title, p.points_json
                    FROM segment_tracks t
                    JOIN segment_track_points p ON p.track_id = t.id
                    WHERE t.min_lat <= ? AND t.max_lat >= ?
                      AND t.min_lon <= ? AND t.max_lon >= ?
                    ORDER BY t.created_at DESC
                    LIMIT 80
                    """
                ).bind(
                    to_lat + pad_deg,
                    to_lat - pad_deg,
                    to_lon + pad_deg,
                    to_lon - pad_deg,
                ).all(),
            )
            parsed_a = [
                (r, safe_json_loads(r.get("points_json"), []))
                for r in rows_to_list(rows_a_res)
            ]
            parsed_b = [
                (r, safe_json_loads(r.get("points_json"), []))
                for r in rows_to_list(rows_b_res)
            ]

            stitched = find_cross_track_stitched_segment(
                parsed_a, parsed_b, from_lat, from_lon, to_lat, to_lon, max_auto_radius_m
            )
            stitched_is_giant_detour = bool(
                stitched is not None
                and min_rev_dist is not None
                and float(stitched["total_dist_m"]) > max(min_rev_dist * 2.2, min_rev_dist + 800.0)
            )
            if stitched is not None and not stitched_is_giant_detour:
                return json_response(
                    {
                        "ok": True,
                        "found": True,
                        "stitched": True,
                        "stitch_info": stitched["stitch_info"],
                        "sample_count": stitched["sample_count"],
                        "candidate_count": len(rows),
                        "reverse_count": reverse_count,
                        "radius_m": int(round(max_auto_radius_m)),
                        "summary": stitched["summary"],
                        "representative_coords": stitched["representative_coords"],
                        "matches": [],
                    }
                )

            # 若僅有反方向（B → A）直達實測，改以距離＋反轉高低差＋地形腳程推估 A → B
            if rev_matches:
                rev_est = estimate_forward_from_reverse_matches(rev_matches)
                if rev_est is not None:
                    return json_response(
                        {
                            "ok": True,
                            "found": True,
                            "reverse_estimated": True,
                            "reverse_estimate_info": rev_est["reverse_estimate_info"],
                            "sample_count": rev_est["sample_count"],
                            "candidate_count": len(rows),
                            "reverse_count": reverse_count,
                            "radius_m": int(round(used_radius_m)),
                            "summary": rev_est["summary"],
                            "representative_coords": rev_est["representative_coords"],
                            "matches": [],
                        }
                    )

            if reverse_count == 0:
                rev_stitched = find_cross_track_stitched_segment(
                    parsed_b, parsed_a, to_lat, to_lon, from_lat, from_lon, max_auto_radius_m
                )
                if rev_stitched is not None:
                    reverse_count = max(1, rev_stitched["sample_count"])

            return json_response(
                {
                    "ok": True,
                    "found": False,
                    "sample_count": 0,
                    "candidate_count": len(rows),
                    "reverse_count": reverse_count,
                    "radius_m": int(round(used_radius_m)),
                    "matches": [],
                }
            )

        mov_vals = sorted(m["moving_seconds"] / 60.0 for m in matches)
        dist_vals = sorted(m["distance_m"] for m in matches)
        asc_vals = sorted(float(m["ascent_m"]) for m in matches)
        desc_vals = sorted(float(m["descent_m"]) for m in matches)
        from_ele_vals = sorted(float(m["from_ele_m"]) for m in matches if m.get("from_ele_m"))
        to_ele_vals = sorted(float(m["to_ele_m"]) for m in matches if m.get("to_ele_m"))
        avg_paused = sum(m["paused_mins"] for m in matches) / len(matches)

        # 挑最接近距離中位數的軌跡片段當作地圖代表路線
        med_dist = calc_percentile(dist_vals, 0.5)
        rep_match = min(matches, key=lambda m: abs(m["distance_m"] - med_dist))

        matches.sort(key=lambda m: m["moving_seconds"])

        return json_response(
            {
                "ok": True,
                "found": True,
                "sample_count": len(matches),
                "candidate_count": len(rows),
                "reverse_count": reverse_count,
                "radius_m": int(round(used_radius_m)),
                "summary": {
                    "median_moving_mins": clean_num(calc_percentile(mov_vals, 0.5)),
                    "p25_moving_mins": clean_num(calc_percentile(mov_vals, 0.25)),
                    "p75_moving_mins": clean_num(calc_percentile(mov_vals, 0.75)),
                    "min_moving_mins": clean_num(mov_vals[0]),
                    "max_moving_mins": clean_num(mov_vals[-1]),
                    "median_distance_km": round(med_dist / 1000.0, 2),
                    "median_ascent_m": int(round(calc_percentile(asc_vals, 0.5))),
                    "median_descent_m": int(round(calc_percentile(desc_vals, 0.5))),
                    "from_ele_m": int(round(calc_percentile(from_ele_vals, 0.5))) if from_ele_vals else None,
                    "to_ele_m": int(round(calc_percentile(to_ele_vals, 0.5))) if to_ele_vals else None,
                    "avg_paused_mins": clean_num(avg_paused),
                },
                "representative_coords": rep_match["slice_coords"],
                "matches": matches,
            }
        )

    # ===== 路段實測行程規劃雲端紀錄庫 API =====
    async def _ensure_segment_plan_table(self):
        if getattr(self, "_segment_plan_table_ready", False):
            return
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS segment_plan_records (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL,
              title TEXT NOT NULL,
              note TEXT NOT NULL DEFAULT '',
              start_date TEXT NOT NULL DEFAULT '',
              days_json TEXT NOT NULL DEFAULT '[]',
              day_count INTEGER NOT NULL DEFAULT 0,
              segment_count INTEGER NOT NULL DEFAULT 0,
              total_base_mins INTEGER NOT NULL DEFAULT 0,
              total_walking_mins INTEGER NOT NULL DEFAULT 0,
              total_distance_km REAL NOT NULL DEFAULT 0,
              total_ascent_m INTEGER NOT NULL DEFAULT 0,
              total_descent_m INTEGER NOT NULL DEFAULT 0,
              created_at TEXT DEFAULT (datetime('now', '+8 hours')),
              updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
              FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_segment_plan_records_updated_at ON segment_plan_records(updated_at DESC)"
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_segment_plan_records_user_id ON segment_plan_records(user_id)"
        ).run()
        self._segment_plan_table_ready = True

    def _compute_segment_plan_stats(self, days: list):
        day_count = len(days)
        segment_count = 0
        total_base_mins = 0
        total_walking_mins = 0
        total_distance_km = 0.0
        total_ascent_m = 0
        total_descent_m = 0

        for day in days:
            if not isinstance(day, dict):
                continue
            ratios = day.get("ratios") if isinstance(day.get("ratios"), list) else []
            ratio_map = {}
            fallback_ratio = 1.0
            for idx, r in enumerate(ratios):
                if not isinstance(r, dict):
                    continue
                val = parse_finite_float(r.get("value"), 1.0)
                if val is None or val <= 0:
                    val = 1.0
                if idx == 0:
                    fallback_ratio = val
                rid = str(r.get("id") or "")
                if rid:
                    ratio_map[rid] = val

            rows = day.get("rows") if isinstance(day.get("rows"), list) else []
            for row in rows:
                if not isinstance(row, dict) or row.get("type") != "segment":
                    continue
                segment_count += 1
                base = max(0, int(round(parse_finite_float(row.get("baseMins"), 0.0) or 0.0)))
                mult = ratio_map.get(str(row.get("ratioId") or ""), fallback_ratio)
                total_base_mins += base
                total_walking_mins += int(round(base * mult))
                total_distance_km += max(0.0, parse_finite_float(row.get("distanceKm"), 0.0) or 0.0)
                total_ascent_m += max(0, int(round(parse_finite_float(row.get("ascentM"), 0.0) or 0.0)))
                total_descent_m += max(0, int(round(parse_finite_float(row.get("descentM"), 0.0) or 0.0)))

        return (
            day_count,
            segment_count,
            total_base_mins,
            total_walking_mins,
            round(total_distance_km, 2),
            total_ascent_m,
            total_descent_m,
        )

    async def handle_segments_list_plans(self, request):
        user, err = await self.require_login(request)
        if err:
            return err
        await self._ensure_segment_plan_table()

        result = await self.env.DB.prepare(
            """
            SELECT r.id, r.user_id, r.title, r.note, r.start_date,
                   r.day_count, r.segment_count, r.total_base_mins,
                   r.total_walking_mins, r.total_distance_km,
                   r.total_ascent_m, r.total_descent_m,
                   r.created_at, r.updated_at,
                   u.display_name AS author_name, u.username AS author_username
            FROM segment_plan_records r
            JOIN users u ON u.id = r.user_id
            ORDER BY r.updated_at DESC, r.created_at DESC
            LIMIT 300
            """
        ).all()
        rows = rows_to_list(result)
        records = []
        for r in rows:
            records.append(
                {
                    "id": r["id"],
                    "user_id": r["user_id"],
                    "title": r["title"],
                    "note": r.get("note") or "",
                    "start_date": r.get("start_date") or "",
                    "author_name": r.get("author_name") or "未知會員",
                    "author_username": r.get("author_username") or "",
                    "day_count": int(r.get("day_count") or 0),
                    "segment_count": int(r.get("segment_count") or 0),
                    "total_base_mins": int(r.get("total_base_mins") or 0),
                    "total_walking_mins": int(r.get("total_walking_mins") or 0),
                    "total_distance_km": round(float(r.get("total_distance_km") or 0), 2),
                    "total_ascent_m": int(r.get("total_ascent_m") or 0),
                    "total_descent_m": int(r.get("total_descent_m") or 0),
                    "created_at": r.get("created_at") or "",
                    "updated_at": r.get("updated_at") or "",
                    "is_mine": r["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, r["user_id"]),
                }
            )
        return json_response({"ok": True, "records": records})

    async def handle_segments_get_plan(self, request, record_id: str):
        user, err = await self.require_login(request)
        if err:
            return err
        await self._ensure_segment_plan_table()

        row = await self.env.DB.prepare(
            """
            SELECT r.*, u.display_name AS author_name, u.username AS author_username
            FROM segment_plan_records r
            JOIN users u ON u.id = r.user_id
            WHERE r.id = ?
            LIMIT 1
            """
        ).bind(record_id).first()
        rec = row_to_dict(row)
        if rec is None:
            return json_response({"ok": False, "error": "找不到這筆行程紀錄"}, 404)

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": rec["id"],
                    "user_id": rec["user_id"],
                    "title": rec["title"],
                    "note": rec.get("note") or "",
                    "start_date": rec.get("start_date") or "",
                    "author_name": rec.get("author_name") or "未知會員",
                    "author_username": rec.get("author_username") or "",
                    "days": safe_json_loads(rec.get("days_json"), []),
                    "day_count": int(rec.get("day_count") or 0),
                    "segment_count": int(rec.get("segment_count") or 0),
                    "total_base_mins": int(rec.get("total_base_mins") or 0),
                    "total_walking_mins": int(rec.get("total_walking_mins") or 0),
                    "total_distance_km": round(float(rec.get("total_distance_km") or 0), 2),
                    "total_ascent_m": int(rec.get("total_ascent_m") or 0),
                    "total_descent_m": int(rec.get("total_descent_m") or 0),
                    "created_at": rec.get("created_at") or "",
                    "updated_at": rec.get("updated_at") or "",
                    "is_mine": rec["user_id"] == user["id"],
                    "can_edit": can_edit_record(user, rec["user_id"]),
                },
            }
        )

    async def handle_segments_create_plan(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_segment_plan_table()

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        note = str(body.get("note", "")).strip()[:500]
        start_date = str(body.get("start_date", "")).strip()[:20]
        days = body.get("days")

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "行程名稱需為 1～100 字"}, 400)
        if not isinstance(days, list) or len(days) == 0:
            return json_response({"ok": False, "error": "行程天數資料不可為空"}, 400)

        days_json = json.dumps(days, ensure_ascii=False)
        if len(days_json.encode("utf-8")) > MAX_SEGMENT_PLAN_BYTES:
            return json_response({"ok": False, "error": "行程資料超過大小上限（2MB）"}, 400)

        (
            day_count,
            segment_count,
            total_base,
            total_walk,
            total_dist,
            total_asc,
            total_desc,
        ) = self._compute_segment_plan_stats(days)
        record_id = secrets.token_hex(16)

        await self.env.DB.prepare(
            """
            INSERT INTO segment_plan_records (
              id, user_id, title, note, start_date, days_json,
              day_count, segment_count, total_base_mins, total_walking_mins,
              total_distance_km, total_ascent_m, total_descent_m
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            record_id,
            user["id"],
            title,
            note,
            start_date,
            days_json,
            day_count,
            segment_count,
            total_base,
            total_walk,
            total_dist,
            total_asc,
            total_desc,
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT created_at, updated_at FROM segment_plan_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": user["id"],
                    "title": title,
                    "note": note,
                    "start_date": start_date,
                    "author_name": user["display_name"],
                    "author_username": user["username"],
                    "day_count": day_count,
                    "segment_count": segment_count,
                    "total_base_mins": total_base,
                    "total_walking_mins": total_walk,
                    "total_distance_km": total_dist,
                    "total_ascent_m": total_asc,
                    "total_descent_m": total_desc,
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                    "is_mine": True,
                    "can_edit": True,
                },
            },
            status=201,
        )

    async def handle_segments_update_plan(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_segment_plan_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT r.*, u.display_name AS author_name, u.username AS author_username
                FROM segment_plan_records r
                JOIN users u ON u.id = r.user_id
                WHERE r.id = ?
                LIMIT 1
                """
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆行程紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以修改此紀錄"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        note = str(body.get("note", "")).strip()[:500]
        start_date = str(body.get("start_date", "")).strip()[:20]
        days = body.get("days")

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "行程名稱需為 1～100 字"}, 400)
        if not isinstance(days, list) or len(days) == 0:
            return json_response({"ok": False, "error": "行程天數資料不可為空"}, 400)

        days_json = json.dumps(days, ensure_ascii=False)
        if len(days_json.encode("utf-8")) > MAX_SEGMENT_PLAN_BYTES:
            return json_response({"ok": False, "error": "行程資料超過大小上限（2MB）"}, 400)

        (
            day_count,
            segment_count,
            total_base,
            total_walk,
            total_dist,
            total_asc,
            total_desc,
        ) = self._compute_segment_plan_stats(days)

        await self.env.DB.prepare(
            """
            UPDATE segment_plan_records
            SET title = ?, note = ?, start_date = ?, days_json = ?,
                day_count = ?, segment_count = ?, total_base_mins = ?,
                total_walking_mins = ?, total_distance_km = ?,
                total_ascent_m = ?, total_descent_m = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            title,
            note,
            start_date,
            days_json,
            day_count,
            segment_count,
            total_base,
            total_walk,
            total_dist,
            total_asc,
            total_desc,
            record_id,
        ).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                "SELECT updated_at FROM segment_plan_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        ) or {}

        return json_response(
            {
                "ok": True,
                "record": {
                    "id": record_id,
                    "user_id": existing["user_id"],
                    "title": title,
                    "note": note,
                    "start_date": start_date,
                    "author_name": existing.get("author_name") or "未知會員",
                    "author_username": existing.get("author_username") or "",
                    "day_count": day_count,
                    "segment_count": segment_count,
                    "total_base_mins": total_base,
                    "total_walking_mins": total_walk,
                    "total_distance_km": total_dist,
                    "total_ascent_m": total_asc,
                    "total_descent_m": total_desc,
                    "created_at": existing.get("created_at") or "",
                    "updated_at": updated.get("updated_at") or "",
                    "is_mine": existing["user_id"] == user["id"],
                    "can_edit": True,
                },
            }
        )

    async def handle_segments_delete_plan(self, request, record_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_segment_plan_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id FROM segment_plan_records WHERE id = ? LIMIT 1"
            ).bind(record_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆行程紀錄"}, 404)
        if user["role"] != "admin" and existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原上傳者或管理者可以刪除此紀錄"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM segment_plan_records WHERE id = ?"
        ).bind(record_id).run()
        return json_response({"ok": True, "message": "已刪除雲端行程紀錄"})

    # ===== 意見回報 API =====
    async def _ensure_feedback_table(self):
        if getattr(self, "_feedback_table_ready", False):
            return
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS feedback_reports (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL,
              category TEXT NOT NULL DEFAULT 'bug',
              subject TEXT NOT NULL,
              page_name TEXT NOT NULL,
              feature_name TEXT NOT NULL DEFAULT '',
              content TEXT NOT NULL,
              image_keys_json TEXT NOT NULL DEFAULT '[]',
              status TEXT NOT NULL DEFAULT 'pending',
              admin_reply TEXT NOT NULL DEFAULT '',
              messages_json TEXT NOT NULL DEFAULT '[]',
              replied_by TEXT NOT NULL DEFAULT '',
              replied_at TEXT NOT NULL DEFAULT '',
              created_at TEXT DEFAULT (datetime('now', '+8 hours')),
              updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
              FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        ).run()
        try:
            await self.env.DB.prepare(
                "ALTER TABLE feedback_reports ADD COLUMN messages_json TEXT NOT NULL DEFAULT '[]'"
            ).run()
        except Exception:
            pass
        try:
            await self.env.DB.prepare(
                "ALTER TABLE feedback_reports ADD COLUMN category TEXT NOT NULL DEFAULT 'bug'"
            ).run()
        except Exception:
            pass
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_feedback_reports_user_created ON feedback_reports(user_id, created_at DESC)"
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_feedback_reports_status_created ON feedback_reports(status, created_at DESC)"
        ).run()
        self._feedback_table_ready = True

    def _extract_feedback_messages(self, row: dict) -> list:
        raw_msgs = safe_json_loads(row.get("messages_json"), [])
        msgs = []
        if isinstance(raw_msgs, list):
            for m in raw_msgs:
                if not isinstance(m, dict):
                    continue
                text = str(m.get("content") or "").strip()
                if not text:
                    continue
                msgs.append(
                    {
                        "id": str(m.get("id") or secrets.token_hex(8)),
                        "sender_id": str(m.get("sender_id") or ""),
                        "sender_name": str(m.get("sender_name") or "系統"),
                        "sender_role": str(m.get("sender_role") or "admin"),
                        "content": text,
                        "action": str(m.get("action") or "reply"),
                        "created_at": str(m.get("created_at") or ""),
                    }
                )
        # 向下相容舊資料：若 messages_json 為空但有舊 admin_reply，自動帶入為第一則管理員訊息
        if not msgs and str(row.get("admin_reply") or "").strip():
            msgs.append(
                {
                    "id": "legacy-reply",
                    "sender_id": str(row.get("replied_by") or ""),
                    "sender_name": str(row.get("replied_by_name") or "管理員"),
                    "sender_role": "admin",
                    "content": str(row.get("admin_reply") or "").strip(),
                    "action": "admin_reply",
                    "created_at": str(row.get("replied_at") or row.get("updated_at") or ""),
                }
            )
        return msgs

    def _serialize_feedback_row(self, row: dict, include_reporter: bool = False) -> dict:
        raw_keys = safe_json_loads(row.get("image_keys_json"), [])
        if not isinstance(raw_keys, list):
            raw_keys = []
        image_urls = [
            f"/api/feedback/media/{k}"
            for k in raw_keys
            if isinstance(k, str) and k.startswith("feedback/images/") and ".." not in k
        ]
        raw_status = str(row.get("status") or "pending").strip()
        if raw_status == "in_progress":
            raw_status = "pending"
        messages = self._extract_feedback_messages(row)
        raw_category = str(row.get("category") or "bug").strip().lower()
        category = "feature" if raw_category == "feature" else "bug"
        item = {
            "id": row["id"],
            "user_id": row["user_id"],
            "category": category,
            "subject": row.get("subject") or "",
            "page_name": row.get("page_name") or "",
            "feature_name": row.get("feature_name") or "",
            "content": row.get("content") or "",
            "image_urls": image_urls,
            "status": raw_status,
            "admin_reply": row.get("admin_reply") or "",
            "messages": messages,
            "replied_by": row.get("replied_by") or "",
            "replied_by_name": row.get("replied_by_name") or "",
            "replied_at": row.get("replied_at") or "",
            "created_at": row.get("created_at") or "",
            "updated_at": row.get("updated_at") or "",
        }
        if include_reporter:
            item["reporter_name"] = row.get("reporter_name") or "未知會員"
            item["reporter_username"] = row.get("reporter_username") or ""
            item["reporter_avatar_url"] = avatar_url_from_key(
                row.get("reporter_avatar_r2_key") or ""
            )
        return item

    async def handle_feedback_upload_image(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response(
                {"ok": False, "error": "尚未在 wrangler.jsonc 設定 MEDIA (R2) 儲存空間"}, 500
            )

        buf, content_type, ext, img_err = await self._read_and_validate_image_upload(
            request,
            MAX_IMAGE_BYTES,
            "單張圖片不可為空且須小於 5 MB",
        )
        if img_err:
            return img_err

        key = f"feedback/images/{user['id']}/{secrets.token_hex(16)}.{ext}"
        await bucket.put(
            key,
            buf,
            to_js_obj({"httpMetadata": {"contentType": content_type}}),
        )
        return json_response(
            {"ok": True, "key": key, "url": f"/api/feedback/media/{key}"},
            status=201,
        )

    async def handle_feedback_get_media(self, request, media_key: str):
        user, err = await self.require_login(request)
        if err:
            return err

        if not media_key.startswith("feedback/images/") or ".." in media_key:
            return json_response({"ok": False, "error": "無效的圖片路徑"}, 400)

        is_owner = media_key.startswith(f"feedback/images/{user['id']}/")
        if not is_owner and user["role"] != "admin":
            return json_response({"ok": False, "error": "無權限檢視此圖片"}, 403)

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        obj = await bucket.get(media_key)
        if is_nullish(obj):
            return json_response({"ok": False, "error": "找不到圖片"}, 404)

        content_type = "image/webp"
        http_meta = getattr(obj, "httpMetadata", None)
        if not is_nullish(http_meta):
            meta_ct = getattr(http_meta, "contentType", None)
            if not is_nullish(meta_ct) and str(meta_ct):
                content_type = str(meta_ct)

        return JsResponse.new(
            obj.body,
            to_js_obj(
                {
                    "status": 200,
                    "headers": {
                        "Content-Type": content_type,
                        "Cache-Control": "private, max-age=31536000, immutable",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                    },
                }
            ),
        )

    async def handle_feedback_list_mine(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_feedback_table()

        result = await self.env.DB.prepare(
            """
            SELECT f.id, f.user_id, COALESCE(f.category, 'bug') AS category,
                   f.subject, f.page_name, f.feature_name,
                   f.content, f.image_keys_json, f.status,
                   f.admin_reply, f.messages_json, f.replied_by, f.replied_at,
                   f.created_at, f.updated_at,
                   COALESCE(ru.display_name, '') AS replied_by_name
            FROM feedback_reports f
            LEFT JOIN users ru ON ru.id = f.replied_by
            WHERE f.user_id = ?
            ORDER BY f.updated_at DESC, f.created_at DESC
            LIMIT 200
            """
        ).bind(user["id"]).all()
        rows = rows_to_list(result)
        reports = [self._serialize_feedback_row(r, include_reporter=False) for r in rows]
        return json_response({"ok": True, "reports": reports})

    async def handle_feedback_create(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_feedback_table()

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        raw_category = str(body.get("category", "bug")).strip().lower()
        category = "feature" if raw_category == "feature" else "bug"
        subject = str(body.get("subject", "")).strip()
        page_name = str(body.get("page_name", "")).strip()
        feature_name = str(body.get("feature_name", "")).strip()
        content = str(body.get("content", "")).strip()

        if not (1 <= len(subject) <= 100):
            return json_response({"ok": False, "error": "主題為必填，且需為 1～100 字"}, 400)
        if category == "feature":
            if not page_name:
                page_name = "許願功能"
            if len(page_name) > 80:
                return json_response({"ok": False, "error": "相關頁面不可超過 80 字"}, 400)
            if len(feature_name) > 100:
                return json_response({"ok": False, "error": "功能欄位不可超過 100 字"}, 400)
        else:
            if not (1 <= len(page_name) <= 80):
                return json_response({"ok": False, "error": "請選擇或填寫問題頁面（1～80 字）"}, 400)
            if not (1 <= len(feature_name) <= 100):
                return json_response({"ok": False, "error": "請填寫發生問題的功能（1～100 字）"}, 400)
        if not (1 <= len(content) <= 3000):
            return json_response({"ok": False, "error": "詳細內容為必填，且需為 1～3000 字"}, 400)

        raw_keys = body.get("image_keys") or []
        if not isinstance(raw_keys, list):
            return json_response({"ok": False, "error": "照片清單格式錯誤"}, 400)
        if len(raw_keys) > MAX_FEEDBACK_IMAGES:
            return json_response(
                {"ok": False, "error": f"單筆回報最多可夾帶 {MAX_FEEDBACK_IMAGES} 張照片"}, 400
            )

        own_prefix = f"feedback/images/{user['id']}/"
        cleaned_keys = []
        for k in raw_keys:
            if not isinstance(k, str) or not k.startswith(own_prefix) or ".." in k:
                return json_response({"ok": False, "error": "包含無效的照片路徑"}, 400)
            if k not in cleaned_keys:
                cleaned_keys.append(k)

        report_id = secrets.token_hex(16)
        image_keys_json = json.dumps(cleaned_keys, ensure_ascii=False)

        await self.env.DB.prepare(
            """
            INSERT INTO feedback_reports (
              id, user_id, category, subject, page_name, feature_name, content, image_keys_json, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """
        ).bind(
            report_id,
            user["id"],
            category,
            subject,
            page_name,
            feature_name,
            content,
            image_keys_json,
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.user_id, COALESCE(f.category, 'bug') AS category,
                   f.subject, f.page_name, f.feature_name,
                       f.content, f.image_keys_json, f.status,
                       f.admin_reply, f.messages_json, f.replied_by, f.replied_at,
                       f.created_at, f.updated_at,
                       '' AS replied_by_name
                FROM feedback_reports f
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        return json_response(
            {
                "ok": True,
                "report": self._serialize_feedback_row(saved, include_reporter=False),
            },
            status=201,
        )

    async def handle_feedback_user_reply(self, request, report_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_feedback_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.user_id, f.status, f.admin_reply, f.messages_json,
                       f.replied_by, f.replied_at, f.updated_at,
                       COALESCE(ru.display_name, '') AS replied_by_name
                FROM feedback_reports f
                LEFT JOIN users ru ON ru.id = f.replied_by
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆意見回報"}, 404)
        if existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原提案人可以回覆此案件"}, 403)
        if existing.get("status") == "closed":
            return json_response({"ok": False, "error": "此案件已結案，無法再新增回覆"}, 400)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        message_text = str(body.get("message", "")).strip()
        if not (1 <= len(message_text) <= 2000):
            return json_response({"ok": False, "error": "回覆內容需為 1～2000 字"}, 400)

        messages = self._extract_feedback_messages(existing)
        now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S")
        messages.append(
            {
                "id": secrets.token_hex(8),
                "sender_id": user["id"],
                "sender_name": user["display_name"],
                "sender_role": "member",
                "content": message_text,
                "action": "user_reply",
                "created_at": now_str,
            }
        )
        # 若原本為「已處理完成」，提案人回覆代表尚未完全解決，自動回到「待處理」提醒管理員
        next_status = "pending"

        await self.env.DB.prepare(
            """
            UPDATE feedback_reports
            SET status = ?,
                messages_json = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(next_status, json.dumps(messages, ensure_ascii=False), report_id).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.user_id, COALESCE(f.category, 'bug') AS category,
                   f.subject, f.page_name, f.feature_name,
                       f.content, f.image_keys_json, f.status,
                       f.admin_reply, f.messages_json, f.replied_by, f.replied_at,
                       f.created_at, f.updated_at,
                       COALESCE(ru.display_name, '') AS replied_by_name
                FROM feedback_reports f
                LEFT JOIN users ru ON ru.id = f.replied_by
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        return json_response(
            {
                "ok": True,
                "report": self._serialize_feedback_row(updated, include_reporter=False),
            }
        )

    async def handle_feedback_user_confirm_resolved(self, request, report_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_feedback_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.user_id, f.status, f.admin_reply, f.messages_json,
                       f.replied_by, f.replied_at, f.updated_at,
                       COALESCE(ru.display_name, '') AS replied_by_name
                FROM feedback_reports f
                LEFT JOIN users ru ON ru.id = f.replied_by
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆意見回報"}, 404)
        if existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有原提案人可以確認結案"}, 403)
        if existing.get("status") == "closed":
            return json_response({"ok": False, "error": "此案件已經結案"}, 400)

        body = await read_json_body(request) or {}
        note_text = str(body.get("message", "")).strip()[:500]
        messages = self._extract_feedback_messages(existing)
        now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S")
        messages.append(
            {
                "id": secrets.token_hex(8),
                "sender_id": user["id"],
                "sender_name": user["display_name"],
                "sender_role": "member",
                "content": note_text or "已確認問題解決，案件結案。",
                "action": "user_confirm_resolved",
                "created_at": now_str,
            }
        )

        await self.env.DB.prepare(
            """
            UPDATE feedback_reports
            SET status = 'closed',
                messages_json = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(json.dumps(messages, ensure_ascii=False), report_id).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.user_id, COALESCE(f.category, 'bug') AS category,
                   f.subject, f.page_name, f.feature_name,
                       f.content, f.image_keys_json, f.status,
                       f.admin_reply, f.messages_json, f.replied_by, f.replied_at,
                       f.created_at, f.updated_at,
                       COALESCE(ru.display_name, '') AS replied_by_name
                FROM feedback_reports f
                LEFT JOIN users ru ON ru.id = f.replied_by
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        return json_response(
            {
                "ok": True,
                "report": self._serialize_feedback_row(updated, include_reporter=False),
            }
        )

    async def handle_admin_list_feedback(self, request):
        _, err = await self.require_admin(request)
        if err:
            return err
        await self._ensure_feedback_table()

        result = await self.env.DB.prepare(
            """
            SELECT f.id, f.user_id, COALESCE(f.category, 'bug') AS category,
                   f.subject, f.page_name, f.feature_name,
                   f.content, f.image_keys_json, f.status,
                   f.admin_reply, f.messages_json, f.replied_by, f.replied_at,
                   f.created_at, f.updated_at,
                   COALESCE(u.display_name, '未知會員') AS reporter_name,
                   COALESCE(u.username, '') AS reporter_username,
                   COALESCE(p.avatar_r2_key, '') AS reporter_avatar_r2_key,
                   COALESCE(ru.display_name, '') AS replied_by_name
            FROM feedback_reports f
            LEFT JOIN users u ON u.id = f.user_id
            LEFT JOIN user_profiles p ON p.user_id = f.user_id
            LEFT JOIN users ru ON ru.id = f.replied_by
            ORDER BY
              CASE f.status
                WHEN 'pending' THEN 0
                WHEN 'in_progress' THEN 0
                WHEN 'resolved' THEN 1
                ELSE 2
              END,
              f.updated_at DESC,
              f.created_at DESC
            LIMIT 300
            """
        ).all()
        rows = rows_to_list(result)
        reports = [self._serialize_feedback_row(r, include_reporter=True) for r in rows]
        return json_response({"ok": True, "reports": reports})

    async def handle_admin_update_feedback(self, request, report_id: str):
        admin_user, err = await self.require_admin(request)
        if err:
            return err
        await self._ensure_feedback_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.status, f.admin_reply, f.messages_json,
                       f.replied_by, f.replied_at, f.updated_at,
                       COALESCE(ru.display_name, '') AS replied_by_name
                FROM feedback_reports f
                LEFT JOIN users ru ON ru.id = f.replied_by
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆意見回報"}, 404)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        next_status = str(body.get("status", "")).strip()
        new_reply = str(body.get("reply") if "reply" in body else body.get("admin_reply", "")).strip()

        if next_status not in ALLOWED_FEEDBACK_STATUSES:
            return json_response({"ok": False, "error": "無效的處理狀態"}, 400)
        if len(new_reply) > 3000:
            return json_response({"ok": False, "error": "回覆內容最多 3000 字"}, 400)

        messages = self._extract_feedback_messages(existing)
        latest_admin_reply = existing.get("admin_reply") or ""
        if new_reply:
            now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S")
            messages.append(
                {
                    "id": secrets.token_hex(8),
                    "sender_id": admin_user["id"],
                    "sender_name": admin_user["display_name"],
                    "sender_role": "admin",
                    "content": new_reply,
                    "action": "admin_resolve" if next_status == "resolved" else "admin_reply",
                    "created_at": now_str,
                }
            )
            latest_admin_reply = new_reply

        await self.env.DB.prepare(
            """
            UPDATE feedback_reports
            SET status = ?,
                admin_reply = ?,
                messages_json = ?,
                replied_by = ?,
                replied_at = datetime('now', '+8 hours'),
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            next_status,
            latest_admin_reply,
            json.dumps(messages, ensure_ascii=False),
            admin_user["id"],
            report_id,
        ).run()

        updated = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT f.id, f.user_id, COALESCE(f.category, 'bug') AS category,
                   f.subject, f.page_name, f.feature_name,
                       f.content, f.image_keys_json, f.status,
                       f.admin_reply, f.messages_json, f.replied_by, f.replied_at,
                       f.created_at, f.updated_at,
                       COALESCE(u.display_name, '未知會員') AS reporter_name,
                       COALESCE(u.username, '') AS reporter_username,
                       COALESCE(p.avatar_r2_key, '') AS reporter_avatar_r2_key,
                       COALESCE(ru.display_name, '') AS replied_by_name
                FROM feedback_reports f
                LEFT JOIN users u ON u.id = f.user_id
                LEFT JOIN user_profiles p ON p.user_id = f.user_id
                LEFT JOIN users ru ON ru.id = f.replied_by
                WHERE f.id = ?
                LIMIT 1
                """
            ).bind(report_id).first()
        )
        return json_response(
            {
                "ok": True,
                "report": self._serialize_feedback_row(updated, include_reporter=True),
            }
        )

    async def handle_admin_delete_feedback(self, request, report_id: str):
        _, err = await self.require_admin(request)
        if err:
            return err
        await self._ensure_feedback_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, image_keys_json FROM feedback_reports WHERE id = ? LIMIT 1"
            ).bind(report_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆意見回報"}, 404)

        image_keys = safe_json_loads(existing.get("image_keys_json"), [])
        bucket = self.get_media_bucket()
        if bucket is not None and isinstance(image_keys, list):
            for key in image_keys:
                if isinstance(key, str) and key.startswith("feedback/images/") and ".." not in key:
                    try:
                        await bucket.delete(key)
                    except Exception:
                        pass

        await self.env.DB.prepare(
            "DELETE FROM feedback_reports WHERE id = ?"
        ).bind(report_id).run()
        return json_response({"ok": True, "message": "已刪除此筆意見回報"})

    # ===== 個人技術筆記與分享群組 API =====
    async def _ensure_tech_notes_tables(self):
        if getattr(self, "_tech_notes_tables_ready", False):
            return
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS tech_notes (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL,
              title TEXT NOT NULL,
              category TEXT NOT NULL DEFAULT '未分類',
              tags_json TEXT NOT NULL DEFAULT '[]',
              summary TEXT NOT NULL DEFAULT '',
              content_md TEXT NOT NULL DEFAULT '',
              image_keys_json TEXT NOT NULL DEFAULT '[]',
              visibility TEXT NOT NULL DEFAULT 'private',
              created_at TEXT DEFAULT (datetime('now', '+8 hours')),
              updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
              FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_tech_notes_user_updated ON tech_notes(user_id, updated_at DESC)"
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_tech_notes_visibility_updated ON tech_notes(visibility, updated_at DESC)"
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_tech_notes_category ON tech_notes(category)"
        ).run()
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS tech_note_shares (
              note_id TEXT NOT NULL,
              target_user_id TEXT NOT NULL,
              created_at TEXT DEFAULT (datetime('now', '+8 hours')),
              PRIMARY KEY (note_id, target_user_id),
              FOREIGN KEY (note_id) REFERENCES tech_notes(id) ON DELETE CASCADE,
              FOREIGN KEY (target_user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_tech_note_shares_target ON tech_note_shares(target_user_id, note_id)"
        ).run()
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS tech_note_share_groups (
              id TEXT PRIMARY KEY,
              owner_id TEXT NOT NULL,
              name TEXT NOT NULL,
              member_ids_json TEXT NOT NULL DEFAULT '[]',
              created_at TEXT DEFAULT (datetime('now', '+8 hours')),
              updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
              FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_tech_note_groups_owner ON tech_note_share_groups(owner_id, updated_at DESC)"
        ).run()
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS tech_note_group_shares (
              note_id TEXT NOT NULL,
              group_id TEXT NOT NULL,
              created_at TEXT DEFAULT (datetime('now', '+8 hours')),
              PRIMARY KEY (note_id, group_id),
              FOREIGN KEY (note_id) REFERENCES tech_notes(id) ON DELETE CASCADE,
              FOREIGN KEY (group_id) REFERENCES tech_note_share_groups(id) ON DELETE CASCADE
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_tech_note_group_shares_group ON tech_note_group_shares(group_id, note_id)"
        ).run()
        self._tech_notes_tables_ready = True

    def _build_note_preview_text(self, summary: str, content_md: str) -> str:
        s = str(summary or "").strip()
        if s:
            return s[:180]
        raw = str(content_md or "")
        raw = re.sub(r"```[\s\S]*?```", " ", raw)
        raw = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", raw)
        raw = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", raw)
        raw = re.sub(r"[#>*`~_|-]+", " ", raw)
        raw = re.sub(r"\s+", " ", raw).strip()
        return raw[:180]

    def _clean_note_tags(self, raw_tags) -> list:
        if not isinstance(raw_tags, list):
            return []
        cleaned = []
        for t in raw_tags:
            s = str(t or "").strip()
            if not s:
                continue
            s = s[:30]
            if s not in cleaned:
                cleaned.append(s)
            if len(cleaned) >= 12:
                break
        return cleaned

    def _extract_allowed_note_image_keys(self, content_md: str, raw_keys, own_prefix: str, existing_keys=None) -> list:
        existing_set = set(existing_keys or [])
        candidates = []
        if isinstance(raw_keys, list):
            candidates.extend(raw_keys)
        for m in NOTE_IMAGE_KEY_RE.finditer(str(content_md or "")):
            candidates.append(m.group(1))
        cleaned = []
        for k in candidates:
            if not isinstance(k, str) or ".." in k:
                continue
            if not (k.startswith(own_prefix) or k in existing_set):
                continue
            if k not in cleaned:
                cleaned.append(k)
            if len(cleaned) >= 100:
                break
        return cleaned

    async def _can_user_view_note(self, user: dict, note_row: dict) -> bool:
        if not note_row:
            return False
        vis = str(note_row.get("visibility") or "private")
        if vis == "public":
            return True
        if user.get("role") == "guest":
            return False
        if note_row.get("user_id") == user["id"]:
            return True
        if vis != "shared":
            return False

        direct = await self.env.DB.prepare(
            "SELECT 1 AS ok FROM tech_note_shares WHERE note_id = ? AND target_user_id = ? LIMIT 1"
        ).bind(note_row["id"], user["id"]).first()
        if not is_nullish(direct):
            return True

        g_res = await self.env.DB.prepare(
            """
            SELECT g.member_ids_json
            FROM tech_note_group_shares gs
            INNER JOIN tech_note_share_groups g ON g.id = gs.group_id
            WHERE gs.note_id = ?
            """
        ).bind(note_row["id"]).all()
        for g_row in rows_to_list(g_res):
            mids = safe_json_loads(g_row.get("member_ids_json"), [])
            if isinstance(mids, list) and user["id"] in mids:
                return True
        return False

    async def _validate_member_ids(self, raw_ids, exclude_user_id: str) -> list:
        if not isinstance(raw_ids, list):
            return []
        unique_ids = []
        for uid in raw_ids:
            s = str(uid or "").strip()
            if s and s != exclude_user_id and s not in unique_ids:
                unique_ids.append(s)
            if len(unique_ids) >= 200:
                break
        if not unique_ids:
            return []
        placeholders = ",".join(["?"] * len(unique_ids))
        res = await self.env.DB.prepare(
            f"""
            SELECT id
            FROM users
            WHERE id IN ({placeholders})
              AND status = 'approved'
              AND role IN ('member', 'admin')
            """
        ).bind(*unique_ids).all()
        valid_set = {r["id"] for r in rows_to_list(res)}
        return [uid for uid in unique_ids if uid in valid_set]

    async def _validate_owner_group_ids(self, raw_group_ids, owner_id: str) -> list:
        if not isinstance(raw_group_ids, list):
            return []
        unique_ids = []
        for gid in raw_group_ids:
            s = str(gid or "").strip()
            if s and s not in unique_ids:
                unique_ids.append(s)
            if len(unique_ids) >= 50:
                break
        if not unique_ids:
            return []
        placeholders = ",".join(["?"] * len(unique_ids))
        res = await self.env.DB.prepare(
            f"""
            SELECT id
            FROM tech_note_share_groups
            WHERE owner_id = ? AND id IN ({placeholders})
            """
        ).bind(owner_id, *unique_ids).all()
        valid_set = {r["id"] for r in rows_to_list(res)}
        return [gid for gid in unique_ids if gid in valid_set]

    async def _sync_note_shares(self, note_id: str, visibility: str, user_ids: list, group_ids: list):
        await self.env.DB.prepare(
            "DELETE FROM tech_note_shares WHERE note_id = ?"
        ).bind(note_id).run()
        await self.env.DB.prepare(
            "DELETE FROM tech_note_group_shares WHERE note_id = ?"
        ).bind(note_id).run()
        if visibility != "shared":
            return
        for uid in user_ids:
            await self.env.DB.prepare(
                "INSERT OR IGNORE INTO tech_note_shares (note_id, target_user_id) VALUES (?, ?)"
            ).bind(note_id, uid).run()
        for gid in group_ids:
            await self.env.DB.prepare(
                "INSERT OR IGNORE INTO tech_note_group_shares (note_id, group_id) VALUES (?, ?)"
            ).bind(note_id, gid).run()

    async def _get_note_share_details(self, note_id: str) -> dict:
        u_res = await self.env.DB.prepare(
            """
            SELECT u.id, u.display_name, u.username,
                   COALESCE(p.avatar_r2_key, '') AS avatar_r2_key
            FROM tech_note_shares s
            INNER JOIN users u ON u.id = s.target_user_id
            LEFT JOIN user_profiles p ON p.user_id = u.id
            WHERE s.note_id = ? AND u.status = 'approved' AND u.role IN ('member', 'admin')
            ORDER BY u.display_name ASC
            """
        ).bind(note_id).all()
        shared_users = [
            {
                "id": r["id"],
                "display_name": r.get("display_name") or r.get("username") or "",
                "username": r.get("username") or "",
                "avatar_url": avatar_url_from_key(r.get("avatar_r2_key") or ""),
            }
            for r in rows_to_list(u_res)
        ]

        g_res = await self.env.DB.prepare(
            """
            SELECT g.id, g.name, g.member_ids_json
            FROM tech_note_group_shares gs
            INNER JOIN tech_note_share_groups g ON g.id = gs.group_id
            WHERE gs.note_id = ?
            ORDER BY g.name ASC
            """
        ).bind(note_id).all()
        shared_groups = []
        for r in rows_to_list(g_res):
            mids = safe_json_loads(r.get("member_ids_json"), [])
            if not isinstance(mids, list):
                mids = []
            shared_groups.append(
                {
                    "id": r["id"],
                    "name": r.get("name") or "",
                    "member_count": len(mids),
                }
            )
        return {
            "shared_user_ids": [u["id"] for u in shared_users],
            "shared_users": shared_users,
            "shared_group_ids": [g["id"] for g in shared_groups],
            "shared_groups": shared_groups,
        }

    def _serialize_note_summary(self, row: dict, user: dict, share_meta=None) -> dict:
        is_mine = user.get("role") != "guest" and row.get("user_id") == user["id"]
        tags = safe_json_loads(row.get("tags_json"), [])
        if not isinstance(tags, list):
            tags = []
        meta = share_meta or {}
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "title": row.get("title") or "未命名筆記",
            "category": row.get("category") or "未分類",
            "tags": tags,
            "summary": row.get("summary") or "",
            "preview_text": self._build_note_preview_text(
                row.get("summary") or "", row.get("content_md") or ""
            ),
            "visibility": row.get("visibility") or "private",
            "author_name": row.get("author_name") or "未知會員",
            "author_username": row.get("author_username") or "",
            "author_avatar_url": avatar_url_from_key(row.get("author_avatar_r2_key") or ""),
            "is_mine": is_mine,
            "can_edit": is_mine,
            "shared_user_count": int(meta.get("user_count", 0)),
            "shared_group_count": int(meta.get("group_count", 0)),
            "shared_via": meta.get("shared_via") or "",
            "created_at": row.get("created_at") or "",
            "updated_at": row.get("updated_at") or "",
        }

    async def handle_notes_upload_image(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response(
                {"ok": False, "error": "尚未在 wrangler.jsonc 設定 MEDIA (R2) 儲存空間"}, 500
            )

        buf, content_type, ext, img_err = await self._read_and_validate_image_upload(
            request,
            MAX_IMAGE_BYTES,
            "單張圖片不可為空且須小於 5 MB",
        )
        if img_err:
            return img_err

        key = f"notes/images/{user['id']}/{secrets.token_hex(16)}.{ext}"
        await bucket.put(
            key,
            buf,
            to_js_obj({"httpMetadata": {"contentType": content_type}}),
        )
        return json_response(
            {"ok": True, "key": key, "url": f"/api/notes/media/{key}"},
            status=201,
        )

    async def handle_notes_get_media(self, request, media_key: str):
        user, err = await self.require_login(request)
        if err:
            return err

        if not media_key.startswith("notes/images/") or ".." in media_key:
            return json_response({"ok": False, "error": "無效的圖片路徑"}, 400)

        is_owner = (
            user.get("role") != "guest"
            and media_key.startswith(f"notes/images/{user['id']}/")
        )
        if not is_owner:
            await self._ensure_tech_notes_tables()
            like_pat = f"%{media_key}%"
            note_res = await self.env.DB.prepare(
                """
                SELECT id, user_id, visibility
                FROM tech_notes
                WHERE image_keys_json LIKE ? OR content_md LIKE ?
                LIMIT 10
                """
            ).bind(like_pat, like_pat).all()
            allowed = False
            for nrow in rows_to_list(note_res):
                if await self._can_user_view_note(user, nrow):
                    allowed = True
                    break
            if not allowed:
                return json_response({"ok": False, "error": "無權限檢視此筆記圖片"}, 403)

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        obj = await bucket.get(media_key)
        if is_nullish(obj):
            return json_response({"ok": False, "error": "找不到圖片"}, 404)

        content_type = "image/webp"
        http_meta = getattr(obj, "httpMetadata", None)
        if not is_nullish(http_meta):
            meta_ct = getattr(http_meta, "contentType", None)
            if not is_nullish(meta_ct) and str(meta_ct):
                content_type = str(meta_ct)

        return JsResponse.new(
            obj.body,
            to_js_obj(
                {
                    "status": 200,
                    "headers": {
                        "Content-Type": content_type,
                        "Cache-Control": "private, max-age=31536000, immutable",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                    },
                }
            ),
        )

    async def handle_notes_list_members(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        res = await self.env.DB.prepare(
            """
            SELECT u.id, u.username, u.display_name,
                   COALESCE(p.avatar_r2_key, '') AS avatar_r2_key
            FROM users u
            LEFT JOIN user_profiles p ON p.user_id = u.id
            WHERE u.status = 'approved'
              AND u.role IN ('member', 'admin')
              AND u.id != ?
            ORDER BY u.display_name ASC, u.username ASC
            LIMIT 500
            """
        ).bind(user["id"]).all()
        members = [
            {
                "id": r["id"],
                "username": r.get("username") or "",
                "display_name": r.get("display_name") or r.get("username") or "",
                "avatar_url": avatar_url_from_key(r.get("avatar_r2_key") or ""),
            }
            for r in rows_to_list(res)
        ]
        return json_response({"ok": True, "members": members})

    async def handle_notes_list_groups(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        res = await self.env.DB.prepare(
            """
            SELECT id, owner_id, name, member_ids_json, created_at, updated_at
            FROM tech_note_share_groups
            WHERE owner_id = ?
            ORDER BY updated_at DESC, name ASC
            LIMIT 100
            """
        ).bind(user["id"]).all()
        groups = []
        for r in rows_to_list(res):
            mids = safe_json_loads(r.get("member_ids_json"), [])
            if not isinstance(mids, list):
                mids = []
            groups.append(
                {
                    "id": r["id"],
                    "name": r.get("name") or "",
                    "member_ids": mids,
                    "member_count": len(mids),
                    "created_at": r.get("created_at") or "",
                    "updated_at": r.get("updated_at") or "",
                }
            )
        return json_response({"ok": True, "groups": groups})

    async def handle_notes_create_group(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        name = str(body.get("name", "")).strip()
        if not (1 <= len(name) <= 50):
            return json_response({"ok": False, "error": "群組名稱需為 1～50 字"}, 400)

        member_ids = await self._validate_member_ids(body.get("member_ids") or [], user["id"])
        group_id = secrets.token_hex(16)
        await self.env.DB.prepare(
            """
            INSERT INTO tech_note_share_groups (id, owner_id, name, member_ids_json)
            VALUES (?, ?, ?, ?)
            """
        ).bind(
            group_id,
            user["id"],
            name,
            json.dumps(member_ids, ensure_ascii=False),
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, name, member_ids_json, created_at, updated_at FROM tech_note_share_groups WHERE id = ? LIMIT 1"
            ).bind(group_id).first()
        )
        return json_response(
            {
                "ok": True,
                "group": {
                    "id": saved["id"],
                    "name": saved["name"],
                    "member_ids": member_ids,
                    "member_count": len(member_ids),
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                },
            },
            status=201,
        )

    async def handle_notes_update_group(self, request, group_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, owner_id FROM tech_note_share_groups WHERE id = ? LIMIT 1"
            ).bind(group_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這個分享群組"}, 404)
        if existing["owner_id"] != user["id"]:
            return json_response({"ok": False, "error": "無權限修改他人的分享群組"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        name = str(body.get("name", "")).strip()
        if not (1 <= len(name) <= 50):
            return json_response({"ok": False, "error": "群組名稱需為 1～50 字"}, 400)

        member_ids = await self._validate_member_ids(body.get("member_ids") or [], user["id"])
        await self.env.DB.prepare(
            """
            UPDATE tech_note_share_groups
            SET name = ?,
                member_ids_json = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(name, json.dumps(member_ids, ensure_ascii=False), group_id).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, name, member_ids_json, created_at, updated_at FROM tech_note_share_groups WHERE id = ? LIMIT 1"
            ).bind(group_id).first()
        )
        return json_response(
            {
                "ok": True,
                "group": {
                    "id": saved["id"],
                    "name": saved["name"],
                    "member_ids": member_ids,
                    "member_count": len(member_ids),
                    "created_at": saved.get("created_at") or "",
                    "updated_at": saved.get("updated_at") or "",
                },
            }
        )

    async def handle_notes_delete_group(self, request, group_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, owner_id FROM tech_note_share_groups WHERE id = ? LIMIT 1"
            ).bind(group_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這個分享群組"}, 404)
        if existing["owner_id"] != user["id"]:
            return json_response({"ok": False, "error": "無權限刪除他人的分享群組"}, 403)

        await self.env.DB.prepare(
            "DELETE FROM tech_note_group_shares WHERE group_id = ?"
        ).bind(group_id).run()
        await self.env.DB.prepare(
            "DELETE FROM tech_note_share_groups WHERE id = ?"
        ).bind(group_id).run()
        return json_response({"ok": True, "message": "已刪除分享群組"})

    async def handle_notes_list(self, request):
        user, err = await self.require_login(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        if user.get("role") == "guest":
            res = await self.env.DB.prepare(
                """
                SELECT n.id, n.user_id, n.title, n.category, n.tags_json,
                       n.summary, n.content_md, n.visibility,
                       n.created_at, n.updated_at,
                       COALESCE(u.display_name, '未知會員') AS author_name,
                       COALESCE(u.username, '') AS author_username,
                       COALESCE(p.avatar_r2_key, '') AS author_avatar_r2_key
                FROM tech_notes n
                LEFT JOIN users u ON u.id = n.user_id
                LEFT JOIN user_profiles p ON p.user_id = n.user_id
                WHERE n.visibility = 'public'
                ORDER BY n.updated_at DESC, n.created_at DESC
                LIMIT 300
                """
            ).all()
            notes = [self._serialize_note_summary(r, user) for r in rows_to_list(res)]
            return json_response({"ok": True, "notes": notes})

        uid = user["id"]

        # 1. 找出所有「指定分享給我」的 note_id 與來源說明（直接指定 vs 群組）
        shared_via_map = {}
        direct_res = await self.env.DB.prepare(
            "SELECT note_id FROM tech_note_shares WHERE target_user_id = ?"
        ).bind(uid).all()
        for r in rows_to_list(direct_res):
            shared_via_map[r["note_id"]] = "指定分享"

        group_res = await self.env.DB.prepare(
            """
            SELECT gs.note_id, g.name, g.member_ids_json
            FROM tech_note_group_shares gs
            INNER JOIN tech_note_share_groups g ON g.id = gs.group_id
            WHERE g.member_ids_json LIKE ?
            """
        ).bind(f"%{uid}%").all()
        for r in rows_to_list(group_res):
            mids = safe_json_loads(r.get("member_ids_json"), [])
            if isinstance(mids, list) and uid in mids:
                nid = r["note_id"]
                gname = r.get("name") or "群組"
                if nid not in shared_via_map:
                    shared_via_map[nid] = f"群組：{gname}"

        # 2. 統計我自己建立的筆記之分享對象數量
        my_share_counts = {}
        my_u_res = await self.env.DB.prepare(
            """
            SELECT s.note_id, COUNT(*) AS cnt
            FROM tech_note_shares s
            INNER JOIN tech_notes n ON n.id = s.note_id
            WHERE n.user_id = ?
            GROUP BY s.note_id
            """
        ).bind(uid).all()
        for r in rows_to_list(my_u_res):
            my_share_counts.setdefault(r["note_id"], {"user_count": 0, "group_count": 0})
            my_share_counts[r["note_id"]]["user_count"] = int(r.get("cnt") or 0)

        my_g_res = await self.env.DB.prepare(
            """
            SELECT gs.note_id, COUNT(*) AS cnt
            FROM tech_note_group_shares gs
            INNER JOIN tech_notes n ON n.id = gs.note_id
            WHERE n.user_id = ?
            GROUP BY gs.note_id
            """
        ).bind(uid).all()
        for r in rows_to_list(my_g_res):
            my_share_counts.setdefault(r["note_id"], {"user_count": 0, "group_count": 0})
            my_share_counts[r["note_id"]]["group_count"] = int(r.get("cnt") or 0)

        # 3. 讀取所有我的筆記 ＋ 公開筆記 ＋ 分享給我的筆記
        shared_ids = list(shared_via_map.keys())
        if shared_ids:
            placeholders = ",".join(["?"] * len(shared_ids))
            res = await self.env.DB.prepare(
                f"""
                SELECT n.id, n.user_id, n.title, n.category, n.tags_json,
                       n.summary, n.content_md, n.visibility,
                       n.created_at, n.updated_at,
                       COALESCE(u.display_name, '未知會員') AS author_name,
                       COALESCE(u.username, '') AS author_username,
                       COALESCE(p.avatar_r2_key, '') AS author_avatar_r2_key
                FROM tech_notes n
                LEFT JOIN users u ON u.id = n.user_id
                LEFT JOIN user_profiles p ON p.user_id = n.user_id
                WHERE n.user_id = ?
                   OR n.visibility = 'public'
                   OR (n.visibility = 'shared' AND n.id IN ({placeholders}))
                ORDER BY n.updated_at DESC, n.created_at DESC
                LIMIT 400
                """
            ).bind(uid, *shared_ids).all()
        else:
            res = await self.env.DB.prepare(
                """
                SELECT n.id, n.user_id, n.title, n.category, n.tags_json,
                       n.summary, n.content_md, n.visibility,
                       n.created_at, n.updated_at,
                       COALESCE(u.display_name, '未知會員') AS author_name,
                       COALESCE(u.username, '') AS author_username,
                       COALESCE(p.avatar_r2_key, '') AS author_avatar_r2_key
                FROM tech_notes n
                LEFT JOIN users u ON u.id = n.user_id
                LEFT JOIN user_profiles p ON p.user_id = n.user_id
                WHERE n.user_id = ? OR n.visibility = 'public'
                ORDER BY n.updated_at DESC, n.created_at DESC
                LIMIT 400
                """
            ).bind(uid).all()

        notes = []
        for r in rows_to_list(res):
            meta = dict(my_share_counts.get(r["id"]) or {})
            if r["user_id"] != uid and r.get("visibility") == "shared":
                meta["shared_via"] = shared_via_map.get(r["id"], "指定分享")
            notes.append(self._serialize_note_summary(r, user, share_meta=meta))

        return json_response({"ok": True, "notes": notes})

    async def handle_notes_get(self, request, note_id: str):
        user, err = await self.require_login(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        row = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT n.id, n.user_id, n.title, n.category, n.tags_json,
                       n.summary, n.content_md, n.image_keys_json, n.visibility,
                       n.created_at, n.updated_at,
                       COALESCE(u.display_name, '未知會員') AS author_name,
                       COALESCE(u.username, '') AS author_username,
                       COALESCE(p.avatar_r2_key, '') AS author_avatar_r2_key
                FROM tech_notes n
                LEFT JOIN users u ON u.id = n.user_id
                LEFT JOIN user_profiles p ON p.user_id = n.user_id
                WHERE n.id = ?
                LIMIT 1
                """
            ).bind(note_id).first()
        )
        if row is None:
            return json_response({"ok": False, "error": "找不到這篇技術筆記"}, 404)

        if not await self._can_user_view_note(user, row):
            return json_response({"ok": False, "error": "無權限檢視這篇筆記"}, 403)

        note_dict = self._serialize_note_summary(row, user)
        note_dict["content_md"] = row.get("content_md") or ""
        if note_dict["is_mine"]:
            share_details = await self._get_note_share_details(note_id)
            note_dict.update(share_details)
            note_dict["shared_user_count"] = len(share_details["shared_user_ids"])
            note_dict["shared_group_count"] = len(share_details["shared_group_ids"])
        return json_response({"ok": True, "note": note_dict})

    async def handle_notes_create(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        category = str(body.get("category", "")).strip() or "未分類"
        summary = str(body.get("summary", "")).strip()[:300]
        content_md = str(body.get("content_md", ""))
        visibility = str(body.get("visibility", "private")).strip().lower()

        if not (1 <= len(title) <= 120):
            return json_response({"ok": False, "error": "筆記標題需為 1～120 字"}, 400)
        if len(category) > 40:
            return json_response({"ok": False, "error": "分類名稱不可超過 40 字"}, 400)
        if len(content_md) > 200_000:
            return json_response({"ok": False, "error": "單篇筆記內容不可超過 200,000 字元"}, 400)
        if visibility not in ALLOWED_NOTE_VISIBILITIES:
            return json_response({"ok": False, "error": "無效的隱私權限設定"}, 400)

        tags = self._clean_note_tags(body.get("tags") or [])
        own_prefix = f"notes/images/{user['id']}/"
        image_keys = self._extract_allowed_note_image_keys(
            content_md, body.get("image_keys"), own_prefix
        )

        shared_user_ids = []
        shared_group_ids = []
        if visibility == "shared":
            shared_user_ids = await self._validate_member_ids(
                body.get("shared_user_ids") or [], user["id"]
            )
            shared_group_ids = await self._validate_owner_group_ids(
                body.get("shared_group_ids") or [], user["id"]
            )

        note_id = secrets.token_hex(16)
        await self.env.DB.prepare(
            """
            INSERT INTO tech_notes (
              id, user_id, title, category, tags_json, summary,
              content_md, image_keys_json, visibility
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            note_id,
            user["id"],
            title,
            category,
            json.dumps(tags, ensure_ascii=False),
            summary,
            content_md,
            json.dumps(image_keys, ensure_ascii=False),
            visibility,
        ).run()

        await self._sync_note_shares(note_id, visibility, shared_user_ids, shared_group_ids)

        saved = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT n.id, n.user_id, n.title, n.category, n.tags_json,
                       n.summary, n.content_md, n.image_keys_json, n.visibility,
                       n.created_at, n.updated_at,
                       COALESCE(u.display_name, '未知會員') AS author_name,
                       COALESCE(u.username, '') AS author_username,
                       COALESCE(p.avatar_r2_key, '') AS author_avatar_r2_key
                FROM tech_notes n
                LEFT JOIN users u ON u.id = n.user_id
                LEFT JOIN user_profiles p ON p.user_id = n.user_id
                WHERE n.id = ?
                LIMIT 1
                """
            ).bind(note_id).first()
        )
        note_dict = self._serialize_note_summary(saved, user)
        note_dict["content_md"] = saved.get("content_md") or ""
        share_details = await self._get_note_share_details(note_id)
        note_dict.update(share_details)
        note_dict["shared_user_count"] = len(share_details["shared_user_ids"])
        note_dict["shared_group_count"] = len(share_details["shared_group_ids"])
        return json_response({"ok": True, "note": note_dict}, status=201)

    async def handle_notes_update(self, request, note_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id, image_keys_json FROM tech_notes WHERE id = ? LIMIT 1"
            ).bind(note_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這篇技術筆記"}, 404)
        if existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有筆記作者可以編輯此筆記"}, 403)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        category = str(body.get("category", "")).strip() or "未分類"
        summary = str(body.get("summary", "")).strip()[:300]
        content_md = str(body.get("content_md", ""))
        visibility = str(body.get("visibility", "private")).strip().lower()

        if not (1 <= len(title) <= 120):
            return json_response({"ok": False, "error": "筆記標題需為 1～120 字"}, 400)
        if len(category) > 40:
            return json_response({"ok": False, "error": "分類名稱不可超過 40 字"}, 400)
        if len(content_md) > 200_000:
            return json_response({"ok": False, "error": "單篇筆記內容不可超過 200,000 字元"}, 400)
        if visibility not in ALLOWED_NOTE_VISIBILITIES:
            return json_response({"ok": False, "error": "無效的隱私權限設定"}, 400)

        tags = self._clean_note_tags(body.get("tags") or [])
        own_prefix = f"notes/images/{user['id']}/"
        prev_keys = safe_json_loads(existing.get("image_keys_json"), [])
        image_keys = self._extract_allowed_note_image_keys(
            content_md, body.get("image_keys"), own_prefix, existing_keys=prev_keys
        )

        shared_user_ids = []
        shared_group_ids = []
        if visibility == "shared":
            shared_user_ids = await self._validate_member_ids(
                body.get("shared_user_ids") or [], user["id"]
            )
            shared_group_ids = await self._validate_owner_group_ids(
                body.get("shared_group_ids") or [], user["id"]
            )

        await self.env.DB.prepare(
            """
            UPDATE tech_notes
            SET title = ?,
                category = ?,
                tags_json = ?,
                summary = ?,
                content_md = ?,
                image_keys_json = ?,
                visibility = ?,
                updated_at = datetime('now', '+8 hours')
            WHERE id = ?
            """
        ).bind(
            title,
            category,
            json.dumps(tags, ensure_ascii=False),
            summary,
            content_md,
            json.dumps(image_keys, ensure_ascii=False),
            visibility,
            note_id,
        ).run()

        await self._sync_note_shares(note_id, visibility, shared_user_ids, shared_group_ids)

        saved = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT n.id, n.user_id, n.title, n.category, n.tags_json,
                       n.summary, n.content_md, n.image_keys_json, n.visibility,
                       n.created_at, n.updated_at,
                       COALESCE(u.display_name, '未知會員') AS author_name,
                       COALESCE(u.username, '') AS author_username,
                       COALESCE(p.avatar_r2_key, '') AS author_avatar_r2_key
                FROM tech_notes n
                LEFT JOIN users u ON u.id = n.user_id
                LEFT JOIN user_profiles p ON p.user_id = n.user_id
                WHERE n.id = ?
                LIMIT 1
                """
            ).bind(note_id).first()
        )
        note_dict = self._serialize_note_summary(saved, user)
        note_dict["content_md"] = saved.get("content_md") or ""
        share_details = await self._get_note_share_details(note_id)
        note_dict.update(share_details)
        note_dict["shared_user_count"] = len(share_details["shared_user_ids"])
        note_dict["shared_group_count"] = len(share_details["shared_group_ids"])
        return json_response({"ok": True, "note": note_dict})

    async def handle_notes_delete(self, request, note_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_tech_notes_tables()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, user_id, image_keys_json FROM tech_notes WHERE id = ? LIMIT 1"
            ).bind(note_id).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這篇技術筆記"}, 404)
        if existing["user_id"] != user["id"]:
            return json_response({"ok": False, "error": "只有筆記作者可以刪除此筆記"}, 403)

        image_keys = safe_json_loads(existing.get("image_keys_json"), [])
        bucket = self.get_media_bucket()
        if bucket is not None and isinstance(image_keys, list):
            for key in image_keys:
                if isinstance(key, str) and key.startswith("notes/images/") and ".." not in key:
                    try:
                        await bucket.delete(key)
                    except Exception:
                        pass

        await self.env.DB.prepare(
            "DELETE FROM tech_note_shares WHERE note_id = ?"
        ).bind(note_id).run()
        await self.env.DB.prepare(
            "DELETE FROM tech_note_group_shares WHERE note_id = ?"
        ).bind(note_id).run()
        await self.env.DB.prepare(
            "DELETE FROM tech_notes WHERE id = ?"
        ).bind(note_id).run()
        return json_response({"ok": True, "message": "已永久刪除此篇技術筆記"})

    # ===== 個人天氣快照與事後復盤 API（僅限本人存取） =====
    async def _ensure_weather_snapshots_table(self):
        if getattr(self, "_weather_snapshots_ready", False):
            return
        await self.env.DB.prepare(
            """
            CREATE TABLE IF NOT EXISTS weather_snapshots (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL,
              title TEXT NOT NULL,
              stage_tag TEXT NOT NULL DEFAULT '',
              location_label TEXT NOT NULL DEFAULT '',
              lat REAL,
              lon REAL,
              elevation_m REAL,
              note TEXT NOT NULL DEFAULT '',
              point_data_json TEXT NOT NULL DEFAULT '{}',
              catchment_json TEXT NOT NULL DEFAULT '{}',
              models_data_json TEXT NOT NULL DEFAULT '{}',
              chart_items_json TEXT NOT NULL DEFAULT '[]',
              image_keys_json TEXT NOT NULL DEFAULT '[]',
              chart_count INTEGER NOT NULL DEFAULT 0,
              captured_at TEXT DEFAULT (datetime('now', '+8 hours')),
              updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
              FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        ).run()
        await self.env.DB.prepare(
            "CREATE INDEX IF NOT EXISTS idx_weather_snapshots_user_time ON weather_snapshots(user_id, captured_at DESC)"
        ).run()
        self._weather_snapshots_ready = True

    def _serialize_weather_snapshot_summary(self, row: dict) -> dict:
        charts = safe_json_loads(row.get("chart_items_json"), [])
        if not isinstance(charts, list):
            charts = []
        return {
            "id": row["id"],
            "title": row.get("title") or "未命名天氣快照",
            "stage_tag": row.get("stage_tag") or "",
            "location_label": row.get("location_label") or "",
            "lat": row.get("lat"),
            "lon": row.get("lon"),
            "elevation_m": row.get("elevation_m"),
            "note": row.get("note") or "",
            "chart_count": int(row.get("chart_count") or len(charts)),
            "chart_titles": [
                str(c.get("title") or "")
                for c in charts[:8]
                if isinstance(c, dict) and c.get("title")
            ],
            "captured_at": row.get("captured_at") or "",
            "updated_at": row.get("updated_at") or "",
        }

    async def handle_weather_proxy_image(self, request):
        """僅限白名單中央氣象署網域的同源取圖代理，讓前端 Canvas 壓縮成輕量 WebP 後存入 R2。"""
        user, err = await self.require_member(request)
        if err:
            return err

        ip = get_client_ip(request) or "unknown"
        allowed, retry_sec = await self._consume_rate_limit(
            f"weather_proxy_img:{ip}", 150, 60
        )
        if not allowed:
            return json_response(
                {"ok": False, "error": f"取圖過於頻繁，請於 {retry_sec} 秒後再試"},
                429,
                extra_headers={"Retry-After": str(retry_sec)},
            )

        qs = parse_qs(urlparse(request.url).query)
        target_url = (qs.get("url") or [""])[0].strip()
        if not target_url or len(target_url) > 1000:
            return json_response({"ok": False, "error": "缺少有效的圖片網址"}, 400)

        try:
            u = urlparse(target_url)
        except Exception:
            return json_response({"ok": False, "error": "圖片網址格式錯誤"}, 400)

        host = (u.hostname or "").lower()
        if (
            u.scheme != "https"
            or host not in ALLOWED_CWA_IMAGE_HOSTS
            or u.username
            or u.password
            or (u.port not in (None, 443))
        ):
            return json_response({"ok": False, "error": "僅允許讀取中央氣象署官方圖資"}, 403)

        try:
            resp = await js_fetch(
                target_url,
                to_js_obj(
                    {
                        "method": "GET",
                        "headers": {"User-Agent": "CanyonCrest/1.0"},
                    }
                ),
            )
        except Exception:
            return json_response({"ok": False, "error": "無法連線至中央氣象署圖片伺服器"}, 502)

        if not getattr(resp, "ok", False):
            return json_response(
                {"ok": False, "error": f"氣象署圖片暫時無法讀取（HTTP {getattr(resp, 'status', 502)}）"},
                502,
            )

        try:
            buf = await resp.arrayBuffer()
        except Exception:
            return json_response({"ok": False, "error": "讀取氣象署圖片內容失敗"}, 502)

        byte_len = int(getattr(buf, "byteLength", 0) or 0)
        if byte_len <= 0 or byte_len > 12 * 1024 * 1024:
            return json_response({"ok": False, "error": "遠端圖片大小異常"}, 502)

        header_slice = buf.slice(0, min(16, byte_len))
        header_bytes = bytes(Uint8Array.new(header_slice).to_py())
        detected_ct = detect_image_magic_type(header_bytes)
        if not detected_ct and header_bytes.startswith((b"GIF87a", b"GIF89a")):
            detected_ct = "image/gif"
        if not detected_ct:
            return json_response({"ok": False, "error": "遠端回傳非有效圖片檔案"}, 502)

        return JsResponse.new(
            buf,
            to_js_obj(
                {
                    "status": 200,
                    "headers": {
                        "Content-Type": detected_ct,
                        "Cache-Control": "private, max-age=300",
                        "X-Content-Type-Options": "nosniff",
                    },
                }
            ),
        )

    async def handle_weather_snapshot_upload_image(self, request):
        user, err = await self.require_member(request)
        if err:
            return err

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response(
                {"ok": False, "error": "尚未在 wrangler.jsonc 設定 MEDIA (R2) 儲存空間"}, 500
            )

        buf, content_type, ext, img_err = await self._read_and_validate_image_upload(
            request,
            2 * 1024 * 1024,
            "單張壓縮氣象圖不可為空且須小於 2 MB",
        )
        if img_err:
            return img_err

        key = f"weather/snapshots/{user['id']}/{secrets.token_hex(16)}.{ext}"
        await bucket.put(
            key,
            buf,
            to_js_obj({"httpMetadata": {"contentType": content_type}}),
        )
        return json_response(
            {"ok": True, "key": key, "url": f"/api/weather/snapshots/media/{key}"},
            status=201,
        )

    async def handle_weather_snapshot_get_media(self, request, media_key: str):
        user, err = await self.require_member(request)
        if err:
            return err

        own_prefix = f"weather/snapshots/{user['id']}/"
        if not media_key.startswith(own_prefix) or ".." in media_key:
            return json_response({"ok": False, "error": "無權限檢視此氣象快照圖片"}, 403)

        bucket = self.get_media_bucket()
        if bucket is None:
            return json_response({"ok": False, "error": "未設定 R2 儲存空間"}, 500)

        obj = await bucket.get(media_key)
        if is_nullish(obj):
            return json_response({"ok": False, "error": "找不到快照圖片"}, 404)

        content_type = "image/webp"
        http_meta = getattr(obj, "httpMetadata", None)
        if not is_nullish(http_meta):
            meta_ct = getattr(http_meta, "contentType", None)
            if not is_nullish(meta_ct) and str(meta_ct):
                content_type = str(meta_ct)

        return JsResponse.new(
            obj.body,
            to_js_obj(
                {
                    "status": 200,
                    "headers": {
                        "Content-Type": content_type,
                        "Cache-Control": "private, max-age=31536000, immutable",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                    },
                }
            ),
        )

    async def handle_weather_snapshots_list(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_weather_snapshots_table()

        res = await self.env.DB.prepare(
            """
            SELECT id, title, stage_tag, location_label, lat, lon, elevation_m,
                   note, chart_items_json, chart_count, captured_at, updated_at
            FROM weather_snapshots
            WHERE user_id = ?
            ORDER BY captured_at DESC, updated_at DESC
            LIMIT 200
            """
        ).bind(user["id"]).all()
        rows = rows_to_list(res)
        snapshots = [self._serialize_weather_snapshot_summary(r) for r in rows]
        limit = None if user.get("role") == "admin" else MEMBER_WEATHER_SNAPSHOT_LIMIT
        return json_response(
            {
                "ok": True,
                "snapshots": snapshots,
                "quota": {"used": len(snapshots), "limit": limit},
            }
        )

    async def handle_weather_snapshot_get(self, request, snap_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_weather_snapshots_table()

        row = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT id, user_id, title, stage_tag, location_label, lat, lon, elevation_m,
                       note, point_data_json, catchment_json, models_data_json,
                       chart_items_json, chart_count, captured_at, updated_at
                FROM weather_snapshots
                WHERE id = ? AND user_id = ?
                LIMIT 1
                """
            ).bind(snap_id, user["id"]).first()
        )
        if row is None:
            return json_response({"ok": False, "error": "找不到這筆天氣快照"}, 404)

        item = self._serialize_weather_snapshot_summary(row)
        item["point_data"] = safe_json_loads(row.get("point_data_json"), None)
        item["catchment_data"] = safe_json_loads(row.get("catchment_json"), None)
        item["models_data"] = safe_json_loads(row.get("models_data_json"), None)
        item["charts"] = safe_json_loads(row.get("chart_items_json"), [])
        return json_response({"ok": True, "snapshot": item})

    async def handle_weather_snapshot_create(self, request):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_weather_snapshots_table()

        # 一般會員最多 10 筆，管理員無上限
        if user.get("role") != "admin":
            cnt_row = row_to_dict(
                await self.env.DB.prepare(
                    "SELECT COUNT(*) AS cnt FROM weather_snapshots WHERE user_id = ?"
                ).bind(user["id"]).first()
            )
            used = int((cnt_row or {}).get("cnt") or 0)
            if used >= MEMBER_WEATHER_SNAPSHOT_LIMIT:
                return json_response(
                    {
                        "ok": False,
                        "error": f"一般會員最多可保存 {MEMBER_WEATHER_SNAPSHOT_LIMIT} 筆天氣快照，請先刪除舊快照後再儲存。",
                    },
                    400,
                )

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", "")).strip()
        stage_tag = str(body.get("stage_tag", "")).strip()[:30]
        location_label = str(body.get("location_label", "")).strip()[:100]
        note = str(body.get("note", "")).strip()[:2000]
        lat = parse_finite_float(body.get("lat"))
        lon = parse_finite_float(body.get("lon"))
        elevation_m = parse_finite_float(body.get("elevation_m"))

        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "快照名稱需為 1～100 字"}, 400)

        point_data = body.get("point_data")
        catchment_data = body.get("catchment_data")
        models_data = body.get("models_data")
        raw_charts = body.get("charts") or []
        if not isinstance(raw_charts, list):
            return json_response({"ok": False, "error": "氣象圖清單格式錯誤"}, 400)
        if len(raw_charts) > MAX_WEATHER_SNAPSHOT_CHARTS:
            return json_response(
                {"ok": False, "error": f"單筆快照最多可附帶 {MAX_WEATHER_SNAPSHOT_CHARTS} 張氣象圖"},
                400,
            )

        own_prefix = f"weather/snapshots/{user['id']}/"
        cleaned_charts = []
        image_keys = []
        for ch in raw_charts:
            if not isinstance(ch, dict):
                continue
            r2_key = str(ch.get("r2_key") or "").strip()
            if not r2_key.startswith(own_prefix) or ".." in r2_key:
                return json_response({"ok": False, "error": "包含無效的快照圖片路徑"}, 400)
            if r2_key not in image_keys:
                image_keys.append(r2_key)
            cleaned_charts.append(
                {
                    "key": str(ch.get("key") or "")[:40],
                    "title": str(ch.get("title") or "氣象圖")[:80],
                    "category": str(ch.get("category") or "")[:40],
                    "issued_at": str(ch.get("issued_at") or "")[:40],
                    "r2_key": r2_key,
                    "url": f"/api/weather/snapshots/media/{r2_key}",
                }
            )

        point_json = json.dumps(point_data if isinstance(point_data, dict) else {}, ensure_ascii=False)
        catchment_json = json.dumps(catchment_data if isinstance(catchment_data, dict) else {}, ensure_ascii=False)
        models_json = json.dumps(models_data if isinstance(models_data, dict) else {}, ensure_ascii=False)
        charts_json = json.dumps(cleaned_charts, ensure_ascii=False)
        keys_json = json.dumps(image_keys, ensure_ascii=False)

        total_bytes = len(point_json.encode("utf-8")) + len(catchment_json.encode("utf-8")) + len(models_json.encode("utf-8"))
        if total_bytes > MAX_WEATHER_SNAPSHOT_JSON_BYTES:
            return json_response({"ok": False, "error": "快照資料量超過上限（2 MB）"}, 400)

        snap_id = secrets.token_hex(16)
        await self.env.DB.prepare(
            """
            INSERT INTO weather_snapshots (
              id, user_id, title, stage_tag, location_label, lat, lon, elevation_m,
              note, point_data_json, catchment_json, models_data_json,
              chart_items_json, image_keys_json, chart_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            snap_id,
            user["id"],
            title,
            stage_tag,
            location_label,
            lat,
            lon,
            elevation_m,
            note,
            point_json,
            catchment_json,
            models_json,
            charts_json,
            keys_json,
            len(cleaned_charts),
        ).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT id, title, stage_tag, location_label, lat, lon, elevation_m,
                       note, chart_items_json, chart_count, captured_at, updated_at
                FROM weather_snapshots
                WHERE id = ?
                LIMIT 1
                """
            ).bind(snap_id).first()
        )
        return json_response(
            {"ok": True, "snapshot": self._serialize_weather_snapshot_summary(saved)},
            status=201,
        )

    async def handle_weather_snapshot_update(self, request, snap_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_weather_snapshots_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, title, stage_tag, note FROM weather_snapshots WHERE id = ? AND user_id = ? LIMIT 1"
            ).bind(snap_id, user["id"]).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆天氣快照"}, 404)

        body = await read_json_body(request)
        if body is None:
            return json_response({"ok": False, "error": "請求格式錯誤"}, 400)

        title = str(body.get("title", existing.get("title") or "")).strip()
        stage_tag = str(body.get("stage_tag", existing.get("stage_tag") or "")).strip()[:30]
        note = str(body.get("note", existing.get("note") or "")).strip()[:2000]
        if not (1 <= len(title) <= 100):
            return json_response({"ok": False, "error": "快照名稱需為 1～100 字"}, 400)

        await self.env.DB.prepare(
            """
            UPDATE weather_snapshots
            SET title = ?, stage_tag = ?, note = ?, updated_at = datetime('now', '+8 hours')
            WHERE id = ? AND user_id = ?
            """
        ).bind(title, stage_tag, note, snap_id, user["id"]).run()

        saved = row_to_dict(
            await self.env.DB.prepare(
                """
                SELECT id, title, stage_tag, location_label, lat, lon, elevation_m,
                       note, chart_items_json, chart_count, captured_at, updated_at
                FROM weather_snapshots
                WHERE id = ?
                LIMIT 1
                """
            ).bind(snap_id).first()
        )
        return json_response(
            {"ok": True, "snapshot": self._serialize_weather_snapshot_summary(saved)}
        )

    async def handle_weather_snapshot_delete(self, request, snap_id: str):
        user, err = await self.require_member(request)
        if err:
            return err
        await self._ensure_weather_snapshots_table()

        existing = row_to_dict(
            await self.env.DB.prepare(
                "SELECT id, image_keys_json FROM weather_snapshots WHERE id = ? AND user_id = ? LIMIT 1"
            ).bind(snap_id, user["id"]).first()
        )
        if existing is None:
            return json_response({"ok": False, "error": "找不到這筆天氣快照"}, 404)

        image_keys = safe_json_loads(existing.get("image_keys_json"), [])
        bucket = self.get_media_bucket()
        own_prefix = f"weather/snapshots/{user['id']}/"
        if bucket is not None and isinstance(image_keys, list):
            for key in image_keys:
                if isinstance(key, str) and key.startswith(own_prefix) and ".." not in key:
                    try:
                        await bucket.delete(key)
                    except Exception:
                        pass

        await self.env.DB.prepare(
            "DELETE FROM weather_snapshots WHERE id = ? AND user_id = ?"
        ).bind(snap_id, user["id"]).run()
        return json_response({"ok": True, "message": "已永久刪除此筆天氣快照"})

    async def fetch(self, request):
        parsed = urlparse(request.url)
        path = parsed.path
        method = request.method.upper()
        is_https = parsed.scheme == "https"

        # 寫入型 API 同源檢查（CSRF 第二道防線）
        if path.startswith("/api/") and method in ("POST", "PUT", "PATCH", "DELETE"):
            if not verify_same_origin(request, parsed):
                return json_response({"ok": False, "error": "跨站請求遭拒（來源網域不符）"}, 403)

        # 會員認證
        if path == "/api/auth/register" and method == "POST":
            return await self.handle_register(request)
        if path == "/api/auth/login" and method == "POST":
            return await self.handle_login(request, is_https)
        if path == "/api/auth/guest" and method == "POST":
            return await self.handle_guest_login(request, is_https)
        if path == "/api/auth/logout" and method == "POST":
            return await self.handle_logout(request, is_https)
        if path == "/api/auth/me" and method == "GET":
            return await self.handle_me(request, is_https)

        # 版面功能顯示控制
        if path == "/api/layout/visibility" and method == "GET":
            return await self.handle_layout_get_visibility(request)
        if path == "/api/admin/layout/visibility" and method == "PUT":
            return await self.handle_admin_update_layout_visibility(request)

        # 氣象與水文整合查詢
        if path == "/api/weather/overview" and method == "GET":
            return await self.handle_weather_overview(request)
        if path == "/api/weather/category" and method == "GET":
            return await self.handle_weather_category(request)
        if path == "/api/weather/point" and method == "GET":
            return await self.handle_weather_point(request)
        if path == "/api/weather/models" and method == "GET":
            return await self.handle_weather_models(request)
        if path == "/api/weather/snowline" and method == "GET":
            return await self.handle_weather_snowline(request)
        if path == "/api/weather/search" and method == "GET":
            return await self.handle_weather_search_places(request)
        if path == "/api/weather/history" and method == "GET":
            return await self.handle_weather_history_list(request)
        if path == "/api/weather/history" and method == "POST":
            return await self.handle_weather_history_save(request)
        if path.startswith("/api/weather/history/"):
            hist_id = path[len("/api/weather/history/"):].strip("/")
            if hist_id and "/" not in hist_id and method == "DELETE":
                return await self.handle_weather_history_delete(request, hist_id)
        if path == "/api/weather/proxy-image" and method == "GET":
            return await self.handle_weather_proxy_image(request)
        if path == "/api/weather/snapshots/upload-image" and method == "POST":
            return await self.handle_weather_snapshot_upload_image(request)
        if path.startswith("/api/weather/snapshots/media/") and method == "GET":
            return await self.handle_weather_snapshot_get_media(
                request, path[len("/api/weather/snapshots/media/"):]
            )
        if path == "/api/weather/snapshots" and method == "GET":
            return await self.handle_weather_snapshots_list(request)
        if path == "/api/weather/snapshots" and method == "POST":
            return await self.handle_weather_snapshot_create(request)
        if path.startswith("/api/weather/snapshots/"):
            snap_id = path[len("/api/weather/snapshots/"):].strip("/")
            if snap_id and "/" not in snap_id:
                if method == "GET":
                    return await self.handle_weather_snapshot_get(request, snap_id)
                if method == "PUT":
                    return await self.handle_weather_snapshot_update(request, snap_id)
                if method == "DELETE":
                    return await self.handle_weather_snapshot_delete(request, snap_id)

        # 個人資訊與大頭照
        if path == "/api/profile" and method == "GET":
            return await self.handle_profile_get(request)
        if path == "/api/profile" and method == "PUT":
            return await self.handle_profile_update(request)
        if path == "/api/profile/avatar" and method == "POST":
            return await self.handle_profile_upload_avatar(request)
        if path == "/api/profile/avatar" and method == "DELETE":
            return await self.handle_profile_delete_avatar(request)
        if path.startswith("/api/profile/avatar/") and method == "GET":
            return await self.handle_profile_get_avatar(
                request, path[len("/api/profile/avatar/"):]
            )

        # 管理者後台
        if path == "/api/admin/users" and method == "GET":
            return await self.handle_admin_list_users(request)
        if path == "/api/admin/users/status" and method == "POST":
            return await self.handle_admin_update_status(request)
        if path == "/api/admin/users/permission" and method == "POST":
            return await self.handle_admin_update_permission(request)
        if path == "/api/admin/users/reset-password" and method == "POST":
            return await self.handle_admin_reset_password(request)
        if path == "/api/admin/profile-logs" and method == "GET":
            return await self.handle_admin_profile_logs(request)
        if path == "/api/admin/profile-logs/mark-read" and method == "POST":
            return await self.handle_admin_profile_logs_mark_read(request)
        if path == "/api/admin/feedback" and method == "GET":
            return await self.handle_admin_list_feedback(request)
        if path.startswith("/api/admin/feedback/"):
            report_id = path[len("/api/admin/feedback/"):].strip("/")
            if report_id and "/" not in report_id:
                if method == "PUT":
                    return await self.handle_admin_update_feedback(request, report_id)
                if method == "DELETE":
                    return await self.handle_admin_delete_feedback(request, report_id)

        # 意見回報
        if path == "/api/feedback/upload-image" and method == "POST":
            return await self.handle_feedback_upload_image(request)
        if path.startswith("/api/feedback/media/") and method == "GET":
            return await self.handle_feedback_get_media(
                request, path[len("/api/feedback/media/"):]
            )
        if path == "/api/feedback/mine" and method == "GET":
            return await self.handle_feedback_list_mine(request)
        if path == "/api/feedback" and method == "POST":
            return await self.handle_feedback_create(request)
        if path.startswith("/api/feedback/") and method == "POST":
            sub = path[len("/api/feedback/"):].strip("/")
            if sub.endswith("/reply"):
                report_id = sub[:-len("/reply")].strip("/")
                if report_id and "/" not in report_id:
                    return await self.handle_feedback_user_reply(request, report_id)
            elif sub.endswith("/resolve"):
                report_id = sub[:-len("/resolve")].strip("/")
                if report_id and "/" not in report_id:
                    return await self.handle_feedback_user_confirm_resolved(request, report_id)

        # 個人技術筆記與分享群組
        if path == "/api/notes/upload-image" and method == "POST":
            return await self.handle_notes_upload_image(request)
        if path.startswith("/api/notes/media/") and method == "GET":
            return await self.handle_notes_get_media(
                request, path[len("/api/notes/media/"):]
            )
        if path == "/api/notes/members" and method == "GET":
            return await self.handle_notes_list_members(request)
        if path == "/api/notes/groups" and method == "GET":
            return await self.handle_notes_list_groups(request)
        if path == "/api/notes/groups" and method == "POST":
            return await self.handle_notes_create_group(request)
        if path.startswith("/api/notes/groups/"):
            group_id = path[len("/api/notes/groups/"):].strip("/")
            if group_id and "/" not in group_id:
                if method == "PUT":
                    return await self.handle_notes_update_group(request, group_id)
                if method == "DELETE":
                    return await self.handle_notes_delete_group(request, group_id)
        if path == "/api/notes" and method == "GET":
            return await self.handle_notes_list(request)
        if path == "/api/notes" and method == "POST":
            return await self.handle_notes_create(request)
        if path.startswith("/api/notes/"):
            note_id = path[len("/api/notes/"):].strip("/")
            if note_id and "/" not in note_id:
                if method == "GET":
                    return await self.handle_notes_get(request, note_id)
                if method == "PUT":
                    return await self.handle_notes_update(request, note_id)
                if method == "DELETE":
                    return await self.handle_notes_delete(request, note_id)

        # GPX 共享紀錄庫
        if path == "/api/gpx/upload-image" and method == "POST":
            return await self.handle_gpx_upload_image(request)
        if path.startswith("/api/gpx/media/") and method == "GET":
            return await self.handle_gpx_get_media(request, path[len("/api/gpx/media/"):])
        if path == "/api/gpx/records" and method == "GET":
            return await self.handle_gpx_list_records(request)
        if path == "/api/gpx/records" and method == "POST":
            return await self.handle_gpx_create_record(request)
        if path.startswith("/api/gpx/records/"):
            record_id = path[len("/api/gpx/records/"):].strip("/")
            if record_id and "/" not in record_id:
                if method == "GET":
                    return await self.handle_gpx_get_record(request, record_id)
                if method == "PUT":
                    return await self.handle_gpx_update_record(request, record_id)
                if method == "PATCH":
                    return await self.handle_gpx_patch_record(request, record_id)
                if method == "DELETE":
                    return await self.handle_gpx_delete_record(request, record_id)
        # TOPO 剖面圖共享紀錄庫
        if path == "/api/topo/records" and method == "GET":
            return await self.handle_topo_list_records(request)
        if path == "/api/topo/records" and method == "POST":
            return await self.handle_topo_create_record(request)
        if path.startswith("/api/topo/records/"):
            record_id = path[len("/api/topo/records/"):].strip("/")
            if record_id and "/" not in record_id:
                if method == "GET":
                    return await self.handle_topo_get_record(request, record_id)
                if method == "PUT":
                    return await self.handle_topo_update_record(request, record_id)
                if method == "DELETE":
                    return await self.handle_topo_delete_record(request, record_id)

        # 百岳上河行程共享紀錄庫
        if path == "/api/sunriver/records" and method == "GET":
            return await self.handle_sunriver_list_records(request)
        if path == "/api/sunriver/records" and method == "POST":
            return await self.handle_sunriver_create_record(request)
        if path.startswith("/api/sunriver/records/"):
            record_id = path[len("/api/sunriver/records/"):].strip("/")
            if record_id and "/" not in record_id:
                if method == "GET":
                    return await self.handle_sunriver_get_record(request, record_id)
                if method == "PUT":
                    return await self.handle_sunriver_update_record(request, record_id)
                if method == "DELETE":
                    return await self.handle_sunriver_delete_record(request, record_id)

        # 路段實測資料庫（地標 & 眾包樣本統計）
        if path == "/api/segments/landmarks" and method == "GET":
            return await self.handle_segments_list_landmarks(request)
        if path == "/api/segments/landmarks" and method == "POST":
            return await self.handle_segments_create_landmark(request)
        if path == "/api/segments/landmarks/batch" and method == "POST":
            return await self.handle_segments_batch_create_landmarks(request)
        if path.startswith("/api/segments/landmarks/"):
            landmark_id = path[len("/api/segments/landmarks/"):].strip("/")
            if landmark_id and "/" not in landmark_id:
                if method == "PUT":
                    return await self.handle_segments_update_landmark(request, landmark_id)
                if method == "DELETE":
                    return await self.handle_segments_delete_landmark(request, landmark_id)
        if path == "/api/segments/stats" and method == "GET":
            return await self.handle_segments_stats(request)
        if path == "/api/segments/samples" and method == "GET":
            return await self.handle_segments_list_samples(request)
        if path == "/api/segments/samples/batch" and method == "POST":
            return await self.handle_segments_batch_create_samples(request)
        if path.startswith("/api/segments/samples/"):
            sample_id = path[len("/api/segments/samples/"):].strip("/")
            if sample_id and "/" not in sample_id and method == "DELETE":
                return await self.handle_segments_delete_sample(request, sample_id)

        # 路段實測軌跡池（免標點任意兩點即時查詢）
        if path == "/api/segments/tracks" and method == "GET":
            return await self.handle_segments_list_tracks(request)
        if path == "/api/segments/tracks" and method == "POST":
            return await self.handle_segments_create_track(request)
        if path.startswith("/api/segments/tracks/"):
            sub_path = path[len("/api/segments/tracks/"):].strip("/")
            if sub_path.endswith("/download") and method == "GET":
                track_id = sub_path[:-len("/download")].strip("/")
                if track_id and "/" not in track_id:
                    return await self.handle_segments_download_track(request, track_id)
            elif sub_path and "/" not in sub_path:
                if method == "PUT":
                    return await self.handle_segments_update_track(request, sub_path)
                if method == "DELETE":
                    return await self.handle_segments_delete_track(request, sub_path)
        if path == "/api/segments/query" and method == "POST":
            return await self.handle_segments_query_points(request)

        # 路段實測行程規劃雲端紀錄庫
        if path == "/api/segments/plans" and method == "GET":
            return await self.handle_segments_list_plans(request)
        if path == "/api/segments/plans" and method == "POST":
            return await self.handle_segments_create_plan(request)
        if path.startswith("/api/segments/plans/"):
            record_id = path[len("/api/segments/plans/"):].strip("/")
            if record_id and "/" not in record_id:
                if method == "GET":
                    return await self.handle_segments_get_plan(request, record_id)
                if method == "PUT":
                    return await self.handle_segments_update_plan(request, record_id)
                if method == "DELETE":
                    return await self.handle_segments_delete_plan(request, record_id)

        if path.startswith("/api/"):
            return json_response({"ok": False, "error": "API 路徑不存在"}, 404)

        return await self.env.ASSETS.fetch(request)