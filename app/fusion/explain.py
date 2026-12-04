"""Alert templates EN / বাংলা / Banglish (ARCHITECTURE.md §6.10; CONTEXT.md §8; TASKS.md A-20).

Built **only** from the assessment's own fields (``evidence``, ``pattern``, ``caveats``, ``next_step``,
``confidence``) plus the DMA name. Every number in an alert is a value that is present in
``evidence`` or on the assessment (the feed delay is added to ``evidence`` as ``feed_delay_min``
before the text is built). No LLM, no free text from reports.

Structure follows the brief's Bangla sample: place · report count · night-flow uplift · loss ·
pressure · feed caveat · confidence word · safe next step · "a human decides".
Wording is safe (brief §15): "suspected loss", "needs verification", "unusual pattern",
"review required"; never "confirmed leak", "theft", "illegal".
"""

from __future__ import annotations

from datetime import datetime

from app.contracts import FusedAssessment
from app.fusion.policy import STEP_ARTIFACT, STEP_LOSS, STEP_MONITOR, STEP_PRESSURE, STEP_REPORTS, STEP_SURGE
from app.obs.view import parse_ts

NF_MENTION_PCT = 5.0          # night-flow change worth a sentence
BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

LABEL = {"en": {"high": "high", "medium": "moderate", "low": "low"},
         "bn": {"high": "উচ্চ", "medium": "মাঝারি", "low": "নিম্ন"},
         "bl": {"high": "beshi", "medium": "majhari", "low": "kom"}}
SEVERITY = {"bn": {"low": "নিম্ন", "medium": "মাঝারি", "high": "উচ্চ"}}
SITE_TYPE = {"bn": {"clinic": "ক্লিনিক", "school": "স্কুল", "hospital": "হাসপাতাল"}}

STEPS = {
    STEP_LOSS: {
        "en": "Next safe step: send a field team with an acoustic leak detector to verify whether a pipe is leaking, "
              "before any excavation.",
        "bn": "পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো; "
              "খননের আগে যাচাই জরুরি।",
        "bl": "Porer safe step: acoustic leak detector diye pipe e leak ache kina jachai korte field team pathano; "
              "khonon er age jachai dorkar."},
    STEP_PRESSURE: {
        "en": "Next safe step: a pressure survey on site to verify the low pressure.",
        "bn": "পরবর্তী নিরাপদ পদক্ষেপ হলো মাঠে গিয়ে পানির চাপ কম কি না যাচাই করা।",
        "bl": "Porer safe step: site e giye pressure kom kina jachai kora (pressure survey)."},
    STEP_REPORTS: {
        "en": "Next safe step: verify the reports on site; meter and pressure signals are flat, so this needs "
              "verification before any crew is committed.",
        "bn": "পরবর্তী নিরাপদ পদক্ষেপ হলো মাঠে গিয়ে অভিযোগগুলো যাচাই করা; মিটার ও চাপের সংকেত স্বাভাবিক, তাই আগে যাচাই প্রয়োজন।",
        "bl": "Porer safe step: site e giye complaint gulo jachai kora; meter ar pressure signal normal, tai age jachai dorkar."},
    STEP_ARTIFACT: {
        "en": "Next step: meter audit / DMA review (desk check), not a field crew.",
        "bn": "পরবর্তী পদক্ষেপ: মিটার অডিট / DMA পর্যালোচনা (অফিসে যাচাই), মাঠে দল পাঠানোর দরকার নেই।",
        "bl": "Porer step: meter audit / DMA review (desk check), field team lagbe na."},
    STEP_SURGE: {
        "en": "Next step: DMA review of the demand surge; there is no loss signal.",
        "bn": "পরবর্তী পদক্ষেপ: চাহিদা বৃদ্ধির জন্য DMA পর্যালোচনা; ক্ষতির কোনো সংকেত নেই।",
        "bl": "Porer step: demand surge er jonno DMA review; loss er kono signal nei."},
    STEP_MONITOR: {
        "en": "No unusual pattern: keep monitoring.",
        "bn": "অস্বাভাবিক কিছু দেখা যাচ্ছে না; পর্যবেক্ষণ চালিয়ে যান।",
        "bl": "Asshavabik kichu dekha jacche na; monitoring cholte thakuk."},
}
STEP_OTHER = {"en": "Next step: needs verification on site.", "bn": "পরবর্তী পদক্ষেপ: মাঠে যাচাই প্রয়োজন।",
              "bl": "Porer step: site e jachai dorkar."}
HUMAN = {"en": "A human decides whether to send a crew.", "bn": "দল পাঠানো হবে কি না, সেই সিদ্ধান্ত মানুষ নেবেন।",
         "bl": "Team pathano hobe kina, sei siddhanto manush neben."}
REVIEW = {"en": "Review required.", "bn": "মানুষের পর্যালোচনা প্রয়োজন।", "bl": "Manush er review dorkar."}
FALLBACK = {"en": "Fallback ranking (intelligence layer unavailable): rule-based order only.",
            "bn": "বিকল্প র‍্যাঙ্কিং (বিশ্লেষণ ব্যবস্থা অনুপলব্ধ): শুধু নিয়মভিত্তিক ক্রম।",
            "bl": "Fallback ranking (intelligence layer bondho): shudhu rule-based order."}


def num(v) -> str:
    """The way a number is written in every alert (and in the traceability test)."""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _hhmm(ts: str) -> str:
    return ts[11:16]


def with_feed_delay(a: FusedAssessment, as_of: datetime) -> FusedAssessment:
    """Add ``feed_delay_min`` (as_of − last_live_at) to evidence when the pressure feed is stale/offline."""
    ev = a.evidence
    if ev.get("feed_status") in ("stale", "offline") and ev.get("last_live_at"):
        delay = round((as_of - parse_ts(ev["last_live_at"])).total_seconds() / 60)
        return a.model_copy(update={"evidence": {**ev, "feed_delay_min": delay}})
    return a


def _clauses(a: FusedAssessment, name: str, lang: str) -> list[str]:
    ev, d, pat = a.evidence, a.dma_id, set(a.pattern)
    out: list[str] = []
    en, bn = lang == "en", lang == "bn"
    if a.policy_version.startswith("fallback"):
        out.append(FALLBACK[lang])

    # reports
    uq, raw, w = ev.get("reports_unique") or 0, ev.get("reports_raw") or 0, ev.get("report_window_h")
    if uq:
        out.append(f"{num(uq)} distinct citizen reports ({num(raw)} received) in the last {num(w)} h from {name}." if en
                   else f"গত {num(w)} ঘণ্টায় {name} এলাকা থেকে {num(uq)}টি আলাদা নাগরিক অভিযোগ এসেছে (মোট {num(raw)}টি)।" if bn
                   else f"Last {num(w)} ghontay {name} theke {num(uq)}ta alada complaint esheche (mot {num(raw)}ta).")

    # night flow (role evidence, or the fallback's own % over the 7-row median)
    nf = ev.get("nf_uplift_pct", ev.get("fallback_nf_pct"))
    if isinstance(nf, (int, float)) and abs(nf) >= NF_MENTION_PCT:
        up = nf > 0
        mag = num(abs(nf))
        out.append(f"Night flow in {d} is {mag}% {'above' if up else 'below'} normal." if en
                   else f"{d} এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে {mag}% {'বেশি' if up else 'কম'}।" if bn
                   else f"{d} e raate panir flow normal er cheye {mag}% {'beshi' if up else 'kom'}.")

    # loss / billing / surge
    xl = ev.get("excess_loss_kl")
    if "apparent_loss_widening" in pat and isinstance(xl, (int, float)) and xl > 0:
        out.append(f"Suspected loss: about {num(xl)} kL above the baseline apparent loss." if en
                   else f"সন্দেহজনক ক্ষতি: স্বাভাবিকের চেয়ে প্রায় {num(xl)} কিলোলিটার বেশি।" if bn
                   else f"Suspected loss: baseline er cheye prai {num(xl)} kL beshi.")
    if "billing_artifact" in pat:
        out.append("The apparent-loss jump looks like a billing batch, an unusual pattern in the data, not physical loss."
                   if en else "আপাত ক্ষতির হঠাৎ বৃদ্ধি বিলিং ব্যাচের কারণে মনে হচ্ছে; এটি ডেটার অস্বাভাবিক ধরন, ভৌত ক্ষতি নয়।" if bn
                   else "Apparent loss er jump billing batch er karone mone hocche; eta data r unusual pattern, physical loss na.")
    if "demand_surge" in pat:
        out.append("Consumption rose with the inflow: a demand surge." if en
                   else "ব্যবহার ও সরবরাহ একসাথে বেড়েছে: চাহিদা হঠাৎ বৃদ্ধি।" if bn
                   else "Consumption ar inflow eksathe bereche: demand surge.")
    if "multi_cause" in pat:
        out.append("Demand surge and suspected physical loss at the same time; both need verification." if en
                   else "চাহিদা বৃদ্ধি ও সন্দেহজনক ভৌত ক্ষতি একসাথে; দুটোই যাচাই প্রয়োজন।" if bn
                   else "Demand surge ar suspected physical loss eksathe; duitai jachai dorkar.")

    # pressure event
    pe, sev, kpa = ev.get("pressure_event"), ev.get("pressure_severity"), ev.get("pressure_kpa")
    if pe and a.next_step != STEP_MONITOR:
        state = {"en": ("is ongoing", "has ended"), "bn": ("চলছে", "শেষ হয়েছে"), "bl": ("cholche", "shesh hoyeche")}[lang]
        st = state[0] if ev.get("pressure_open") else state[1]
        sv = SEVERITY.get(lang, {}).get(sev, sev)
        out.append(f"Low-pressure event {pe} ({sv}, {num(kpa)} kPa) {st}." if en
                   else f"কম চাপের ঘটনা {pe} ({sv}, {num(kpa)} kPa) {st}।" if bn
                   else f"Low pressure event {pe} ({sv}, {num(kpa)} kPa) {st}.")
        if ev.get("demand_discount") and ev.get("consumption_pct") is not None:
            c = num(ev["consumption_pct"])
            out.append(f"The low pressure may be demand-driven (consumption +{c}%)." if en
                       else f"কম চাপ চাহিদার কারণে হতে পারে (ব্যবহার +{c}%)।" if bn
                       else f"Pressure kom hote pare demand er karone (consumption +{c}%).")

    # feed caveat
    fs, sensor, live, delay = ev.get("feed_status"), ev.get("sensor_id"), ev.get("last_live_at"), ev.get("feed_delay_min")
    feed_issue = fs in ("stale", "offline") and live
    if feed_issue:
        t = _hhmm(live)
        if fs == "stale":
            out.append(f"Pressure sensor {sensor} data is {num(delay)} min late (last live {t} UTC)." if en
                       else f"পানির চাপ মাপার সেন্সর {sensor} থেকে তথ্য আসতে {num(delay)} মিনিট দেরি হচ্ছে (শেষ তথ্য {t} UTC)।" if bn
                       else f"Pressure sensor {sensor} theke data ashte {num(delay)} minute deri hocche (shesh data {t} UTC).")
        else:
            out.append(f"Pressure sensor {sensor} is offline for {num(delay)} min (last live {t} UTC)." if en
                       else f"চাপ মাপার সেন্সর {sensor} {num(delay)} মিনিট ধরে বন্ধ (শেষ তথ্য {t} UTC)।" if bn
                       else f"Pressure sensor {sensor} {num(delay)} minute dhore offline (shesh data {t} UTC).")

    # nearest critical site
    sites = ev.get("critical_sites_detail") or []
    if sites and a.next_step != STEP_MONITOR:
        s = min(sites, key=lambda x: x["distance_m"])
        ty = SITE_TYPE.get(lang, {}).get(s["type"], s["type"])
        out.append(f"Critical site nearby: {s['name']} ({ty}, {num(s['distance_m'])} m)." if en
                   else f"কাছেই গুরুত্বপূর্ণ স্থাপনা: {s['name']} ({ty}, {num(s['distance_m'])} মিটার)।" if bn
                   else f"Kache gurutto-purno sthapona: {s['name']} ({ty}, {num(s['distance_m'])} m).")

    # confidence + review
    lab = LABEL[lang][a.confidence_label]
    so = {"en": "So confidence", "bn": "তাই এই মূল্যায়নের ওপর আস্থা", "bl": "Tai ei assessment e astha"}
    plain = {"en": "Confidence", "bn": "এই মূল্যায়নের ওপর আস্থা", "bl": "Ei assessment e astha"}
    lead = (so if feed_issue else plain)[lang]
    c = num(round(a.confidence, 2))
    out.append(f"{lead} is {lab} ({c})." if en else f"{lead} {lab} ({c})।" if bn else f"{lead} {lab} ({c}).")
    if a.review_required:
        out.append(REVIEW[lang])

    out.append(STEPS.get(a.next_step, STEP_OTHER)[lang])
    if a.next_step != STEP_MONITOR:
        out.append(HUMAN[lang])
    return out


def alerts(a: FusedAssessment, name: str) -> dict[str, str | None]:
    """``{"alert_en", "alert_bn", "alert_banglish"}`` for one assessment (bn uses Bangla digits)."""
    head = {"en": f"{a.dma_id} ({name}):", "bn": f"{a.dma_id} ({name}):", "bl": f"{a.dma_id} ({name}):"}
    text = {lang: " ".join([head[lang], *_clauses(a, name, lang)]) for lang in ("en", "bn", "bl")}
    return {"alert_en": text["en"], "alert_bn": _bn_digits(text["bn"]), "alert_banglish": text["bl"]}


def _bn_digits(s: str) -> str:
    """Bangla digits for numbers, but ids (DMA-GUL-014, PE-4401, SNS-GUL-14A, UTC times stay readable)."""
    import re

    def conv(m: re.Match) -> str:
        return m.group(0).translate(BN_DIGITS)

    # only standalone numbers (not part of an id or a name like "Mirpur-10")
    return re.sub(r"(?<![A-Za-z0-9_\-.])\d+(?:\.\d+)?(?![A-Za-z0-9_\-])", conv, s)


def explain(a: FusedAssessment, name: str, as_of: datetime) -> FusedAssessment:
    """Feed delay into evidence, then fill the three alert fields."""
    a = with_feed_delay(a, as_of)
    return a.model_copy(update=alerts(a, name))
