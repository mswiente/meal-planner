# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

A German-language Streamlit app for scheduling a Kindergarten's parent cooking roster ("Kochplan"). Parents/children take turns preparing lunch for the group on a rotating basis; the app assigns duty days fairly, tracks history across published planning periods, and exports a PDF.

## Commands

```bash
uv sync                    # install dependencies (Python >=3.13, see pyproject.toml)
uv run streamlit run app.py   # run the app (opens in browser)
```

There are no tests, linter, or type-checker configured in this repo. `main.py` is an unused `uv init` stub — the real application entry point is `app.py`.

## Architecture

- `app.py` — the entire Streamlit UI: sidebar config forms (Schließzeiten/closures, Gerichte/meals per weekday, Kinder/children management, PDF logo) and the main area (plan generation, manual editing, statistics, publish/discard, history tab). All UI state lives in `st.session_state` (`config`, `plan`, `plan_zustand`, `plaene`, `detail_plan_id`).
- `planer.py` — pure scheduling logic, no I/O. `generiere_plan()` walks each weekday in the date range and assigns the child with the lowest weighted usage count (`einsaetze / gewicht`, where board members/"Vorstand" get weight 0.5, i.e. scheduled half as often). `validiere_plan()` produces warnings for constraint violations (e.g. assigned on a disallowed weekday, siblings in the same week).
- `daten.py` — JSON persistence to `daten/config.json` (settings/meals/children) and `daten/plaene.json` (published plans, each a list of day entries). `gesamteinsaetze()` sums historical usage counts across all published plans — this feeds back into `generiere_plan()` as the carry-over counter for fairness across planning periods.
- `pdf_export.py` — builds the exportable PDF (ReportLab, landscape A4) with the same week-grid layout as the on-screen plan (`render_plan_html` in `app.py`). `erstelle_namensliste_pdf()` builds the second export, an alphabetical list of children with their cooking dates (portrait A4).

### Plan lifecycle

A generated plan is a draft ("Entwurf") held only in `st.session_state.plan` until explicitly published ("Publizieren"), at which point it's appended to `daten/plaene.json` and becomes part of the historical carry-over counters. While a draft exists, generating a new plan is disabled (must publish or discard first). Only published plans count toward history/statistics; the current draft's counts are shown separately and combined for display.

### Data model deviates from `spec.md`

`spec.md` describes a separate `Elternteil`/parent entity distinct from `Kind`/child (parents linked to children, parents scheduled for duty). The actual implementation (see commit `582927d "Remove parents, plan directly with children"`) merged these: `Kind` entries in `config["kinder"]` carry `ist_vorstand`, `erlaubte_wochentage`, and `sperrzeiten` directly, and children (not parents) are assigned cooking duty. Trust the code over `spec.md` for current behavior; `spec.md` reflects the original design intent, not the shipped data model.

### Siblings ("Geschwister")

`kind["geschwister"]` lists sibling names. The relation is symmetric and covers the whole group, so always change it through `setze_geschwister()` in `planer.py`, which updates every affected child. Siblings are not auto-assigned in the same ISO week unless nobody else is available that day: the rule is broken rather than leaving the day empty, and `validiere_plan()` reports it. `generiere_plan()` and `validiere_plan()` take the published entries as well, because a plan can start in the middle of a week that the previous plan already covers.

### Closures ("Schließzeiten")

Holidays and closure periods are unified into a single `schliesszeiten` list on `config["einstellungen"]`, each a `{name, von, bis, automatisch}` date range. Holidays can be bulk-generated per Bundesland via the `holidays` package (English names mapped to German via `FEIERTAG_DE` in `app.py`); manual closures (e.g. Sommerferien) are added the same way with `automatisch: False`. Days falling in a closure are skipped for assignment but still rendered in the plan/PDF grid.

### Persistence

The whole `daten/` directory is gitignored: it holds local/instance-specific state, and the published plans contain children's names, which must not end up in the public repository.
