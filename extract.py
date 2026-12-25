# -*- coding: utf-8 -*-
"""
Turns Persian news posts into closure EVENTS, and merges events into one status per province.

  analyze_post(text, posted, post_id, url)  ->  [Event, ...]
  build_day(events, date)                   ->  {province_id: status dict}

An Event says: "province P: schools closed/open, for these dates, at this level, in the whole
province or only some cities, according to this post".

Rules are plain Python on purpose, so every decision can be read and fixed.
Statuses:  open | partial | closed_today | closed_week
  partial      = only some cities, or only some grade levels (e.g. primary schools only)
  closed_week  = all schools closed for 3 or more days; closed_today = shorter closure.
"""
import collections
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from provinces import BY_ID, PROVINCES

LET = "ء-غف-يپچژکگی"
_DIGITS = {ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")})

FOOTER = re.compile(r"اولین چنلی که خبر تعطیلی رو می[ذز]اره.*", re.S)


# ----------------------------------------------------------------------------- text normalization
def norm(t: str) -> str:
    t = FOOTER.sub(" ", t)
    t = t.replace("‌", " ").replace("‏", " ").replace("‎", " ")
    t = t.replace("ي", "ی").replace("ك", "ک").translate(_DIGITS)
    t = re.sub(r"غیر\s*حضوری", "غیرحضوری", t)
    t = re.sub(r"(سه|چهار|پنج|دو|یک)[\s_]+شنبه", r"\1شنبه", t)
    t = re.sub(r"پس\s*فردا", "پسفردا", t)
    t = re.sub(rf"(?<![{LET}])اذر(?=ماه|[^{LET}]|$)", "آذر", t)      # "اذر" without the madda is common in channel posts
    t = re.sub(rf"(?<![{LET}])ابان(?![{LET}])", "آبان", t)
    t = t.replace("فضای مجازی", " ")
    t = re.sub(rf"(?<![{LET}])اول\s+(?=(?:{_MON})(?![{LET}]))", "1 ", t)      # "اول دی ماه" = 1 Dey
    return " ".join(t.split())


# ----------------------------------------------------------------------------- Jalali calendar
def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g_d_m[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def to_jalali(d: date):
    return gregorian_to_jalali(d.year, d.month, d.day)


def persian_weekday(d: date) -> int:
    """Saturday=0 ... Thursday=5, Friday=6"""
    return (d.weekday() + 2) % 7


MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
MONTHS_EN = ["Farvardin", "Ordibehesht", "Khordad", "Tir", "Mordad", "Shahrivar", "Mehr", "Aban", "Azar", "Dey",
             "Bahman", "Esfand"]
WEEKDAYS_FA = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه"]
WEEKDAYS_EN = ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"]
WD_MAP = {"شنبه": 0, "یکشنبه": 1, "دوشنبه": 2, "سهشنبه": 3, "چهارشنبه": 4, "پنجشنبه": 5, "جمعه": 6}
MON_MAP = {m: i + 1 for i, m in enumerate(MONTHS)}

_MON = "|".join(MONTHS)
_MON_RE = rf"({_MON})(?:\s*ماه)?(?![{LET}])"
_WD = r"(?<![%s])(?:چهارشنبه|پنجشنبه|سهشنبه|دوشنبه|یکشنبه|شنبه|جمعه)(?![%s])" % (LET, LET)


def jalali_to_date(jm, jd, near: date):
    """Gregorian date of Jalali month/day, in the year closest to `near`."""
    best = None
    for off in range(-200, 366):
        d = near + timedelta(days=off)
        _, m, dd = to_jalali(d)
        if m == jm and dd == jd:
            if best is None or abs(off) < abs((best - near).days):
                best = d
    return best


# ----------------------------------------------------------------------------- dates
def _next_weekday(ref: date, wd: int) -> date:
    return ref + timedelta(days=(wd - persian_weekday(ref)) % 7)


def extract_dates(seg: str, posted: datetime):
    """Returns a set of dates the segment talks about, or None if it names none."""
    ref = posted.date()
    default_start = ref if posted.hour < 12 else ref + timedelta(days=1)
    s = seg
    found = set()

    def take(span):  # blank out matched text so later patterns don't see it twice
        nonlocal s
        s = s[:span[0]] + " " * (span[1] - span[0]) + s[span[1]:]

    # 1405/09/16
    for m in re.finditer(r"\b(14\d\d)/(\d{1,2})/(\d{1,2})\b", s):
        d = jalali_to_date(int(m.group(2)), int(m.group(3)), ref)
        if d:
            found.add(d)
        take(m.span())
    # "16 تا 19 آذر" (optionally with weekday names in between)
    for m in re.finditer(rf"(\d{{1,2}})\s*(?:{_MON}(?:\s*ماه)?)?\s*(?:تا|لغایت|الی)\s*(?:{_WD}\s*)?(\d{{1,2}})\s*{_MON_RE}", s):
        a, b, mon = int(m.group(1)), int(m.group(2)), MON_MAP[m.group(3)]
        da, db = jalali_to_date(mon, a, ref), jalali_to_date(mon, b, ref)
        if da and db and 0 <= (db - da).days <= 20:
            found.update(da + timedelta(days=i) for i in range((db - da).days + 1))
        take(m.span())
    # "14 و 15 آذر" / "14، 15 و 16 آذر"
    for m in re.finditer(rf"((?:\d{{1,2}}\s*(?:و|،|,)\s*)+\d{{1,2}})\s*{_MON_RE}", s):
        mon = MON_MAP[m.group(2)]
        nums = re.findall(r"\d{1,2}", m.group(1))
        ds = [jalali_to_date(mon, int(n), ref) for n in nums]
        ds = [d for d in ds if d]
        # "سه‌شنبه و چهارشنبه 16 و 18 آذر": a typo in the numbers; trust the weekday names
        wds = re.findall(_WD, s[max(0, m.start() - 45):m.start()])
        if wds and len(wds) == len(ds) and {persian_weekday(d) for d in ds} != {WD_MAP[w.strip()] for w in wds}:
            ds = [_next_weekday(ref, WD_MAP[w.strip()]) for w in wds]
        found.update(ds)
        take(m.span())
    # "16 آذر"
    for m in re.finditer(rf"(?<!\d)(\d{{1,2}})\s*{_MON_RE}", s):
        d = jalali_to_date(MON_MAP[m.group(2)], int(m.group(1)), ref)
        if d:
            found.add(d)
        take(m.span())

    if not found:
        # weekday ranges "شنبه تا چهارشنبه"
        for m in re.finditer(rf"({_WD})\s*(?:تا|لغایت|الی)\s*({_WD})", s):
            a, b = WD_MAP[m.group(1).strip()], WD_MAP[m.group(2).strip()]
            d0 = _next_weekday(ref, a)
            span = (b - a) % 7
            found.update(d0 + timedelta(days=i) for i in range(span + 1))
            take(m.span())
        for m in re.finditer(_WD, s):
            found.add(_next_weekday(ref, WD_MAP[m.group(0).strip()]))
        if re.search(rf"(?<![{LET}])پسفردا", s):
            found.add(ref + timedelta(days=2))
        if re.search(rf"(?<![{LET}])فردا", s):
            found.add(ref + timedelta(days=1))
        if re.search(rf"(?<![{LET}])امروز", s):
            found.add(ref)

    # "until Thursday 19 Azar" (one date after "until"): from the post's own day up to that date
    if len(found) == 1:
        d = next(iter(found))
        if re.search(rf"(?:تا|لغایت|الی)\s*(?:روز\s*)?(?:{_WD}\s*)?{d and ''}\d{{1,2}}\s*{_MON_RE}", seg) and 0 < (d - default_start).days <= 10:
            found = {default_start + timedelta(days=i) for i in range((d - default_start).days + 1)}

    # "from 21 Azar until the end of the month" / "until the end of Azar"
    m = re.search(rf"(?:تا|الی|لغایت)\s*(?:پایان|آخر|انتهای)\s*(?:این\s*)?(?:ماه|({_MON})(?:\s*ماه)?)(?![{LET}])", seg)
    if m and len(found) <= 1:
        start = min(found) if found else default_start
        mon = MON_MAP[m.group(1)] if m.group(1) else to_jalali(start)[1]
        end, d = None, start
        for _ in range(75):
            if to_jalali(d)[1] == mon and to_jalali(d + timedelta(days=1))[1] != mon:
                end = d
                break
            d += timedelta(days=1)
        if end:
            found = {start + timedelta(days=i) for i in range((end - start).days + 1)}

    # "for three days" / "the first three days of the week": a count of school days
    _NUM = {"یک": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6, "هفت": 7}
    m = re.search(rf"(?:به\s*مدت\s*)?(?<![{LET}])({'|'.join(_NUM)}|\d)\s*روز(?:ه)?(?![{LET}])(\s*اول\s*(?:این\s*|آینده\s*)?هفته)?", seg)
    if m and not found and not re.search(rf"روز\s*(?:{_WD})", seg[m.start():m.end() + 1]):
        n = _NUM.get(m.group(1)) or int(m.group(1))
        if 1 <= n <= 7:
            start = default_start
            if m.group(2):                                   # first days of the (coming) week
                start += timedelta(days=(7 - persian_weekday(start)) % 7)
            out, d = [], start
            while len(out) < n and (d - start).days < 14:
                if persian_weekday(d) <= 4:
                    out.append(d)
                d += timedelta(days=1)
            found = set(out)

    # "until next week" / "next week": nothing else dated. Runs from the first school day to next week's Wednesday
    m = re.search(rf"(?:(تا|لغایت|الی)\s*(?:پایان|آخر|انتهای)?\s*)?هفته\s*(?:آینده|بعد|آتی)(?![{LET}])", seg)
    if m and not found:
        start = default_start
        while persian_weekday(start) > 4:
            start += timedelta(days=1)
        if not m.group(1):                                   # plain "next week": starts next Saturday
            start = start + timedelta(days=(7 - persian_weekday(start)) % 7)
        end = start
        while persian_weekday(end) != 4 or (end - start).days < 3 and (end - ref).days < 7:
            end += timedelta(days=1)
        found = {start + timedelta(days=i) for i in range((end - start).days + 1)}

    # "until the end of the week" (Wednesday): only when no explicit range is given
    if re.search(r"(?:تا|الی|لغایت)\s*(?:پایان|آخر|انتهای)\s*(?:این\s*)?هفته", seg) and len(found) <= 1 \
            and not (found and persian_weekday(min(found)) > 4):
        start = min(found) if found else default_start
        end = start
        while persian_weekday(end) != 4 and (end - start).days < 7:
            end += timedelta(days=1)
        found = {start + timedelta(days=i) for i in range((end - start).days + 1)}

    # Fridays are never school days. Thursday is normally off too, but when a post names it
    # ("until Thursday") it is kept as stated: it shows in the dates and a Thursday-only closure still counts.
    # "Closed all week" is still judged on Saturday-Wednesday only (see _status_of).
    found = {d for d in found if persian_weekday(d) != 6} or found
    return found or None


# ----------------------------------------------------------------------------- names -> provinces
def _alias_regex(names):
    names = sorted({norm(n) for n in names}, key=len, reverse=True)
    return re.compile(rf"(?<![{LET}])(?:{'|'.join(re.escape(n) for n in names)})(?![{LET}])")


_PROV_ALIAS, _CITY_ALIAS, _SPECIAL = {}, {}, []
for _p in PROVINCES:
    for _n in _p["aliases"]:
        _PROV_ALIAS[norm(_n)] = _p["id"]
    for _n in _p["cities"]:
        if len(_n) >= 3 or _n == "بم":
            _CITY_ALIAS[norm(_n)] = _p["id"]
    for _pat in _p.get("special", []):
        _SPECIAL.append((re.compile(_pat), _p["id"]))
try:  # big generated list of cities / counties / districts (see gazetteer.py)
    from gazetteer import EXTRA_PLACES
    for _pid, _names in EXTRA_PLACES.items():
        for _n in _names:
            if norm(_n) not in _CITY_ALIAS and norm(_n) not in _PROV_ALIAS:
                _CITY_ALIAS[norm(_n)] = _pid
except ImportError:
    pass
_PROV_RE = _alias_regex(_PROV_ALIAS)
_CITY_RE = _alias_regex(_CITY_ALIAS)

_QUAL_RE = re.compile(rf"(?<![{LET}])(?:شهرستان(?:\s*های)?|شهرهای|شهر|منطقه|ناحیه|جزیره)\s+(?!استان)([^\s،,.؛:|/()]+)")
_NOT_CITY = {"دو", "در", "های", "را", "از", "به", "با", "که", "این", "آن", "هم", "نیز", "هر", "تمام", "تمامی", "همه", "کل", "بود", "است", "شد", "را", "استان", "مدارس", "اعمال", "نیز", "همچنین", "دیگر", "برخی", "بعضی", "سایر", "روستاهای", "مناطق", "ابتدایی", "متوسطه", "دبستان", "می", "شود", "شده", "است", "هستند", "خواهد", "بودن", "منطقه", "شهرستان", "شهرها"}
_NEWS_AGENCY = re.compile(r"خبرگزاری\s+فارس")


def find_places(seg: str):
    """[(start, end, province_id, 'prov'|'city', text)] for every province / city mentioned."""
    seg = _NEWS_AGENCY.sub(" ", seg)
    out = []
    for m in _PROV_RE.finditer(seg):
        out.append((m.start(), m.end(), _PROV_ALIAS[m.group(0)], "prov", m.group(0)))
    for pat, pid in _SPECIAL:
        for m in pat.finditer(seg):
            out.append((m.start(), m.end(), pid, "prov", m.group(0).strip()))
    for m in _CITY_RE.finditer(seg):
        out.append((m.start(), m.end(), _CITY_ALIAS[m.group(0)], "city", m.group(0)))
    out.sort()
    # "شهر تهران" / "شهرستان کازرون": a qualifier makes the following name a city-level mention
    quals = []
    for q in _QUAL_RE.finditer(seg):
        if q.group(1) in _NOT_CITY or len(q.group(1)) < 2:
            continue
        quals.append((q.start(1), q.group(1)))
        # "شهرستان لامرد و مهر": the names joined by "و" / "،" are cities too
        pos = q.end()
        for _ in range(4):
            m2 = re.match(rf"\s*(?:و|،|,)\s*([{LET}]+)", seg[pos:])
            if not m2 or m2.group(1) in _NOT_CITY or len(m2.group(1)) < 2:
                break
            quals.append((pos + m2.start(1), m2.group(1)))
            pos += m2.end()
    return seg, out, quals


# ----------------------------------------------------------------------------- polarity & level
CLOSED_RE = re.compile(r"تعطیل|غیرحضوری|مجازی")
OPEN_RE = re.compile(rf"(?<![{LET}])حضوری|دایر|روال (?:عادی|معمول)|بازگشایی|باز (?:است|هستند|می ?شوند)")
NEG_RE = re.compile(r"(?:نخواهیم|نیست|نشد|نشدند|نشده|نمی ?شود|نمیشود|نخواهد|منتفی|لغو|نداریم|ندارد|نرسیده|نرسید)")
PENDING_RE = re.compile(
    r"زمان\s*بندی|برنامه\s+(?:زمانی|کلاس|هفتگی)|ساعت\s+کلاس|آزمون|امتحان|جز\s+در|دنبال\s+کنید|عضو\s+شوید|از\s+اینجا|عدم\s+تعطیل|عدم\s+غیر|دیگر\s+.{0,60}نخواهیم|نخواهیم\s+داشت|طنز|یا\s+برخی|یا\s+تا\s+پایان\s+هفته|موردی|از این پس|احتمال|ممکن است|شایعه|تکذیب|جعلی|فیک|غیر ?رسمی|شنیده|هنوز|موکول|مشخص نیست|نامشخص|خواستار|در صورت|"
    r"(?:تاکنون|تا کنون|تا الان|تا این لحظه)\s+.{0,70}?(?:نشده|نیامده|نشد|نشدند|نکرده|ندارد)|"
    r"(?:پیشنهاد|درخواست)\s+(?:تعطیلی|غیرحضوری|مجازی)|"
    rf"(?<![{LET}])اگر(?![{LET}])|"
    r"(?:ساعاتی|دقایقی|ساعات|لحظاتی)\s*(?:دیگر|آینده)|"
    r"(?:اعلام|مشخص|منتشر)\s*(?:می ?شود|خواهد ?شد)|"
    r"تصمیم ?(?:گیری|نهایی).{0,40}(?:خواهد|می ?شود)|منتظر|"
    r"نظر ?سنجی|\u061f|\?|انتظار\s+(?:تایید|تأیید|تاییدیه|ابلاغ)|"
    r"اختیار\s+تصمیم|به\s+عهده|بر\s+عهده|گرمایشی|"
    rf"شنبه\s+ها(?![{LET}])|"
    r"کلاسا|اینترنت[^.\n]{0,150}رایگان|رایگان[^.\n]{0,50}شاد|بستگی\s+دارد|انتخاب\s+دولت|مترمکعب|دور\s*کار|مادران\s+شاغل|تابع\s+(?:تصمیم|مصوب)|احتمال\s+(?:\d+\s*درصد\S*\s+)?(?:تعطیلی|غیر ?حضوری|مجازی|ادامه|تمدید)|محتمل|هنوز|مشخص\s+نیست|بلاتکلیف|"
    r"(?:گرفته|اتخاذ|اعلام|نهایی|ابلاغ)\s+نشده|فعلا\s+.{0,25}نشد|"
    rf"(?<![{LET}])آیا(?![{LET}])")
ONLY_RE = re.compile(rf"(?:صرف[اً]*|فقط|تنها)\s+(?:مربوط\s+به\s+|برای\s+|در\s+)?(?:روز\s+)?(?:{_WD}|\d)")
NOT_SCHOOL_SUBJECT_RE = re.compile(r"اماکن|مراکز|ورزش|باشگاه|استخر|بانک|بیمارستان|درمانگاه|پست|مترو|اتوبوس|پرواز|فرودگاه|دادگاه|دادگستری|شهرداری|ادارات|اداره|سینما|موزه|کتابخانه|مساجد|حرم|بازار|مسابقات|لیگ|جشنواره|همایش|کنکور|آزمون|امتحان|واحدهای|اسناد\s+رسمی|دفاتر|سردفتر|دفتریار|ثبت\s+احوال|گذرنامه|دانشگاه\s+آزاد|دستگاه(?:\s*های)?\s*اجرایی|کارکنان|کارمندان|ساعات?\s+کاری|وقت\s+اداری")
STRICT_SCHOOL_RE = re.compile(r"مدرس|مدارس|دانش ?آموز|دبستان|دبیرستان|کودکستان|ابتدایی|متوسطه")
NATION_RE = re.compile(r"(?:سراسر|کل|تمام(?:ی)?|همه|کلیه)\s+(?:کشور|استان ?ها(?:ی کشور)?)|(?:تعطیلی|تعطیل)\s+سراسری|سراسری\s+(?:شد|است|اعلام)")
CLOSE_WORD_RE = re.compile(r"تعطیل|غیر ?حضوری|مجازی")


# "By government resolution, Tuesday 1 Dey, education is virtual": a nationwide decision that never says "whole country"
INPERSON_REST_RE = re.compile(r"(?P<head>.*?)(?:به\s*صورت\s+)?حضوری\s+و\s+در\s+سایر\s+(?:نقاط|مناطق|شهرستان\s*ها|شهرها|شهرستانها)(?:\s+استان)?\s+(?:غیرحضوری|مجازی|تعطیل)")
SOME_RE = re.compile(r"(?:برخی|بعضی|تعدادی|چند)\s+(?:از\s+)?(?:شهرستان|شهر|مناطق|نقاط|روستا|بخش)")
GOV_RE = re.compile(r"سخنگوی\s+وزارت\s+آموزش|وزیر\s+آموزش|مصوبه\s+(?:دولت|هیئت|ستاد|شورای\s+عالی)|تصمیم\s+(?:دولت|هیئت\s+وزیران)|هیئت\s+وزیران|ستاد\s+(?:ملی|مدیریت)")
EDU_RE = re.compile(r"آموزش(?!\s*عالی)|مدرس|مدارس|کلاس|دانش ?آموز")


def looks_national(text: str) -> bool:
    """quick test used before the classifier: a nationwide closure / holiday announcement"""
    t = norm(text)
    return bool(NATION_RE.search(t) and CLOSE_WORD_RE.search(t))


EXC_RE = re.compile(r"(?<![%s])(?:بجز|به ?جز|غیر ?از|مگر|باستثنای|به ?استثنای)(?![%s])\s*:?" % (LET, LET))
UNI_RE = re.compile(r"دانشگاه|دانشجو|آموزش عالی")
SCHOOL_RE = re.compile(r"مدرس|مدارس|دانش ?آموز|کودکستان|مهد|دبستان|دبیرستان")
# a real school word is needed ("kindergartens closed" alone is not a school closure)
SCHOOL_CORE_RE = re.compile(r"مدرس|مدارس|دانش ?آموز|ابتدایی|متوسطه|دبیرستان|دبستان|مقاطع|کلاس")
# only "ابتدایی" means primary level; kindergarten / preschool words alone must not
PRIMARY_RE = re.compile(r"ابتدایی|(?<!پیش )(?<!پیش)دبستان(?![یا])")
SECONDARY_RE = re.compile(r"متوسطه|دبیرستان|هنرستان")
LIST_HEADER = re.compile(r"آخرین وضعیت تعطیلی|وضعیت تعطیلی مدارس")


def _negated(seg, m):
    return NEG_RE.search(seg[m.end(): m.end() + 45]) is not None


NO_ONLINE_RE = re.compile(r"(?:برگزار|ارائه|اجرا)\s+نشدن\s+(?:آموزش|کلاس ?ها(?:ی)?|فعالیت)?\s*(?:های\s+)?(?:غیرحضوری|مجازی)(?:\s+مدارس)?"
                          r"|(?:آموزش|کلاس|فعالیت)\s*(?:های\s+)?(?:غیرحضوری|مجازی)\s+(?:هم\s+)?(?:نخواهند|نخواهد)\s+(?:داشت|بود|شد)"
                          r"|(?:آموزش|کلاس|فعالیت)\s*(?:های\s+)?(?:غیرحضوری|مجازی)\s+(?:هم\s+)?(?:نداریم|ندارند|ندارد)")


def decide(seg: str, list_mode: bool, has_dates: bool):
    """-> (polarity 'closed'|'open'|None, level 'all'|'primary'|'secondary')"""
    seg = NO_ONLINE_RE.sub(lambda m: " " * len(m.group(0)), seg)      # "no online classes either": part of the closure, not a denial of it
    closed, neg = [], []
    for m in CLOSED_RE.finditer(seg):
        (neg if _negated(seg, m) else closed).append(m.start())
    # "آموزش حضوری ... تعطیل است" names the thing being closed; it is not an "open" statement
    _seg_o = re.sub(r"(?:آموزش|فعالیت|کلاس ?ها(?:ی)?|برگزاری)\s+(?:های\s+)?حضوری", lambda m: " " * len(m.group(0)), seg) if closed else seg
    opens = [m.start() for m in OPEN_RE.finditer(_seg_o)]
    opens_all = sorted(opens + neg)
    # "متوسطه اول" (lower secondary) alone is not the whole secondary level
    _seg_l = re.sub(r"متوسطه\s*(?:ی\s*)?(?:دوره\s*)?اول(?:\s*و\s*دوم)?(?![{}])".format(LET), lambda m: " " * len(m.group(0)) if "دوم" not in m.group(0) else m.group(0), seg)
    has_p, has_s = bool(PRIMARY_RE.search(seg)), bool(SECONDARY_RE.search(_seg_l))

    if closed and not opens_all:
        pol = "closed"
    elif opens_all and not closed:
        pol = "open"
    elif closed and opens_all:
        pol = "closed" if (has_p and has_s) else ("closed" if closed[0] < opens_all[0] else "open")
    elif list_mode and (has_p or has_s or "مقاطع" in seg or has_dates):
        pol = "closed"
    else:
        return None, "all"

    has_s1 = bool(SECONDARY_RE.search(seg)) and not has_s        # only "lower secondary" (متوسطه اول) is named
    if has_s1 and not re.search(r"دوم|دبیرستان|هنرستان", seg):
        level = "lower" if has_p else "lowersec"
    elif has_p and not has_s:
        level = "primary"
    elif has_p and has_s:
        level = "primary" if (pol == "closed" and opens) else "all"
    elif has_s:
        level = "secondary"
    else:
        level = "all"
    if pol == "closed" and "بقیه" in seg:  # "only kindergartens in person, the rest online"
        level = "all"
    return pol, level


# ----------------------------------------------------------------------------- segments & events
def split_segments(t: str):
    t = re.sub(r"[🔹🔸▫▪•◾◽🔺🔻]️?", "\n", t)
    if t.count("✅") >= 3:                        # inline roundup: "✅ online 3 days: A ✅ until the end of the week: B, C ..."
        _head = t.split("✅")[0]
        t = t.replace("✅", "\nمدارس " if "مدارس" in _head else "\n")      # each line keeps the header's subject
    t = re.sub(r"\s\+\s?", "\n", t)
    t = re.sub(r"(?<=\s)(?=\d{1,2}\s*[.)]\s*[^\d\s])", "\n", t)
    parts = []
    for chunk in t.split("\n"):
        parts += re.split(r"(?<=[.!؟?])\s+", chunk)
    parts = [p.strip(" -–—|:") for p in parts if len(p.strip()) > 3]
    # "Lamerd schools online until Friday AND Jahrom primary schools online tomorrow": one sentence, two decisions
    out = []
    for part in parts:
        pieces = re.split(r"\s+و\s+(?=(?:مدارس|دانش ?آموزان)\s)", part)
        if len(pieces) > 1 and all(re.search(r"حضوری|مجازی|تعطیل|دایر", x) for x in pieces):
            # a clause with no place of its own ("... and secondary schools are in person") only
            # refines the clause before it; drop it rather than guess where it applies
            pieces = [x for x in pieces if find_places(x)[1] or find_places(x)[2]]
            out += pieces
        else:
            out.append(part)
    return out


@dataclass
class Event:
    province: str
    polarity: str            # closed | open
    level: str               # all | primary | secondary
    scope: str               # province | cities
    dates: list              # ISO strings
    posted: str              # ISO datetime (Tehran time)
    post_id: int = 0
    url: str = ""
    text: str = ""
    cities: list = field(default_factory=list)
    assumed_date: bool = False
    fill: bool = False       # 'everyone except X' announcement: weaker than a province's own post
    except_cities: list = field(default_factory=list)   # 'closed, EXCEPT these places'
    source: str = ""          # channel / site the post came from
    only: bool = False       # 'the decision applies ONLY to these dates' (cancels earlier longer closures)


def source_of(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)(?:/s)?/?([^/]*)", url or "")
    if not m:
        return ""
    return m.group(2) if m.group(1) == "t.me" and m.group(2) else m.group(1)


PROMO_RE = re.compile(r"(?:✅|🆔|📣|📌|🔻|🔔)?\s*[^\n./]{0,60}(?:اولین کانال|پرمخاطب ?ترین|رسانه مجازی|کانال رسمی)[^\n]*")
HEDGE_TAIL_RE = re.compile(r"\s+و\s+(?:(?!\sو\s)[^،.\n])*?(?:ممکن(?:ه| است| می)|احتمال|شاید)[^.\n]*")


SLOGAN_RE = re.compile(r"(?:^|\s)اینجا\s+\S+(?:\s+\S+)?\s+است[^\n]*|\[@\w+\]\(https?://t\.me/[^)]*\)")


def clean_post(t: str) -> str:
    """Take out what is not news: a channel's own signature line, and a trailing "... and maybe X too" clause."""
    t = PROMO_RE.sub("", t)
    t = SLOGAN_RE.sub(" ", t)          # "اینجا زنجان است 👇 [@zanjandili](...)": the channel's own city, not the news
    t = HEDGE_TAIL_RE.sub("", t)
    # "Saturday is closed, like last Wednesday": the second weekday is a reference to a past day, not a date of this decision
    t = re.sub(rf"(?:مانند|مثل|همانند|همچون)\s+(?:روز\s+)?(?:\S*\s+)?(?:[{LET}]*شنبه)(?:\s*گذشته)?", " ", t)
    # "... closed, and if necessary it will be held online": the conditional tail is not part of the decision
    t = re.sub(r"\s*(?:و\s*)?در\s+صورت\s+(?:ضرورت|نیاز|لزوم)[^.\n]*", "", t)
    t = re.sub(r"(?:^|(?<=[/\s]))(?:چنانچه|اگر|در\s*صورتی\s*که)\s[^/\n.]*", " ", t)      # "if some counties ... they will announce locally": a condition, not news
    # a separate clause about dormitories ("/ دورمیٰ closed until 1 Dey") has its own dates: it must not extend the school dates
    return re.sub(r"(?:^|[/\n])\s*(?:تعطیلی\s+)?خوابگاه[^/\n]*", " ", t)


# posts sent in by readers ("#پیام_شما", "ارسالی مخاطبین" ...) are not announcements: ignore the whole post
USER_MSG_RE = re.compile(
    r"#?\s*(?:پیام|نظر|گزارش|ارسال[یِ]?|خبر)[\s_]*(?:های[\s_]*)?(?:شما|مخاطب(?:ین|ان)?|کاربر(?:ان)?|خوانندگان|دنبال\s*کنندگان|مردمی)"
    r"|#\s*(?:پیام(?:ها|های)?[\s_]*(?:های[\s_]*)?دریافتی|حرف[\s_]*مردم|صدای[\s_]*مردم|ارسالی|مردمی|خبرنگار[\s_]*مردمی|گزارش[\s_]*مردمی)|(?:ارسالی|ارسال\s+شده)\s+(?:از\s+)?(?:طرف\s+)?(?:شما|مخاطب)")


def analyze_post(text: str, posted: datetime, post_id: int = 0, url: str = ""):
    t = clean_post(norm(text))
    if USER_MSG_RE.search(norm(text)):
        return []
    if len(t) < 8 or "سایر استان" in t:
        return []
    segs = split_segments(t)
    list_mode = bool(LIST_HEADER.search(t))
    seg_dates = [extract_dates(s, posted) for s in segs]
    # dates carry forward to later segments, then backward from the first one that has any
    # A segment without dates inherits from a neighbour only when that neighbour is a pure header
    # ("Monday 16 Azar:" + list) or names a single day; a multi-day range that sits next to its own
    # province must not leak onto other provinces ("... until the end of the week" in a roundup).
    own = [bool(find_places(x)[1]) for x in segs]
    single_prov = len({p[2] for p in find_places(t)[1]}) == 1      # a post about one province: its date range applies to all its parts
    def carries(i):
        return bool(seg_dates[i]) and (len(seg_dates[i]) == 1 or not own[i] or single_prov)
    last = None
    for i, d in enumerate(seg_dates):
        if d:
            last = d if carries(i) else None
        elif last:
            seg_dates[i] = last
    first = next((d for i, d in enumerate(seg_dates) if d and carries(i)), None)
    seg_dates = [d or first for d in seg_dates]

    # provinces named anywhere in the post (for segments that don't repeat the name)
    whole_seg, whole_places, _ = find_places(t)
    post_provs = {p[2] for p in whole_places}

    default_day = posted.date() if posted.hour < 12 else posted.date() + timedelta(days=1)
    while persian_weekday(default_day) == 6:          # Friday is never a school day: an undated post means the next working day
        default_day += timedelta(days=1)
    GOV_DEC = bool(GOV_RE.search(t))
    events = []
    for idx, (seg, dates) in enumerate(zip(segs, seg_dates)):
        if PENDING_RE.search(seg):
            continue
        if len(re.sub(r"[#@]\S+", "", seg).strip(" 🔴🔵🟣⭕️✅💢|-:")) < 12:
            continue                      # only hashtags / handles: no sentence to read
        if "علمیه" in seg or "حوزه" in seg:
            continue
        if re.search(r"پردیس|دانشکده|دانشگاه|خوابگاه|دانشجو", seg) and not STRICT_SCHOOL_RE.search(seg):
            continue                      # a university campus ("Pardis of Karaj") is not a school, nor the Pardis county
        nat, cw = NATION_RE.search(seg), CLOSE_WORD_RE.search(seg)
        # a nationwide closure must name its day (tomorrow / a weekday / a date): undated chatter is ignored
        # ... and it must be the *whole country*: a sentence that names a province or city is local news,
        # and sports venues, offices, universities, service centers etc. are not school closures
        if nat and cw and dates and not EXC_RE.search(seg) and not _negated(seg, cw) \
                and not find_places(seg)[1] and not re.search(r"با وجود|فعال هستند|دایر", seg) \
                and (STRICT_SCHOOL_RE.search(seg) or not (NOT_SCHOOL_SUBJECT_RE.search(seg) or "دانشگاه" in seg)):
            # "Wednesday 18 Azar is a holiday across the country" -- no school words or province names needed
            lvl = "all"
            if STRICT_SCHOOL_RE.search(seg) or SCHOOL_CORE_RE.search(seg):
                pol_n, lvl = decide(seg, list_mode, bool(dates))
                if pol_n != "closed":
                    continue
            for p in PROVINCES:
                events.append(Event(
                    province=p["id"], polarity="closed", level=lvl, scope="province",
                    dates=[x.isoformat() for x in sorted(dates or {default_day})],
                    posted=posted.isoformat(timespec="minutes"), post_id=post_id, url=url,
                    text=seg[:700], assumed_date=dates is None, fill=True, source=source_of(url)))
            continue
        # a government decision (anywhere in the post) that makes education virtual / closed on a named day, with no place named at all
        if GOV_DEC and dates and not post_provs and not find_places(seg)[1] and not EXC_RE.search(seg):
            _m = EDU_RE.search(seg)
            if _m:
                pol_g, lvl_g = decide(seg[_m.start():], list_mode, True)
                if pol_g == "closed":
                    for p in PROVINCES:
                        events.append(Event(
                            province=p["id"], polarity="closed", level=lvl_g, scope="province",
                            dates=[x.isoformat() for x in sorted(dates)],
                            posted=posted.isoformat(timespec="minutes"), post_id=post_id, url=url,
                            text=seg[:700], assumed_date=False, fill=True, source=source_of(url)))
                    continue
        # "in A, B and C it is in person, in the rest of the province online": the province is closed EXCEPT the listed places
        _ip = INPERSON_REST_RE.search(seg)
        if _ip and dates:
            head = re.sub(r"\([^)]*\)", " ", seg[:_ip.end("head")])       # "(except districts X, Y)": parts of a county, not drawn on the map
            _, hp, _hq = find_places(head)
            pids = {x[2] for x in hp} or set(post_provs)
            if len(pids) == 1:
                pid = next(iter(pids))
                names = list(dict.fromkeys(x[4] for x in hp if x[3] == "city" and x[2] == pid))
                lst = head[head.find("شهرستان"):] if "شهرستان" in head else head
                for tok in re.split(r"[،,]|\sو\s", lst):             # "A, B, C": names the place finder skipped (e.g. a bare "Rudbar")
                    words = tok.split()
                    for n in (3, 2, 1):
                        if len(words) >= n and resolve_counties(pid, [" ".join(words[-n:])]):
                            names.append(" ".join(words[-n:]))
                            break
                names = list(dict.fromkeys(names))
                if names:
                    events.append(Event(
                        province=pid, polarity="closed", level="all", scope="province",
                        dates=[x.isoformat() for x in sorted(dates)],
                        posted=posted.isoformat(timespec="minutes"), post_id=post_id, url=url,
                        text=seg[:700], except_cities=names, source=source_of(url)))
            continue
        ex = EXC_RE.search(seg)
        exc_tail = None
        if ex:
            head, tail = seg[:ex.start()], seg[ex.end():]
            if "کشور" in head and SCHOOL_CORE_RE.search(head):
                # "all schools in the country are online EXCEPT A, B, C": every other province is closed
                pol_c, level_c = decide(head, list_mode, bool(dates))
                if pol_c == "closed" and not re.search(rf"[{LET}]", tail):
                    continue        # "... except" with the list cut off: we cannot tell which provinces, so do not guess
                if pol_c == "closed":
                    if not find_places(tail)[1] and re.search(r"زیر|ذیل|پایین|به\s+شرح|ادامه", tail):
                        _pos = t.find(seg[ex.start():ex.end() + 8])
                        tail = tail + " " + (t[_pos:] if _pos >= 0 else " ".join(segs[idx + 1:]))      # "except the provinces below": the list is in the bullets that follow
                    _, tplaces, _q = find_places(tail)
                    if not tplaces and not any(norm(q["fa"]) in tail for q in PROVINCES):
                        continue                # no exception list to read: do not close the whole country
                    excepted = {x[2] for x in tplaces}
                    # in an exception list a bare 'فارس' / 'مرکزی' is the province itself
                    excepted |= {q["id"] for q in PROVINCES if norm(q["fa"]) in tail}
                    for p in PROVINCES:
                        if p["id"] not in excepted:
                            events.append(Event(
                                province=p["id"], polarity="closed", level=level_c, scope="province",
                                dates=[x.isoformat() for x in sorted(dates or {default_day})],
                                posted=posted.isoformat(timespec="minutes"), post_id=post_id, url=url,
                                text=seg[:700], assumed_date=dates is None, fill=True, source=source_of(url)))
                continue
            exc_tail = tail
            if find_places(head)[1] or decide(head, list_mode, bool(dates))[0] is not None:
                seg = head                      # "Qom is in person, EXCEPT Jafariyeh ..."
            else:                               # "EXCEPT Jafariyeh, all of Qom is in person"
                cut = re.search(r"[،,]", tail)
                if not cut:
                    continue
                exc_tail, seg = tail[:cut.start()], tail[cut.end():]
            if not SCHOOL_CORE_RE.search(seg):
                continue
        if UNI_RE.search(seg) and not SCHOOL_RE.search(seg):
            continue
        if not SCHOOL_CORE_RE.search(seg):
            continue
        seg2, places, quals = find_places(seg)
        provs = {p[2] for p in places}
        inherited = False
        if not provs:
            if len(post_provs) != 1:
                continue
            provs, inherited = set(post_provs), True
            # the header named the place ("schools of Kish island ..."): its bullets are about that place only
            ctx_cities = [x[4] for x in whole_places if x[3] == "city" and x[2] in provs]
        pol, level = decide(seg, list_mode, bool(dates))
        if pol is None:
            continue
        if re.search(r"استثنایی|نیازهای\s*ویژه", seg) and not (PRIMARY_RE.search(seg) or SECONDARY_RE.search(seg)):
            # special-needs schools are their own kind of school: closed = a partial closure, "in person" says nothing about the rest
            if pol != "closed":
                continue
            level = "special"

        # City-level evidence per province.
        #  - qualifier words ("شهرستان X", "شهر X") always count
        #  - a bare city name counts too, UNLESS the post also says "استان <province>"
        #    (so "فوری تبریز | مدارس استان آذربایجان شرقی ..." stays province-wide)
        alias_ev = {pid: [] for pid in provs}
        qual_ev = {pid: [] for pid in provs}
        explicit = set()
        for (s0, e0, pid, kind, txt) in places:
            if kind == "city":
                alias_ev[pid].append(txt)
            elif txt.startswith("استان") or re.search(r"استان(?:\s*های)?\s*$", seg2[max(0, s0 - 14):s0]):
                explicit.add(pid)
        for qpos, qtext in quals:
            hit = next((p for p in places if p[0] == qpos), None)
            if hit:
                qual_ev.setdefault(hit[2], []).append(qtext)
            elif places:  # unknown city: attach to the nearest province named in this segment
                qual_ev.setdefault(min(places, key=lambda p: abs(p[0] - qpos))[2], []).append(qtext)
            elif inherited:
                for pid in provs:
                    qual_ev[pid].append(qtext)
        for pid in provs:
            cities = list(dict.fromkeys(qual_ev.get(pid, []) + ([] if pid in explicit else alias_ev.get(pid, []))))
            if inherited and not cities:
                cities = list(dict.fromkeys(ctx_cities))
            if not cities and SOME_RE.search(seg):
                continue            # "schools of SOME counties of X are online": which ones is in the lines that follow, never the whole province
            ev = Event(
                province=pid, polarity=pol, level=level,
                scope="cities" if cities else "province",
                dates=[x.isoformat() for x in sorted(dates or {default_day})],
                posted=posted.isoformat(timespec="minutes"), post_id=post_id, url=url,
                text=seg[:700], cities=cities, assumed_date=dates is None, source=source_of(url),
                only=bool(dates) and pol == "closed" and bool(ONLY_RE.search(seg)))
            events.append(ev)
            if exc_tail is not None and ev.scope == "province":
                _, tp, tq = find_places(exc_tail)
                names = [x[4] for x in tp if x[3] == "city" and x[2] == pid] + [q[1] for q in tq if q[1] not in _NOT_CITY and len(q[1]) >= 3]
                names = list(dict.fromkeys(names))
                if pol == "open":     # open everywhere EXCEPT these places, which are closed
                    events.append(Event(
                        province=pid, polarity="closed", level="all", scope="cities", dates=ev.dates,
                        posted=ev.posted + ":01", post_id=post_id, url=url, text=seg[:700], cities=names,
                        assumed_date=ev.assumed_date, source=ev.source))
                else:                 # closed everywhere EXCEPT these places
                    ev.except_cities = names
    # "primary and lower secondary: online. Upper secondary: in person": the second bullet only restates what the
    # first one leaves out, so it must not override the (partial) closure
    part = {(e.province, tuple(e.cities)) for e in events if e.polarity == "closed" and e.level != "all"}
    events = [e for e in events if not (e.polarity == "open" and e.level != "all" and (e.province, tuple(e.cities)) in part)]
    return events


# ----------------------------------------------------------------------------- merge
try:
    from counties import COUNTIES, NAME2COUNTY
except ImportError:
    COUNTIES, NAME2COUNTY = {}, {}


def resolve_counties(pid, names):
    """City / county names (as written in a post) -> county ids of that province."""
    tab = NAME2COUNTY.get(pid, {})
    flat = {k.replace(" ", ""): v for k, v in tab.items()}     # "اسدآباد" must match "اسد آباد" and the reverse
    out = []
    for n in names:
        n = norm(n).strip()
        n2 = re.sub(r"^(?:شهرستان|شهر)\s+", "", n)
        cid = tab.get(n) or tab.get(n2) or flat.get(n.replace(" ", "")) or flat.get(n2.replace(" ", ""))
        for c in ([cid] if isinstance(cid, str) else (cid or [])):
            if c not in out:
                out.append(c)
    return out


def _rest_of_week(day: date):
    """School days from `day` to the Wednesday of its Iranian week (Thursday / Friday are days off)."""
    out = []
    while persian_weekday(day) <= 4:
        out.append(day)
        day += timedelta(days=1)
    return out or [day]


def _status_of(e, day: date):
    if e.polarity != "closed":
        return "open"
    if e.level != "all":
        return "partial"
    rest = _rest_of_week(day)
    return "closed_week" if len(rest) >= 2 and all(d.isoformat() in e.dates for d in rest) else "closed_today"


def build_day(events, day: date):
    """One status dict per province for `day` (a datetime.date).
    Each entry also lists ALL posts that back the status (`sources`, `n_sources`) and, where the
    place names are known, the status of every county (`counties`)."""
    iso = day.isoformat()
    out = {}
    for p in PROVINCES:
        pid = p["id"]
        mine = [e for e in events if e.province == pid]
        onlys = [o for o in mine if o.only and o.scope == "province"]
        # a later "only on <date>" decision cancels earlier closures for other days
        evs = sorted((e for e in mine if iso in e.dates and
                      not any(o.posted > e.posted and iso not in o.dates for o in onlys)), key=lambda e: e.posted)
        prov_level = [e for e in evs if e.scope == "province"]
        nonfill = [e for e in prov_level if not e.fill]
        fills = [e for e in prov_level if e.fill]
        last_prov = nonfill[-1] if nonfill else None
        if fills and (last_prov is None or (last_prov.polarity == "open" and fills[-1].posted > last_prov.posted)):
            last_prov = fills[-1]
        status, win = "open", None

        # a later province-wide post replaces earlier city decisions, except a local carve-out (only some grades
        # closed, or the place explicitly open): a generic "province closed" list does not cancel "Kish: upper secondary stays in person"
        city_evs = [e for e in evs if e.scope == "cities" and (last_prov is None or e.posted > last_prov.posted
                                                               or e.level != "all" or e.polarity == "open")]
        city_closed = [e for e in city_evs if e.polarity == "closed"]

        if last_prov and last_prov.polarity == "closed":
            win = last_prov
            status = _status_of(last_prov, day)
        elif city_closed:
            status, win = "partial", city_closed[-1]
        elif last_prov and last_prov.polarity == "open" and last_prov.level == "all":
            win = last_prov

        # every post that agrees with the winning one (and is not older than a contradicting post)
        support = []
        if win:
            same_kind = [e for e in evs if e.scope == win.scope]
            contra = max((e.posted for e in same_kind if e.polarity != win.polarity), default="")
            support = [e for e in same_kind if e.polarity == win.polarity and e.posted >= contra]
            if win.scope == "province" and status == "partial":
                support = [e for e in support if e.level == win.level]
            if win.scope == "cities":
                support = city_closed or support
            if not support:
                support = [win]
        seen, uniq = set(), []
        for e in sorted(support, key=lambda e: e.posted, reverse=True):
            k = (e.url, e.text)
            if k not in seen:
                seen.add(k)
                uniq.append(e)
        first = []                       # newest post of every channel first, so one chatty channel cannot crowd out the rest
        for e in uniq:
            if e.source not in {x.source for x in first}:
                first.append(e)
        chosen = (first + [e for e in uniq if e not in first])[:6]
        srcs = [{"time": e.posted, "url": e.url, "text": e.text[:700], "source": e.source}
                for e in sorted(chosen, key=lambda e: e.posted)]

        cities = []
        for e in city_closed:
            cities += [c for c in e.cities if c not in cities]

        # ---- counties
        counties = {}
        if COUNTIES:
            ids = [cid for cid, c in COUNTIES.items() if c["province"] == pid]
            if last_prov and last_prov.polarity == "closed":
                st = _status_of(last_prov, day)
                exc = set(resolve_counties(pid, last_prov.except_cities))
                for cid in ids:
                    counties[cid] = {"status": "open" if (cid in exc or (COUNTIES[cid].get("parent") in exc and cid not in exc)) else st, "level": last_prov.level, "dates": last_prov.dates}
            per = collections.defaultdict(list)
            for e in city_evs:
                for cid in resolve_counties(pid, e.cities):
                    per[cid].append(e)
            for cid, es in per.items():
                e = es[-1]
                same = [x for x in es if x.polarity == e.polarity][-4:]
                counties[cid] = {"status": _status_of(e, day), "level": e.level, "dates": e.dates,
                                 "sources": [{"time": x.posted, "url": x.url, "text": x.text, "source": x.source} for x in same]}
            for cid in ids:                       # an island city follows its county unless it was named itself
                par = COUNTIES[cid].get("parent")
                if par and cid not in per and par in per:
                    counties[cid] = dict(counties[par])
            if not any(v["status"] != "open" for v in counties.values()):
                counties = {}

        out[pid] = {
            "status": status,
            "level": win.level if win else None,
            "scope": win.scope if win else None,
            "cities": cities if status == "partial" and (win and win.scope == "cities") else [],
            "except": list(last_prov.except_cities) if last_prov and last_prov.polarity == "closed" else [],
            "dates": win.dates if win else [],
            "confirmed_open": status == "open" and bool(win),
            "updated": max((e.posted for e in support), default=None),
            "n_sources": len({e.source or e.url for e in support}),
            "sources": srcs,
            "counties": counties,
        }
    return out


# ----------------------------------------------------------------------------- labels
def fa_digits(s: str) -> str:
    return s.translate({ord(str(i)): c for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")})


def fmt_dates(iso_dates, lang="en"):
    ds = sorted(date.fromisoformat(x) for x in iso_dates)
    if not ds:
        return ""
    def one(d, with_month=True):
        _, jm, jd = to_jalali(d)
        wd = persian_weekday(d)
        if lang == "fa":
            return fa_digits(f"{WEEKDAYS_FA[wd]} {jd}" + (f" {MONTHS[jm - 1]}" if with_month else ""))
        return f"{WEEKDAYS_EN[wd]} {jd}" + (f" {MONTHS_EN[jm - 1]}" if with_month else "")
    if len(ds) == 1:
        return one(ds[0])
    contiguous = all((b - a).days == 1 for a, b in zip(ds, ds[1:]))
    if contiguous:
        sep = " تا " if lang == "fa" else " – "
        _, m0, _ = to_jalali(ds[0])
        _, m1, _ = to_jalali(ds[-1])
        return one(ds[0], with_month=(m0 != m1)) + sep + one(ds[-1])
    return ("، " if lang == "fa" else ", ").join(one(d, False) for d in ds[:-1]) + (", " if lang != "fa" else "، ") + one(ds[-1])
