"""История подборов пресетов по отпечатку сети.

Отпечаток сети (OUI шлюза + подсеть + DNS + MTU) стабильнее имени Wi-Fi.
Для каждого отпечатка храним последний результат и короткий тренд по каждому
пресету: успешные кандидаты проверяются раньше, явно мёртвые — позже.
"""
from __future__ import annotations

import time
from typing import Any

#: Сколько помним неудачный результат, прежде чем снова считать пресет
#: «неизвестным» (сеть/провайдер могли измениться).
RANK_TTL = 7 * 24 * 3600
TREND_LIMIT = 10


def _stats(config) -> dict[str, Any]:
    value = getattr(config, "scan_stats", None)
    if not isinstance(value, dict):
        value = {}
        try:
            config.scan_stats = value
        except Exception:  # noqa: BLE001,S110 - чужой объект только для чтения
            pass
    return value


def bucket(config, fingerprint: str) -> dict[str, Any]:
    if not fingerprint:
        return {}
    stats = _stats(config)
    value = stats.get(fingerprint)
    if not isinstance(value, dict):
        return {}
    return value


def _entry(config, fingerprint: str, preset: str) -> dict[str, Any]:
    data = bucket(config, fingerprint)
    value = data.get(preset)
    if isinstance(value, dict):
        return value
    lowered = preset.lower()
    for name, item in data.items():
        if str(name).lower() == lowered and isinstance(item, dict):
            return item
    return {}


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def record(config, fingerprint: str, preset: str, *, ok: int, total: int,
           score: float, stability: float = 0.0, runs: int = 0,
           mbps: float = 0.0, error: str = "") -> dict[str, Any]:
    """Запомнить результат одного пресета для отпечатка сети."""
    if not fingerprint or not preset:
        return {}
    stats = _stats(config)
    data = stats.get(fingerprint)
    if not isinstance(data, dict):
        data = {}
        stats[fingerprint] = data
    old = data.get(preset)
    old = old if isinstance(old, dict) else {}
    ratios = [float(item) for item in (old.get("ratio_trend") or [])
              if isinstance(item, (int, float))]
    scores = [float(item) for item in (old.get("trend") or [])
              if isinstance(item, (int, float))]
    ratio = (float(ok) / float(total)) if total else 0.0
    ratios.append(round(ratio, 4))
    scores.append(round(float(score), 2))
    entry = {
        "at": time.time(),
        "ok": int(ok),
        "total": int(total),
        "ratio": round(ratio, 4),
        "score": float(score),
        "stability": float(stability),
        "runs": int(runs),
        "mbps": float(mbps),
        "error": str(error or ""),
        "trend": scores[-TREND_LIMIT:],
        "ratio_trend": ratios[-TREND_LIMIT:],
    }
    data[preset] = entry
    # Не даём истории разрастаться бесконечно: храним не больше 200 записей
    # на один отпечаток, удаляя самые старые.
    if len(data) > 200:
        ordered = sorted(data.items(), key=lambda pair: _number(
            pair[1].get("at") if isinstance(pair[1], dict) else 0))
        for name, _item in ordered[: len(data) - 200]:
            data.pop(name, None)
    return entry


def _category(entry: dict[str, Any], now: float) -> tuple[int, float]:
    """(категория, -score): 0 — рабочий, 1 — неизвестный, 2 — мёртвый."""
    if not entry:
        return 1, 0.0
    age = now - _number(entry.get("at"))
    if age > RANK_TTL:
        return 1, 0.0
    runs = int(_number(entry.get("runs")))
    ok = int(_number(entry.get("ok")))
    ratio = _number(entry.get("ratio"))
    score = _number(entry.get("score"))
    if ratio > 0 or ok > 0 or score > 0:
        return 0, -score
    if runs > 0 or entry.get("error"):
        return 2, 0.0
    return 1, 0.0


def order_candidates(candidates: list[str], config, fingerprint: str,
                     now: float | None = None) -> list[str]:
    """Ранжировать кандидатов по истории отпечатка.

    Первый кандидат (текущий пресет) остаётся первым; остальные сортируются:
    ранее успешные (по убыванию счёта) → неизвестные → явно мёртвые.
    """
    if not fingerprint or len(candidates) < 2:
        return candidates
    data = bucket(config, fingerprint)
    if not data:
        return candidates
    now = time.time() if now is None else now
    lowered = {str(name).lower(): item for name, item in data.items()
               if isinstance(item, dict)}
    head, rest = candidates[:1], candidates[1:]

    def key(pair: tuple[int, str]) -> tuple[int, float, int]:
        index, name = pair
        entry = lowered.get(name.lower(), {})
        category, negative = _category(entry, now)
        return category, negative, index

    ordered = [name for _index, name in sorted(enumerate(rest), key=key)]
    return head + ordered


def trend(config, fingerprint: str, preset: str) -> dict[str, Any]:
    """Текущий тренд пресета: значения счёта/доли успеха и признак деградации."""
    entry = _entry(config, fingerprint, preset)
    ratios = [float(item) for item in (entry.get("ratio_trend") or [])
              if isinstance(item, (int, float))]
    scores = [float(item) for item in (entry.get("trend") or [])
              if isinstance(item, (int, float))]
    degraded = bool(
        len(ratios) >= 2 and ratios[-2] > 0 and ratios[-1] < ratios[-2] * 0.8
    )
    return {
        "ratios": ratios,
        "scores": scores,
        "current": ratios[-1] if ratios else 0.0,
        "previous": ratios[-2] if len(ratios) >= 2 else None,
        "degraded": degraded,
    }


def trend_text(trend_data: dict[str, Any]) -> str:
    ratios = trend_data.get("ratios") or []
    if len(ratios) < 2:
        return ""
    shown = " → ".join(f"{round(float(value) * 100)}%" for value in ratios[-4:])
    suffix = " · деградация" if trend_data.get("degraded") else ""
    return "тренд: " + shown + suffix
