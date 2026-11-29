import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stations_ev_fr.json")

# Official French Open Data IRVE (ODRE / transport.data.gouv.fr)
ODRE_EXPORT_URL = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/bornes-irve/exports/json"

EV_PRICE_MAP = {
    "Tesla": 0.390,
    "IECharge": 0.300,
    "Lidl": 0.390,
    "E.Leclerc": 0.420,
    "Carrefour": 0.450,
    "Fulli": 0.450,
    "Electra": 0.490,
    "Powerdot": 0.490,
    "Driveco": 0.490,
    "TotalEnergies": 0.590,
    "ENGIE Vianeo": 0.590,
    "Fastned": 0.590,
    "Ionity": 0.590,
    "Allego": 0.590,
    "Shell Recharge": 0.590,
    "Atlante": 0.550,
    "IZIVIA": 0.550,
    "BP Pulse": 0.590,
}


def normalize_ev_brand(enseigne, operateur, nom):
    blob = f"{enseigne or ''} {operateur or ''} {nom or ''}".lower()
    if "engie" in blob or "vianeo" in blob:
        return "ENGIE Vianeo"
    if "ionity" in blob:
        return "Ionity"
    if "fastned" in blob:
        return "Fastned"
    if "tesla" in blob:
        return "Tesla"
    if "electra" in blob:
        return "Electra"
    if "total" in blob:
        return "TotalEnergies"
    if "fulli" in blob:
        return "Fulli"
    if "allego" in blob:
        return "Allego"
    if "shell" in blob:
        return "Shell Recharge"
    if "atlante" in blob:
        return "Atlante"
    if "izivia" in blob:
        return "IZIVIA"
    if "driveco" in blob:
        return "Driveco"
    if "powerdot" in blob or "power dot" in blob:
        return "Powerdot"
    if "iecharge" in blob:
        return "IECharge"
    if "leclerc" in blob:
        return "E.Leclerc"
    if "carrefour" in blob:
        return "Carrefour"
    if "lidl" in blob:
        return "Lidl"
    if "bp pulse" in blob or "aral pulse" in blob:
        return "BP Pulse"
    raw = (enseigne or operateur or "").strip()
    if raw:
        return raw[:26].strip()
    return "Recharge Rapide"


NON_MOTORWAY_RE = re.compile(
    r"covoiturage|garage|concession|renault|dacia|peugeot|citroen|citroën|volkswagen|audi|bmw|mercedes|toyota|ford|"
    r"h[oô]tel|ibis|novotel|b&b|campanile|kyriad|carrefour|leclerc|intermarch|auchan|lidl|super\s*u|hyper\s*u|brico|"
    r"decathlon|d[eé]cathlon|mcdonald|burger\s*king|zone\s*commerciale|centre\s*commercial|parking\s+public|mairie|gare\b",
    re.IGNORECASE,
)


def extract_motorway_ref(nom, adresse):
    blob = f"{nom or ''} {adresse or ''}"
    if NON_MOTORWAY_RE.search(blob):
        return "Route"
    m = re.search(r"\b(A\s?\d{1,3})\b", blob, re.IGNORECASE)
    if m:
        return m.group(1).upper().replace(" ", "")
    if re.search(r"\baire\s+d['’e]|\baire\s+du\b|\baire\s+des\b|\baire\s+de\s+la\b|\bautoroute\b", blob, re.IGNORECASE):
        return "Autoroute"
    return "Route"


def parse_tarification_kwh(tarif_str):
    if not tarif_str:
        return None
    s = str(tarif_str).replace(",", ".")
    # Cherche un prix explicite au kWh (ex: "0.59 €/kWh", "0.49€ / kWh", "0.55 EUR/kWh")
    m = re.search(r"(\d\.\d{2,3})\s*(?:€|eur|euros?)?\s*/\s*kwh", s, re.IGNORECASE)
    if m:
        val = float(m.group(1))
        if 0.15 <= val <= 1.20:
            return round(val, 3)
    return None


def main():
    params = urllib.parse.urlencode({
        "select": "id_station_itinerance,nom_station,nom_enseigne,nom_operateur,adresse_station,consolidated_commune,consolidated_code_postal,consolidated_latitude,consolidated_longitude,puissance_nominale,nbre_pdc,tarification,date_maj",
        "where": "puissance_nominale >= 150 AND consolidated_latitude >= 41.3 AND consolidated_latitude <= 51.2 AND consolidated_longitude >= -5.2 AND consolidated_longitude <= 9.6",
    })
    url = f"{ODRE_EXPORT_URL}?{params}"
    print("Telechargement des hubs haute puissance IRVE France (>= 150 kW)...")
    req = urllib.request.Request(url, headers={"User-Agent": "FuelCoPilot/1.0"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        rows = json.loads(resp.read().decode("utf-8", errors="ignore"))

    print(f"Points de charge >= 150 kW recus : {len(rows)}")
    grouped = {}
    for r in rows:
        lat = r.get("consolidated_latitude")
        lon = r.get("consolidated_longitude")
        try:
            lat = float(lat)
            lon = float(lon)
        except (TypeError, ValueError):
            continue
        sid = (r.get("id_station_itinerance") or f"{round(lat, 4)}_{round(lon, 4)}").strip()
        p = float(r.get("puissance_nominale") or 150)
        if sid not in grouped:
            grouped[sid] = {
                "sid": sid,
                "nom": (r.get("nom_station") or "").strip(),
                "enseigne_raw": (r.get("nom_enseigne") or "").strip(),
                "operateur_raw": (r.get("nom_operateur") or "").strip(),
                "adresse": (r.get("adresse_station") or "").strip(),
                "ville": (r.get("consolidated_commune") or "").strip(),
                "cp": str(r.get("consolidated_code_postal") or "").strip(),
                "lat": lat,
                "lon": lon,
                "max_kw": p,
                "nb_pdc": 1,
                "tarif_kwh": parse_tarification_kwh(r.get("tarification")),
                "maj": str(r.get("date_maj") or "")[:10],
            }
        else:
            g = grouped[sid]
            g["nb_pdc"] += 1
            if p > g["max_kw"]:
                g["max_kw"] = p
            if g["tarif_kwh"] is None:
                g["tarif_kwh"] = parse_tarification_kwh(r.get("tarification"))

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    stations = []
    seen_coords = set()
    brand_counts = {}

    for g in grouped.values():
        # Exclure les stations réservées exclusivement aux poids lourds ("Trucks Only" / "Camions")
        if re.search(r"trucks\s*only|poids\s*lourds\s*uniquement|camions\s*-", g["nom"], re.IGNORECASE):
            continue
        # Spatial dedup (~120 m)
        ck = (round(g["lat"], 3), round(g["lon"], 3))
        brand = normalize_ev_brand(g["enseigne_raw"], g["operateur_raw"], g["nom"])
        # Keep distinct brands even if on same big service area (e.g. ENGIE Vianeo + Tesla on same aire!)
        dedup_key = (ck, brand)
        if dedup_key in seen_coords:
            continue
        seen_coords.add(dedup_key)

        autoroute = extract_motorway_ref(g["nom"], g["adresse"])
        nom = g["nom"] or f"{brand} {g['ville']}".strip()
        if len(nom) > 64:
            nom = nom[:61].rstrip() + "..."
        max_kw = int(round(g["max_kw"]))
        nb = g["nb_pdc"]
        price_kwh = g["tarif_kwh"] if g["tarif_kwh"] is not None else EV_PRICE_MAP.get(brand, 0.540)

        brand_counts[brand] = brand_counts.get(brand, 0) + 1
        stations.append({
            "id": f"EV-FR-{g['sid']}",
            "pays": "FR",
            "devise": "EUR",
            "ev_only": True,
            "ev_operator": brand,
            "ev_power_kw": max_kw,
            "ev_pdc_count": nb,
            "ev_price_live": bool(g["tarif_kwh"] is not None),
            "enseigne": brand,
            "nom": nom,
            "autoroute": autoroute,
            "sens": "Double sens",
            "adresse": g["adresse"],
            "cp": g["cp"],
            "ville": g["ville"],
            "lat": round(g["lat"], 5),
            "lon": round(g["lon"], 5),
            "prix": {"elec": price_kwh},
            "maj": g["maj"] or now_str,
            "ruptures": [],
            "services": [f"Borne ultra-rapide {max_kw} kW ({nb} pdc)"],
        })

    if len(stations) < 500:
        print(f"[SECURITE EV] Trop peu de stations ({len(stations)} < 500), abandon.")
        return

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(stations, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = os.path.getsize(OUT_PATH) / 1024.0
    print(f"[SUCCES EV FR] {len(stations)} hubs >= 150 kW sauvegardes dans {OUT_PATH} ({size_kb:.1f} Ko)")
    top = sorted(brand_counts.items(), key=lambda x: -x[1])[:12]
    print("Top operateurs EV:", top)


if __name__ == "__main__":
    main()
