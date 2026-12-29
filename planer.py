from datetime import date, timedelta
from typing import Any

from daten import schliesszeit_daten

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]


def _gewicht(kind: dict[str, Any]) -> float:
    return 0.5 if kind.get("ist_vorstand", False) else 1.0


def setze_geschwister(
    kinder: list[dict[str, Any]], name: str, auswahl: list[str]
) -> None:
    """Setzt die Geschwister eines Kindes und gleicht alle betroffenen Kinder ab.

    Geschwister gelten immer gegenseitig und für die ganze Gruppe: Wer neu
    dazukommt, bringt die eigenen Geschwister mit; wer abgewählt wird, verlässt
    die Gruppe von `name`.
    """
    bisher = {k["name"]: set(k.get("geschwister", [])) for k in kinder}
    gruppe = {name, *auswahl}
    for neu in set(auswahl) - bisher[name]:
        gruppe |= bisher[neu]
    for kind in kinder:
        if kind["name"] in gruppe:
            geschwister = gruppe - {kind["name"]}
        else:
            geschwister = bisher[kind["name"]] - gruppe
        kind["geschwister"] = [k["name"] for k in kinder if k["name"] in geschwister]


def _woche(datum_iso: str) -> tuple[int, int]:
    return date.fromisoformat(datum_iso).isocalendar()[:2]


def _kinder_pro_woche(
    eintraege: list[dict[str, Any]],
) -> dict[tuple[int, int], set[str]]:
    wochen: dict[tuple[int, int], set[str]] = {}
    for eintrag in eintraege:
        if eintrag.get("kind") and not eintrag.get("schliesszeit_name"):
            wochen.setdefault(_woche(eintrag["datum"]), set()).add(eintrag["kind"])
    return wochen


def generiere_plan(
    config: dict[str, Any],
    historie: dict[str, int],
    startdatum: date,
    enddatum: date,
    fruehere_eintraege: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Erstellt einen Plan-Entwurf.

    `fruehere_eintraege` sind die Einträge publizierter Pläne. Sie werden für die
    Geschwister-Regel gebraucht, wenn ein Plan mitten in einer Woche beginnt.
    """
    schliesszeiten = schliesszeit_daten(config)
    gerichte: dict[str, str] = config["gerichte"]
    kinder: list[dict[str, Any]] = config["kinder"]

    zaehler: dict[str, float] = {
        k["name"]: historie.get(k["name"], 0) / _gewicht(k) for k in kinder
    }

    eingeplant = _kinder_pro_woche(fruehere_eintraege or [])

    plan: list[dict[str, Any]] = []
    aktuelles_datum = startdatum

    while aktuelles_datum <= enddatum:
        wochentag = aktuelles_datum.weekday()
        if wochentag >= 5:
            aktuelles_datum += timedelta(days=1)
            continue

        sz_name = schliesszeiten.get(aktuelles_datum.isoformat())
        if sz_name is not None:
            plan.append({
                "datum": aktuelles_datum.isoformat(),
                "wochentag": wochentag,
                "wochentag_name": WOCHENTAGE[wochentag],
                "gericht": "",
                "kind": "",
                "schliesszeit_name": sz_name,
                "manuell_geaendert": False,
            })
            aktuelles_datum += timedelta(days=1)
            continue

        gericht = gerichte.get(str(wochentag), "")
        datum_iso = aktuelles_datum.isoformat()
        sperrzeiten_kinder = {
            k["name"]
            for k in kinder
            if _in_sperrzeiten(datum_iso, k.get("sperrzeiten", []))
        }
        diese_woche = eingeplant.setdefault(_woche(datum_iso), set())
        kandidaten = [
            k for k in kinder
            if _ist_verfuegbar(k, wochentag, sperrzeiten_kinder)
        ]
        # Lieber die Geschwister-Regel brechen als einen Tag leer lassen;
        # validiere_plan() weist auf solche Wochen hin.
        kandidaten = [
            k for k in kandidaten
            if diese_woche.isdisjoint(k.get("geschwister", []))
        ] or kandidaten

        if kandidaten:
            bestes = min(kandidaten, key=lambda k: zaehler.get(k["name"], 0.0))
            zaehler[bestes["name"]] = zaehler.get(bestes["name"], 0.0) + 1.0 / _gewicht(bestes)
            kind_name = bestes["name"]
            diese_woche.add(kind_name)
        else:
            kind_name = ""

        plan.append({
            "datum": aktuelles_datum.isoformat(),
            "wochentag": wochentag,
            "wochentag_name": WOCHENTAGE[wochentag],
            "gericht": gericht,
            "kind": kind_name,
            "schliesszeit_name": "",
            "manuell_geaendert": False,
        })
        aktuelles_datum += timedelta(days=1)

    return plan


def _in_sperrzeiten(datum_iso: str, sperrzeiten: list) -> bool:
    for sp in sperrzeiten:
        if isinstance(sp, dict):
            if sp["von"] <= datum_iso <= sp["bis"]:
                return True
        else:
            if sp == datum_iso:
                return True
    return False


def _ist_verfuegbar(
    kind: dict[str, Any],
    wochentag: int,
    sperrzeiten_kinder: set[str],
) -> bool:
    if kind["name"] in sperrzeiten_kinder:
        return False
    erlaubte = kind.get("erlaubte_wochentage", [])
    if erlaubte and wochentag not in erlaubte:
        return False
    return True


def berechne_einsaetze(plan: list[dict[str, Any]]) -> dict[str, int]:
    zaehler: dict[str, int] = {}
    for eintrag in plan:
        if eintrag.get("schliesszeit_name"):
            continue
        name = eintrag.get("kind", "")
        if name:
            zaehler[name] = zaehler.get(name, 0) + 1
    return zaehler


def validiere_plan(
    plan: list[dict[str, Any]],
    config: dict[str, Any],
    fruehere_eintraege: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    kinder_map = {k["name"]: k for k in config["kinder"]}
    eingeplant = _kinder_pro_woche((fruehere_eintraege or []) + plan)
    gemeldet: set[tuple[tuple[int, int], frozenset[str]]] = set()
    warnungen = []
    for eintrag in plan:
        if eintrag.get("schliesszeit_name"):
            continue
        name = eintrag.get("kind", "")
        if not name:
            warnungen.append({
                "datum": eintrag["datum"],
                "meldung": f"Kein Kind für {eintrag['wochentag_name']}, {eintrag['datum']} zugewiesen.",
            })
            continue
        kind = kinder_map.get(name)
        if not kind:
            continue
        erlaubte = kind.get("erlaubte_wochentage", [])
        if erlaubte and eintrag["wochentag"] not in erlaubte:
            warnungen.append({
                "datum": eintrag["datum"],
                "meldung": f"{name} ist am {eintrag['wochentag_name']} ({eintrag['datum']}) nicht verfügbar (erlaubte Tage: {[WOCHENTAGE[t] for t in erlaubte]}).",
            })
        woche = _woche(eintrag["datum"])
        gruppe = eingeplant[woche] & {name, *kind.get("geschwister", [])}
        if len(gruppe) > 1 and (woche, frozenset(gruppe)) not in gemeldet:
            gemeldet.add((woche, frozenset(gruppe)))
            warnungen.append({
                "datum": eintrag["datum"],
                "meldung": f"Geschwister in derselben Woche eingeplant (KW {woche[1]}): {', '.join(sorted(gruppe))}.",
            })
    return warnungen
