#!/usr/bin/env python3
"""Genera _publications.md a partire da publications.bib.

Le voci vengono raggruppate per tipologia (il campo `type` dell'export Scopus)
e, dentro ogni gruppo, ordinate dall'anno piu' recente al piu' antico.
Il nome dell'autore del sito viene messo in grassetto.

Oltre all'export di Scopus viene letto publications-extra.bib, se esiste: sono
i lavori gia' pubblicati che Scopus non ha ancora indicizzato. Restano fuori da
publications.bib perche' quel file va sovrascritto a ogni export e perche' da
li' si calcolano le metriche, che devono continuare a coincidere con Scopus.
I doppioni si riconoscono dal DOI e vince la voce di Scopus, cosi' quando il
lavoro viene indicizzato non compare due volte nemmeno se ci si dimentica di
toglierlo dal file aggiuntivo.

Uso:  python3 tools/build_publications.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIB = ROOT / "publications.bib"
EXTRA = ROOT / "publications-extra.bib"
OUT = ROOT / "_publications.md"

# Nome da evidenziare, come cognome in minuscolo.
SELF = "castellazzi"

# Ordine e titoli delle sezioni; ogni valore di `type` finisce in un gruppo.
GROUPS = [
    # Scopus distingue `Article` da `Review`, ma una rassegna su rivista resta
    # un articolo su rivista: tenerla a parte creerebbe una sezione da una voce.
    ("Journal articles", {"article", "review"}),
    ("Conference papers", {"conference paper"}),
    ("Book chapters", {"book chapter"}),
    ("Editorials and letters", {"editorial", "letter"}),
]
FALLBACK = "Other publications"


def parse(text: str) -> list[dict]:
    entries = []
    for body in re.findall(r"@\w+\{[^,]+,(.*?)\n\}", text, re.S):
        fields = {}
        # Il ritorno a capo finale va reso opzionale: l'ultimo campo di una voce
        # (in un export Scopus e' `note`) non ne ha uno, e verrebbe perso.
        for name, value in re.findall(r"(\w+)\s*=\s*\{(.*?)\}\s*,?\s*(?:\n|$)", body, re.S):
            fields[name.lower()] = " ".join(value.split())
        if fields.get("title"):
            entries.append(fields)
    return entries


def strip_braces(s: str) -> str:
    return s.replace("{", "").replace("}", "")


def format_authors(raw: str) -> str:
    out = []
    for person in raw.split(" and "):
        person = strip_braces(person).strip()
        if "," in person:
            surname, given = person.split(",", 1)
            surname, given = surname.strip(), given.strip()
            initials = " ".join(
                f"{part[0]}." for part in re.split(r"[\s.]+", given) if part
            )
            name = f"{initials} {surname}".strip()
        else:
            surname, name = person, person
        if surname.lower() == SELF:
            name = f"**{name}**"
        out.append(name)
    if len(out) > 2:
        return ", ".join(out[:-1]) + ", and " + out[-1]
    if len(out) == 2:
        return " and ".join(out)
    return out[0] if out else ""


def format_pages(raw: str) -> str:
    raw = raw.replace("--", "–").replace(" – ", "–").replace(" - ", "–")
    return raw.strip()


def format_entry(e: dict) -> str:
    bits = [f"**{e.get('year', 'n.d.')}** · {format_authors(e.get('author', ''))}"]
    bits.append(f'"{strip_braces(e["title"]).rstrip(".")},"')
    venue = strip_braces(e.get("journal", ""))
    if venue:
        bits.append(f"*{venue}*")
    detail = []
    if e.get("volume"):
        detail.append(f"vol. {e['volume']}")
    if e.get("number"):
        detail.append(f"no. {e['number']}")
    if e.get("pages"):
        detail.append(f"pp. {format_pages(e['pages'])}")
    elif e.get("art_number"):
        detail.append(f"art. {e['art_number']}")
    line = " ".join(bits[:1]) + ", " + " ".join(bits[1:])
    if detail:
        line += ", " + ", ".join(detail)
    line += "."
    if e.get("doi"):
        line += f" [doi:{e['doi']}](https://doi.org/{e['doi']})"
    if e.get("_extra"):
        # Dice al lettore perche' questa voce non pesa sulla pagina Metrics.
        line += " <span class='pub-flag'>not yet in Scopus</span>"
    return line


def load() -> tuple[list[dict], int, int]:
    """Le voci di Scopus, piu' quelle aggiuntive il cui DOI non e' gia' presente."""
    entries = parse(BIB.read_text(encoding="utf-8"))
    known = {e["doi"].lower() for e in entries if e.get("doi")}

    extra, skipped = [], 0
    if EXTRA.exists():
        for e in parse(EXTRA.read_text(encoding="utf-8")):
            if e.get("doi", "").lower() in known:
                skipped += 1  # nel frattempo Scopus l'ha indicizzato
                continue
            e["_extra"] = "1"
            extra.append(e)
    return entries + extra, len(extra), skipped


def main() -> None:
    entries, added, skipped = load()
    buckets: dict[str, list[dict]] = {name: [] for name, _ in GROUPS}
    buckets[FALLBACK] = []
    for e in entries:
        kind = e.get("type", "").strip().lower()
        target = next((name for name, kinds in GROUPS if kind in kinds), FALLBACK)
        buckets[target].append(e)

    lines = ["<!-- Generato da tools/build_publications.py — non modificare a mano. -->", ""]
    total = 0
    for name in [n for n, _ in GROUPS] + [FALLBACK]:
        group = buckets[name]
        if not group:
            continue
        group.sort(key=lambda e: (e.get("year", "0"), e.get("title", "")), reverse=True)
        lines.append(f"## {name} <span class='pub-count'>{len(group)}</span>")
        lines.append("")
        for e in group:
            lines.append(f"- {format_entry(e)}")
        lines.append("")
        total += len(group)

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"{OUT.name}: {total} voci ({total - added} da Scopus, {added} da {EXTRA.name})")
    if skipped:
        print(f"  {skipped} voce/i di {EXTRA.name} gia' in Scopus: si possono togliere")
    for name in [n for n, _ in GROUPS] + [FALLBACK]:
        if buckets[name]:
            print(f"  {name}: {len(buckets[name])}")
    if total != len(entries):
        sys.exit(f"ERRORE: {len(entries)} voci lette ma {total} scritte")


if __name__ == "__main__":
    main()
