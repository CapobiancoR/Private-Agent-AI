"""Writes numbers, dates, times and prices out in words: Pocket TTS cannot read digits."""

import re

from num2words import num2words

WORDS = {
    "it": dict(
        point="virgola",
        dot="punto",
        percent="per cento",
        euro="euro",
        cent="e",
        dollar="dollari",
        pound="sterline",
        degrees="gradi",
        minus="meno",
        hour="e",
        kmh="chilometri orari",
        km="chilometri",
        kg="chili",
        gb="giga",
        months="gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
    ),
    "en": dict(
        point="point",
        dot="dot",
        percent="percent",
        euro="euros",
        cent="and",
        dollar="dollars",
        pound="pounds",
        degrees="degrees",
        minus="minus",
        hour="",
        kmh="kilometres per hour",
        km="kilometres",
        kg="kilos",
        gb="gigabytes",
        months="January February March April May June July August September October November December",
    ),
    "es": dict(
        point="coma",
        dot="punto",
        percent="por ciento",
        euro="euros",
        cent="con",
        dollar="dólares",
        pound="libras",
        degrees="grados",
        minus="menos",
        hour="y",
        kmh="kilómetros por hora",
        km="kilómetros",
        kg="kilos",
        gb="gigas",
        months="enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    ),
    "fr": dict(
        point="virgule",
        dot="point",
        percent="pour cent",
        euro="euros",
        cent="",
        dollar="dollars",
        pound="livres",
        degrees="degrés",
        minus="moins",
        hour="heures",
        kmh="kilomètres par heure",
        km="kilomètres",
        kg="kilos",
        gb="gigas",
        months="janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    ),
    "de": dict(
        point="Komma",
        dot="Punkt",
        percent="Prozent",
        euro="Euro",
        cent="",
        dollar="Dollar",
        pound="Pfund",
        degrees="Grad",
        minus="minus",
        hour="Uhr",
        kmh="Kilometer pro Stunde",
        km="Kilometer",
        kg="Kilo",
        gb="Gigabyte",
        months="Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
    ),
    "pt": dict(
        point="vírgula",
        dot="ponto",
        percent="por cento",
        euro="euros",
        cent="e",
        dollar="dólares",
        pound="libras",
        degrees="graus",
        minus="menos",
        hour="e",
        kmh="quilómetros por hora",
        km="quilómetros",
        kg="quilos",
        gb="gigas",
        months="janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
    ),
}
CURRENCIES = {"€": "euro", "$": "dollar", "£": "pound"}


def numbers_to_words(text, lang):
    lang = lang if lang in WORDS else "it"
    words = WORDS[lang]
    thousands, decimal = (",", ".") if lang == "en" else (".", ",")
    number = rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+(?:{re.escape(decimal)}\d+)?|\d+(?:[.,]\d+)?"

    def cardinal(digits):
        # Phone numbers, codes and anything starting with zero are read digit by digit.
        if len(digits) > 12 or (len(digits) > 1 and digits[0] == "0"):
            return " ".join(num2words(int(d), lang=lang) for d in digits)
        return num2words(int(digits), lang=lang)

    def spoken(value):
        value = (
            value.replace(thousands, "")
            if re.fullmatch(rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+(?:{re.escape(decimal)}\d+)?", value)
            else value
        )
        parts = re.split(r"[.,]", value)
        if len(parts) == 1:
            return cardinal(parts[0])
        return f"{cardinal(parts[0])} {words['point']} {cardinal(parts[1])}"

    def money(value, symbol):
        name = words[CURRENCIES[symbol]]
        value = value.replace(thousands, "")
        whole, _, cents = value.partition(decimal)
        if len(cents) == 2 and cents != "00":
            return " ".join(filter(None, [cardinal(whole), name, words["cent"], cardinal(cents.lstrip("0"))]))
        return f"{spoken(whole)} {name}"

    def date(match):
        day, month, year = int(match[1]), int(match[2]), match[3]
        if not (1 <= day <= 31 and 1 <= month <= 12):
            return match[0]
        return f"{day} {words['months'].split()[month - 1]}" + (f" {year}" if year else "")

    def clock(match):
        hour, minute = int(match[1]), match[2]
        said = cardinal(str(hour))
        if lang in ("fr", "de"):
            said += f" {words['hour']}"
        if minute == "00":
            return said
        minutes = cardinal(str(int(minute)))
        if minute[0] == "0" and lang == "en":
            minutes = "oh " + minutes
        joiner = words["hour"] if lang in ("it", "es", "pt") else ""
        return " ".join(filter(None, [said, joiner, minutes]))

    text = re.sub(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?![\d/])", date, text)
    text = re.sub(r"(?<![\d:])([01]?\d|2[0-3])[:]([0-5]\d)(?![\d:])", clock, text)
    text = re.sub(rf"([€$£])\s?({number})", lambda m: money(m[2], m[1]), text)
    text = re.sub(rf"({number})\s?([€$£])", lambda m: money(m[1], m[2]), text)
    # Versions and addresses: 1.2.0, 192.168.1.1
    text = re.sub(r"\d+(?:\.\d+){2,}", lambda m: f" {words['dot']} ".join(cardinal(p) for p in m[0].split(".")), text)
    # Ranges: 12-13, 10–12
    text = re.sub(r"(?<=\d)\s?[-–—]\s?(?=\d)", ", ", text)
    text = re.sub(r"(?<![\w])[-−](?=\d)", words["minus"] + " ", text)
    if lang == "en":
        text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: num2words(int(m[1]), lang=lang, to="ordinal"), text)
        text = re.sub(r"(?<![\d.,])(1[1-9]\d\d|20\d\d)(?![\d%]|[.,]\d)", lambda m: num2words(int(m[1]), lang=lang, to="year"), text)
    else:
        text = re.sub(r"\b(\d+)\s?[ºª]", lambda m: num2words(int(m[1]), lang=lang, to="ordinal"), text)
    for unit, word in (
        (r"%", words["percent"]),
        (r"°\s?C\b", words["degrees"]),
        (r"°", words["degrees"]),
        (r"km/h\b", words["kmh"]),
        (r"km\b", words["km"]),
        (r"kg\b", words["kg"]),
        (r"GB\b", words["gb"]),
    ):
        text = re.sub(rf"(?<=\d)\s?{unit}", " " + word, text)
    text = re.sub(number, lambda m: f" {spoken(m[0])} ", text)
    text = text.replace("€", f" {words['euro']} ").replace("%", f" {words['percent']} ").replace("&", " e " if lang == "it" else " and ")
    text = re.sub(r"\s+", " ", text)
    return re.sub(r" ([,.;:!?)])", r"\1", text).replace("( ", "(").strip()
