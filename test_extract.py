# -*- coding: utf-8 -*-
"""
Checks the extractor + merge against real posts.   Run:  python test_extract.py

1. Per-post checks (what each important post must produce).
2. End-to-end: merge ~50 real posts from 6 Dec and compare Monday 7 Dec with the ministry's
   official 20:08 roundup (the answer key). Differences are printed, not hidden.
"""
import sys
from datetime import date, datetime

import extract as X
from provinces import PROVINCES
from sample_posts import EXPECTED_MONDAY, POSTS, ROUNDUP_20_08, SUNDAY_ROUNDUP

MON = date(2026, 12, 7)
fails = 0


def check(name, cond, extra=""):
    global fails
    if not cond:
        fails += 1
    print(("  ok   " if cond else "  FAIL ") + name + (f"   {extra}" if extra and not cond else ""))


def post(pid):
    p = next(p for p in POSTS if p[0] == pid)
    return X.analyze_post(p[2], datetime.strptime(p[1], "%Y-%m-%d %H:%M"), pid)


def ev(pid, province):
    return [e for e in post(pid) if e.province == province]


print("== per-post checks")
e = ev(34861, "east-azerbaijan")
check("tabriz post: E.Azerbaijan closed all, province-wide, Mon-Wed (Thursday is never a school day)",
      e and e[0].polarity == "closed" and e[0].level == "all" and e[0].scope == "province" and len(e[0].dates) == 3, e)
e = ev(34819, "ardabil")
check("Ardabil in-person (date 1405/09/16) -> open on Monday",
      e and all(x.polarity == "open" and "2026-12-07" in x.dates for x in e), e)
e = ev(34889 if False else 34869, "yazd")
check("Yazd 'schools in person, university online' -> open (not closed)", e and e[0].polarity == "open", e)
check("Yazd university-only post ignored", post(34888) and post(34888)[0].polarity == "open")
e = ev(34885, "alborz")
check("Alborz doctor 'Monday is not closed' -> open", e and e[0].polarity == "open", e)
check("Alborz 'official news in minutes' is pending -> no event", post(34896) == [])
check("Mazandaran denial of closure is ignored", post(34961) == [])
check("Kohgiluyeh 'not closed for now' -> open", ev(34881, "kohgiluyeh") and ev(34881, "kohgiluyeh")[0].polarity == "open")
e = ev(34975, "isfahan")
check("Isfahan 'primary closed, secondary normal' -> closed, primary level",
      e and e[0].polarity == "closed" and e[0].level == "primary", e)
e = ev(34959, "fars")
check("Shiraz/Sadra primary -> Fars, cities scope, primary", e and e[0].scope == "cities" and e[0].level == "primary", e)
e = ev(34945, "fars")
check("Darab (city) post -> Fars, cities scope", e and e[0].scope == "cities", e)
e = ev(34907, "kerman")
check("Bam & Sirjan -> Kerman, cities scope", e and e[0].scope == "cities" and e[0].polarity == "closed", e)
e = ev(34929, "kerman")
check("Kerman CITY in person -> open, cities scope", e and e[0].polarity == "open" and e[0].scope == "cities", e)
e = ev(34978, "kermanshah")
check("Kermanshah official post: all levels closed, covers Mon-Wed",
      e and all(x.polarity == "closed" and x.level == "all" and x.scope == "province" for x in e)
      and {"2026-12-07", "2026-12-08", "2026-12-09"} <= {d for x in e for d in x.dates}, e)
check("Kindergarten words alone do not make a closure 'primary only'",
      ev(34958, "bushehr") and ev(34958, "bushehr")[0].level == "all")
check("Roundup post splits into 17 provinces",
      len({x.province for x in X.analyze_post(ROUNDUP_20_08, datetime(2026, 12, 6, 20, 8))}) >= 17)

print("\n== end to end: all posts merged, Monday 7 Dec vs the ministry's 20:08 roundup")
events = []
for pid, t, text in POSTS:
    events += X.analyze_post(text, datetime.strptime(t, "%Y-%m-%d %H:%M"), pid)
day = X.build_day(events, MON)
print(f"  {len(events)} events from {len(POSTS)} posts")

expected = {pid: st for st, ids in EXPECTED_MONDAY.items() for pid in ids}
# Differences that are explained by the posts themselves (the posts disagree with the roundup):
KNOWN = {
    "kerman": ("partial", "roundup omits Kerman, but the official Kerman post (34846) says primary schools are online"),
    "mazandaran": ("closed_week", "an 18:33 channel post says 'until end of week'; the ministry says Monday only"),
}
rows, diffs, known = [], [], []
for p in PROVINCES:
    got, want = day[p["id"]]["status"], expected.get(p["id"], "open")
    if got == want:
        continue
    if KNOWN.get(p["id"], (None,))[0] == got:
        known.append((p["id"], want, got, KNOWN[p["id"]][1]))
    else:
        diffs.append((p["id"], want, got))
print(f"  exact agreement with the official roundup: {31 - len(diffs) - len(known)} of 31 provinces")
for pid, want, got, why in known:
    print(f"    explained difference: {pid:<12} roundup {want}, we say {got} -- {why}")
for pid, want, got in diffs:
    print(f"    UNEXPLAINED: {pid:<18} roundup says {want:<13} we say {got}")
check("no unexplained differences", not diffs)

print("\n== list-style roundup (Dec 5) -> Sunday 6 Dec")
_id, _t, _txt = SUNDAY_ROUNDUP
_sun = X.build_day(X.analyze_post(_txt, datetime.strptime(_t, "%Y-%m-%d %H:%M"), _id), date(2026, 12, 6))
check("23 provinces listed: 20 closed + 3 partial (Tehran/Gilan/Isfahan primary only)",
      sum(v["status"] == "closed_today" for v in _sun.values()) == 20
      and sorted(k for k, v in _sun.items() if v["status"] == "partial") == ["gilan", "isfahan", "tehran"],
      {k: v["status"] for k, v in _sun.items() if v["status"] != "open"})

print("\n== posts from 7 Dec (found by the first live run)")
def live(text, t):
    return X.analyze_post(text, datetime.strptime(t, "%Y-%m-%d %H:%M"), 1)
EXC = live("🔴فردا کل مدارس کشور غیرحضوریه ، بجز : تهران، خراسان جنوبی، خراسان شمالی، سمنان، فارس، قم، کرمان، کهگیلویه و بویراحمد، مرکزی، یزد", "2026-12-07 19:20")
_d = X.build_day(EXC, date(2026, 12, 8))
check("'all schools online except ...': excepted provinces stay open",
      all(_d[k]["status"] == "open" for k in ["tehran", "yazd", "qom", "kerman", "fars", "semnan", "markazi", "kohgiluyeh"]),
      {k: v["status"] for k, v in _d.items()})
check("'all schools online except ...': the other 21 are closed", sum(v["status"] != "open" for v in _d.values()) == 21)
BAH = live("⭕️ فوری تهران | مدارس بهارستان تا پایان هفته غیرحضوری شد! فرماندار بهارستان اعلام کرد با توجه به گزارش ابتلای بیش از 30 درصد دانش آموزان به آنفلوانزا، تمامی مدارس شهرستان در هر دو نوبت صبح و عصر، از روز سهشنبه 17 آذرماه تا پایان هفته غیرحضوری است.", "2026-12-07 13:43")
_t = X.build_day(BAH + EXC, date(2026, 12, 8))["tehran"]
check("Tehran tomorrow: only Baharestan (no junk cities, not province-wide)",
      _t["status"] == "partial" and _t["cities"] == ["بهارستان"], _t)
check("university post is not a school closure",
      live("تمامی کلاس های آموزشی دانشگاه خلیج فارس در همه مقاطع تحصیلی، از ظهر امروز دوشنبه 16 آذر تا پایان شنبه 21 آذرماه به صورت غیرحضوری برگزار خواهند شد.", "2026-12-07 14:14") == [])
Q = live("معاون هماهنگی امور عمرانی استاندار قزوین خبر داد : فعالیت مدارس و دانشگاه های استان قزوین در روزهای سهشنبه و چهارشنبه 16 و 18 آذر غیرحضوری شد", "2026-12-07 16:37")
check("Qazvin 'Tue and Wed 16 and 18 Azar' (typo) -> Tue/Wed, not Monday",
      Q and sorted(Q[0].dates) == ["2026-12-08", "2026-12-09"], Q)

print("\n== 'except' inside one province + county level")
D8 = date(2026, 12, 8)
def fars(text):
    ev = live(text, "2026-12-07 20:00")
    return X.build_day(ev, D8)["fars"]
f = fars("مدارس استان فارس فردا حضوری است، بجز شهرستان داراب که غیرحضوری شد")
check("'Fars in person EXCEPT Darab (online)' -> partial, only Darab closed",
      f["status"] == "partial" and [k for k, v in f["counties"].items() if v["status"] != "open"] == ["fars:darab"], f)
f = fars("مدارس استان فارس فردا غیرحضوری است، بجز شهرستان داراب")
check("'Fars online EXCEPT Darab' -> closed, Darab open",
      f["status"] == "closed_today" and f["counties"]["fars:darab"]["status"] == "open"
      and f["counties"]["fars:shiraz"]["status"] == "closed_today", f)
f = fars("بجز شهرستان داراب، مدارس استان فارس فردا حضوری است")
check("'EXCEPT Darab, Fars in person' is NOT read as closed", f["status"] != "closed_today", f)
two = live("مدارس استان فارس فردا غیرحضوری شد", "2026-12-07 20:00") + live("🔴 فارس | فردا مدارس غیرحضوری شد", "2026-12-07 21:00")
two[1].source, two[0].source = "chanB", "chanA"
f = X.build_day(two, D8)["fars"]
check("two channels agree -> both listed as sources", f["n_sources"] == 2 and len(f["sources"]) == 2, f["sources"])

print("\n== bugs found in the 8 Dec data")
B = live("🔴فوری کرمان | مدارس شهرستان بم استان کرمان هم فردا غیرحضوری اعلام شد", "2026-12-07 16:10")
_k = X.build_day(B, date(2026, 12, 8))["kerman"]
check("Bam post (with 'استان کرمان' in it) is partial, not province-wide", _k["status"] == "partial" and _k["cities"] == ["بم"], _k)
EXT = live("در استان های اصفهان، سیستان و بلوچستان، چهارمحال و بختیاری نیز مدارس در تمامی مقاطع تحصیلی روز سهشنبه 17 آذر غیرحضوری هستند.", "2026-12-07 18:49")
ONLY = live("تصمیم فعلی برای فعالیت غیرحضوری مدارس سراسر استان اصفهان، صرفاً مربوط به روز سهشنبه 17 آذرماه است", "2026-12-07 20:18")
OLD = live("مدارس استان اصفهان از دوشنبه تا پایان هفته غیرحضوری شد", "2026-12-06 20:53")
_i = lambda d: X.build_day(OLD + EXT + ONLY, d)["isfahan"]["status"]
check("Isfahan 'only Tuesday' after an older 'until end of week': Tue closed, Wed open", _i(date(2026, 12, 8)) == "closed_today" and _i(date(2026, 12, 9)) == "open", (_i(date(2026, 12, 8)), _i(date(2026, 12, 9))))
W = live("مدارس استان اصفهان از دوشنبه تا پایان هفته غیرحضوری شد", "2026-12-06 20:53")
check("'until end of week' = Monday..Wednesday (no Thursday), shown as closed all week",
      W and W[0].dates == ["2026-12-07", "2026-12-08", "2026-12-09"] and X.build_day(W, date(2026, 12, 7))["isfahan"]["status"] == "closed_week"
      and X.build_day(W, date(2026, 12, 9))["isfahan"]["status"] == "closed_today", W)

HEDGE = live("بر اساس اطلاعات منتشر شده تا به این لحظه استان های همدان، زنجان، کرمان، فارس و کرمانشاه کلیه مدارس و دانشگاه ها یا برخی از مدارس خود را به دلیل شیوع بیماری آنفلوانزا در روز دوشنبه یا تا پایان هفته غیرحضوری کرده اند .", "2026-12-06 20:53")
check("hedged roundup ('all OR SOME schools, Monday OR until end of week') counts for nobody", HEDGE == [], HEDGE)
_b = X.build_day(B, date(2026, 12, 8))["kerman"]["counties"]
check("a city-only closure keeps its own source per county", len(_b) == 1 and list(_b.values())[0]["sources"] and "بم" in list(_b.values())[0]["sources"][0]["text"], _b)

print("\n== nationwide holiday (post 35199, 8 Dec)")
NAT = live("چهارشنبه ۱۸ آذر در سراسر کشور تعطیل شد.", "2026-12-08 11:20")
_n = X.build_day(NAT, date(2026, 12, 9))
check("'Wednesday 18 Azar closed across the country' -> every province closed on Wednesday",
      all(v["status"] == "closed_today" for v in _n.values()) and X.looks_national("چهارشنبه ۱۸ آذر در سراسر کشور تعطیل شد."), {k: v["status"] for k, v in _n.items() if v["status"] != "closed_today"})
check("... and not on Tuesday", all(v["status"] == "open" for v in X.build_day(NAT, date(2026, 12, 8)).values()))
NAT2 = live("به گفته سخنگوی دولت، به دلیل شیوع آنفلوآنزا و صرفه جویی در مصرف سوخت، چهارشنبه ۱۸ آذر در سراسر کشور تعطیل است. بانک ها و مراکز خدماتی دایر خواهند بود", "2026-12-08 11:20")
check("holiday post with 'banks stay open' sentence still closes all provinces", sum(e.polarity == "closed" for e in NAT2) == 31 and not any(e.polarity == "open" for e in NAT2), len(NAT2))
check("'schools are NOT closed nationwide' is not a closure", live("مدارس در سراسر کشور تعطیل نیست", "2026-12-08 11:20") == [])
check("ordinary single-province post is not national", not X.looks_national("مدارس گلستان فردا غیرحضوری شد"))

print("\n== Markazi posts that looked like nationwide closures (8 Dec)")
for name, txt, tt in [
    ("'no more blanket closures' statement", "🔴🔴🔴 پیرحسینلو مدیرکل آموزش و پرورش استان مرکزی: از این تاریخ به بعد دیگر تعطیلی سراسری مدارس کل استان مرکزی را نخواهیم داشت و تعطیلی ها(غیرحضوری شدن) فقط به صورت نقطه ای و منطقه ای خواهد بود", "2026-12-07 21:33"),
    ("sarcastic 'circular on NOT closing nationwide'", "🔴🔴🔴 طنز تلخ: گویا بخشنامه عدم تعطیلی سراسری مدارس استان ها بدلیل آنفولانزا فقط به دست مسئولان استان مرکزی و چند استان دیگر رسیده است چرا که لحظاتی پیش کل مدارس پایتخت ایران و همچنین تمام شهرستان های استان تهران هم مانند اکثر نقاط کشور غیرحضوری شدند", "2026-12-07 22:39")]:
    check(name + " creates no closures", not any(e.polarity == "closed" for e in live(txt, tt)), len(live(txt, tt)))
M = live("🔴🔴🔴 فوری/ سخنگوی دولت: فردا مدارس سراسر کشور به صورت مجازی برگزار می شود", "2026-12-08 10:49")
check("'tomorrow schools nationwide online' (posted 10:49) -> Wednesday, not Tuesday",
      len(M) == 31 and all(e.dates == ["2026-12-09"] for e in M), M[:1])
check("undated 'closed nationwide' chatter is ignored", live("مدارس در سراسر کشور غیرحضوری شد", "2026-12-08 09:00") == [])

print("\n== Lamerd / Mehr / Jahrom post (34943)")
LJ = live("🔴مدارس شهرستان لامرد و مهر استان فارس تا پایان هفته مجازی شد و مدارس ابتدایی جهرم فردا غیرحضوری و مدارس متوسطه اول و دوم حضوری شد.", "2026-12-06 18:11")
_c = lambda d: X.build_day(LJ, d)["fars"]["counties"]
tue = _c(date(2026, 12, 8))
check("Lamerd AND Mehr closed (all grades) on Tuesday", tue.get("fars:lamerd", {}).get("status") == "closed_week" and tue.get("fars:mehr", {}).get("status") == "closed_week", tue)
check("Jahrom: primary only, tomorrow (Monday) only", _c(date(2026, 12, 7)).get("fars:jahrom", {}).get("status") == "partial" and "fars:jahrom" not in tue, _c(date(2026, 12, 7)))
check("'secondary in person' clause does not make Fars province-wide open", X.build_day(LJ, date(2026, 12, 7))["fars"]["status"] == "partial")

print("\n== wrong reasons found in the 9 Dec file")
for name, txt in [
    ("sports venues closed 3 days", "🔴 اماکن ورزشی سراسر کشور به مدت سه روز تعطیل است"),
    ("plate-change centers stay open", "با وجود تعطیلی سراسری کشور در روز چهارشنبه مراکز تعویض پلاک فعال هستند"),
    ("Azad university online", "کلاس های دانشگاه آزاد سراسر کشور فردا چهارشنبه مجازی برگزار می شود"),
    ("hashtag header", "#تعطیلی #مدارس #سمنان"),
    ("online-class timetable (Semnan)", "سمنان آفیشال | صفحه اطلاع رسانی 🔴 زمان بندی جدید کلاس های غیرحضوری در شاد اعلام شد / سه‌شنبه و چهارشنبه بر اساس دوره تحصیلی"),
    ("exam not online except in war (general)", "✅ #اطلاعیه_فوری ✅ آزمون های نوبت اول مدارس غیرحضوری نمی شود، جز در شرایط جنگی! خوزستان"),
    ("advert footer", "آخرین اخبار تعطیلی مدارس، دانشگاه ها وادارات خوزستان را از اینجا دنبال کنید @KhozOnline")]:
    r = live(txt, "2026-12-08 11:20")
    check(name + " creates no closures", not any(e.polarity == "closed" for e in r), len(r))

print("\n== bugs from the 10 Dec file")
_e = live("امروز چهارشنبه هم بعلت هم آنفولانزا هم ناترازی سوخت و انرژی سراسر کشور تعطیل شده و شنبه هم ممکنه که تعطیل بشه.", "2026-12-09 09:37")
check("'... and Saturday MAYBE too': the maybe-day is not counted", _e and all(e.dates == {"2026-12-09"} or set(e.dates) == {"2026-12-09"} for e in _e), sorted(_e[0].dates) if _e else None)
_e = live("🚨مدارس خوزستان تا پایان هفته غیرحضوری شد ✅شورای سلامت استان خوزستان از غیرحضوری شدن فعالیت آموزشی مدارس در تمامی مقاطع تحصیلی تا روز پنجشنبه 19 آذرماه خبر داد.", "2026-12-06 11:58")
check("'until Thursday 19 Azar' runs from the post day to that Thursday, never into next week",
      _e and max(_e[0].dates) == "2026-12-10" and min(_e[0].dates) == "2026-12-06", sorted(_e[0].dates) if _e else None)
_e = live("با توجه به افزایش موارد ابتلا به بیماری آنفلوانزا در استان البرز، شرایط ناترازی انرژی و ضرورت مدیریت و بهینه سازی مصرف انرژی، کلیه کلاس های آموزشی پردیس کرج در روزهای شنبه و یکشنبه، 21 و 22 آذرماه ، به صورت مجازی برگزار خواهد شد.", "2026-12-09 13:50")
check("university campus (Pardis of Karaj) is not a school closure (not Alborz, not Tehran's Pardis)", not _e, len(_e))
_e = live("تاکنون استان های سمنان و خراسان شمالی با توجه به سرمای هوا، مدیریت مصرف انرژی و شیوع آنفلوآنزا، مدارس و دانشگاه ها را تا پایان آذر تعطیل کرده اند./ فارس ✅ عصرمرکزی، اولین کانال و پرمخاطب ترین رسانه مجازی اراک و استان مرکزی", "2026-12-09 16:14")
check("a channel's own signature ('Markazi's most-followed channel') is not a place", not any(e.province == "markazi" for e in _e), {e.province for e in _e})

_e = live("با توجه به افزایش موارد ابتلا به بیماری آنفلوانزا و به منظور پیشگیری از گسترش بیماری و قطع زنجیره انتقال ویروس، فعالیت تمامی کودکستان ها، پیش دبستانی ها و مدارس استان قزوین در کلیه مقاطع تحصیلی ، در روزهای سهشنبه و چهارشنبه و #پنج_شنبه ، 17 و 18 و 19 آذرماه 1405، در هر دو نوبت صبح و عصر، به صورت غیرحضوری برگزار خواهد شد.", "2026-12-06 12:00")
check("Qazvin: Tue, Wed and '#Thu' 17/18/19 Azar stay those three days (not Saturday)", _e and sorted(_e[0].dates) == ["2026-12-08", "2026-12-09", "2026-12-10"], sorted(_e[0].dates) if _e else None)
_e = live("✅ مدارس و دانشگاه های خراسان شمالی تا پایان آذر مجازی شد ✅ استانداری خراسان شمالی: برای کمک به قطع زنجیرهٔ انتقال آنفلوآنزا و مدیریت مصرف انرژی، فعالیت مدارس و مراکز آموزش عالی استان از 21 آذرماه تا پایان ماه به صورت مجازی برگزار می شود.", "2026-12-09 14:14")
_ds = sorted(_e[0].dates) if _e else []
check("North Khorasan: 'from 21 Azar until the end of the month' = 21..30 Azar (12..21 Dec)", _ds and _ds[0] == "2026-12-12" and _ds[-1] == "2026-12-21", _ds)

if fails:
    print(f"\n{fails} check(s) FAILED")
    sys.exit(1)
print("\nall checks passed")

def _n(txt,tm="2026-12-09 14:00"): return live(txt,tm)
check("delegation to governors is not a closure", not _n("با توجه به شرایط خاص هر استان از جمله شیوع آنفلوآنزا و ضرورت مدیریت مصرف انرژی در سراسر کشور، اختیار تصمیم گیری درباره تعطیلی ادارات و مدارس و دانشگاه ها بر عهده استانداری ها قرار گرفته است."))
check("poll question is not a closure", not _n("✅ بزرگترین نظرسنجی استان خوزستان ✅ آیا با تعطیلی سراسری مدارس و دانشگاه های خوزستان تا پایان آذر ماه موافق هستید؟"))
check("awaiting final approval is not a closure", not _n("🔴لرستان | غیرحضوری شدن مدارس و دانشگاه ها تا پایان آذرماه در انتظار تأیید نهایی!"))
check("heating instruction is not a closure", not _n("مدیران مدارس استان یزد، ضروری است در روزهایی که فعالیت های آموزشی به صورت مجازی برگزار می شود، کلیه سیستم های گرمایشی مدارس خاموش باشند."))
_e=_n("🔴فوووووری خراسان شمالی | فعالیت مدارس و مراکز آموزش عالی خراسان شمالی تا پایان آذرماه مجازی شد","2026-12-09 13:18")
check("until end of 'Azarmah' spans to 30 Azar", _e and str(max(_e[0].dates))=="2026-12-21", [sorted(e.dates) for e in _e])

_a=X.build_day(live("بر اساس اعلام مسئولان، فعالیت مدارس شهرستان اسدآباد در استان همدان تا پایان آذرماه به صورت غیرحضوری برگزار خواهد شد.","2026-12-10 10:00"), date(2026,12,12))
check("Asadabad (no space) is mapped to its county", _a["hamadan"].get("counties",{}).get("hamadan:asadabad",{}).get("status","open")!="open", _a["hamadan"].get("counties"))

_k=live("🔴 فوری کهگیلویه و بویراحمد | مدارس و دانشگاه های استان تا هفته آینده غیرحضوری شدند!","2026-12-10 13:28")
check("'until next week' on a Thursday evening = next Sat..Wed, never Friday", _k and [str(x) for x in sorted(_k[0].dates)]==["2026-12-12","2026-12-13","2026-12-14","2026-12-15","2026-12-16"], [e.dates for e in _k])
_u=live("مدارس استان یزد غیرحضوری شد","2026-12-10 13:28")
check("undated post on Thursday evening is not assigned to Friday", _u and "2026-12-11" not in _u[0].dates, [e.dates for e in _u])

_al=live("آموزش حضوری در البرز تا پایان آذر ماه تعطیل ست استانداری البرز با صدور اطلاعیه ای از تعطیلی تمامی مقاطع تحصیلی و مراکز آموزشی پیش دبستانی، مهدهای کودک، دبستان ها و مدارس متوسطه اول و دوم و مراکز دانشگاهی خبر داد","2026-12-10 18:40")
check("'in-person education closed' + all grades listed = level all", _al and all(e.level=="all" and e.polarity=="closed" for e in _al), [(e.level,e.polarity) for e in _al])

check("'اذر' without madda is read as Azar", X.norm("تا پایان اذرماه")=="تا پایان آذرماه" and X.norm("از 21 اذر").endswith("آذر"))

_x=live("🔴کل مدارس و دانشگاه های کشور تا آخر آذرماه غیرحضوری شدن، بجز","2026-12-10 23:00")
check("nationwide 'except' with the list cut off is ignored", not _x, len(_x))

_L=live("""#فوری | مدارس و دانشگاه‌های اکثر استان‌های کشور تا پایان آذرماه غیرحضوری شد؛ به‌جز استان‌های زیر:

🔹 خراسان رضوی
🔹 زنجان (فعلاً فقط هفته آینده)
🔹 قم
🔹 هرمزگان( تا دوشنبه)
🔹 این فهرست با اعلام تصمیمات جدید استان‌ها به‌روزرسانی خواهد شد.""","2026-12-10 23:20")
_P={e.province for e in _L if e.polarity=="closed" and e.level=="all"}
check("'all except the provinces below' reads the bullet list", not ({"razavi-khorasan","qom"}&_P) and len(_P)>=25, (len(_P), sorted(_P)[:5]))

for _t in ["#پیام_شما مدارس استان البرز فردا غیرحضوری شد","مدارس استان البرز فردا غیرحضوری شد\n#پیام_مخاطبین","#ارسالی مدارس استان البرز فردا تعطیل است"]:
    check("reader-submitted post is ignored: "+_t[:18], not live(_t,"2026-12-10 20:00"))
check("normal post still works", live("مدارس استان البرز فردا غیرحضوری شد","2026-12-10 20:00"))

_h=live("🔴فوری مدارس هرمزگان به مدت سه روز غیرحضوری شد","2026-12-10 19:40")
check("'for three days' = three school days from the next working day", _h and [str(x) for x in sorted(_h[0].dates)]==["2026-12-12","2026-12-13","2026-12-14"], [e.dates for e in _h])
_r=live("💢 آخرین وضعیت غیرحضوری شدن مدارس| 30 استان تا این لحظه ✅ غیرحضوری سه روز اول هفته: هرمزگان ✅ غیرحضوری تا پایان هفته: گلستان، زنجان ✅ غیرحضوری تا پایان آذرماه: تهران، قم","2026-12-10 19:29")
_hz=[e for e in _r if e.province=="hormozgan"]
check("roundup: 'first three days of the week' does not inherit the end-of-month dates", _hz and [str(x) for x in sorted(_hz[0].dates)]==["2026-12-12","2026-12-13","2026-12-14"], [e.dates for e in _hz])

check("student dormitories nationwide are not a school closure", not live("🔴دستور وزارت کشور : تمامی خوابگاه های دانشجویی سراسر کشور باید تا 30 آذر بطور کامل تعطیل باشه.","2026-12-11 00:32"))

T = """#اطلاعیه | *جزئیات فعالیت مدارس جزیره کیش از ۲۱ تا ۲۳ آذرماه*

💠 با موافقت استاندار هرمزگان و به‌منظور پیشگیری از گسترش بیماری‌های تنفسی، نحوه فعالیت مدارس جزیره کیش از شنبه ۲۱ تا دوشنبه ۲۳ آذرماه به شرح زیر است:

▫️ مدارس ابتدایی، متوسطه اول: فعالیت در نوبت‌های صبح و عصر به‌صورت غیرحضوری خواهد بود و آموزش از طریق شبکه شاد پیگیری می‌شود.

▫️ مدارس متوسطه دوم نظری و هنرستان‌ها: طبق برنامه و به‌صورت حضوری خواهد بود. این تصمیم با توجه به اهمیت و حساسیت امتحانات نهایی، ضرورت حفظ کیفیت آموزشی و جلوگیری از ایجاد خلل در روند آموزش و آمادگی تحصیلی دانش‌آموزان اتخاذ شده است."""
_kv=X.build_day(live(T,"2026-12-10 20:00"), date(2026,12,12))["hormozgan"]
_kc={k:v["status"] for k,v in _kv.get("counties",{}).items() if v["status"]!="open"}
check("Kish bullet post: only Kish is partly closed, not Hormozgan", _kv["status"]=="partial" and _kc=={"hormozgan:kish":"partial"}, (_kv["status"],_kc))

_ev=live(T,"2026-12-10 21:37")+live("مدارس و دانشگاه های هرمزگان تا 24 آذرماه غیرحضوری شد","2026-12-10 21:50")
_kv=X.build_day(_ev, date(2026,12,13))["hormozgan"]
check("later province-wide post does not erase Kish's grade-specific decision", _kv["counties"]["hormozgan:kish"]["status"]=="partial" and _kv["counties"]["hormozgan:bandar-e-abbas"]["status"]!="open", _kv["counties"]["hormozgan:kish"]["status"])

for _t in ["#پیامهای_دریافتی سلام چرا مدارس را تعطیل می‌کنند","#حرف_مردم مدارس استان گلستان غیرحضوری شود","فوری کهگیلویه و بویراحمد/ مدارس فعلا تعطیل نشدند","احتمال تعطیلی مدارس قم تا پایان هفته","هنوز تصمیم نهایی درباره تعطیلی مدارس خراسان رضوی گرفته نشده است"]:
    check("not a closure: "+_t[:22], not [e for e in live(_t,"2026-12-10 20:00") if e.polarity=="closed"])

_rz=live("🔴 فوری خراسان رضوی پنجشنبه تعطیل شد\n\nکلیه کلاس‌های آموزشی، فوق‌برنامه و تقویتی مدارس استان خراسان رضوی در روز پنجشنبه ۱۹ آذرماه تعطیل بوده و در صورت ضرورت، به‌صورت غیرحضوری برگزار خواهد شد.","2026-12-09 13:52")
check("Razavi Khorasan: all classes of schools closed on Thursday 19 Azar", _rz and [str(x) for x in _rz[0].dates]==["2026-12-10"], [e.dates for e in _rz])

_sp=live("🔴#فوری قزوین تکمیلی آموزش و پرورش قزوین | به اطلاع اولیای گرامی می‌رساند؛ با توجه به درخواست‌های مکرر خانواده‌ها، فعالیت مدارس استثنایی استان قزوین به‌صورت حضوری خواهد بود.","2026-12-06 13:51")
check("special schools in person: no effect on the province", not _sp, [(e.polarity,e.level) for e in _sp])
_sc=live("مدارس استثنایی استان قزوین فردا غیرحضوری شد","2026-12-06 13:51")
check("special schools closed = partial closure of kind 'special'", _sc and _sc[0].level=="special" and _sc[0].polarity=="closed", [(e.polarity,e.level) for e in _sc])