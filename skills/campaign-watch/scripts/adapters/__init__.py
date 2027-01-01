"""Source registry. Each entry is a module (or namespace) with NAME, NEEDS, COMPLETE,
REPLAYABLE, SUMMARY and fetch(cfg, since, until); see SKILL.md, "Adding a source"."""
from . import edms, ldeq_ai, itep, sbc, led, parish_agendas, miso, issuers, ocm, ocm_status, titlev, legislature, negotiations, lpsc, lpsc_new, corps

ALL = [edms, titlev, ldeq_ai, itep, sbc, parish_agendas, ocm, ocm_status, corps, miso, lpsc, lpsc_new, legislature, negotiations] + list(issuers.SOURCES) + list(led.SOURCES)
BY_NAME = {m.NAME: m for m in ALL}


def active(cfg, only=None):
    """Sources this watch runs: those named in cfg["sources"] (or all), whose inputs are present."""
    chosen = only or cfg.get("sources") or [m.NAME for m in ALL]
    out = []
    for name in chosen:
        m = BY_NAME.get(name)
        if m is None:
            raise SystemExit("Unknown source %r. Known: %s" % (name, ", ".join(BY_NAME)))
        if not m.NEEDS or any(cfg.get(k) for k in m.NEEDS):
            out.append(m)
    return out
