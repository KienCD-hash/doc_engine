import re
from typing import Optional, Dict, Any


def normalize_amount(raw: str) -> Optional[float]:
    """
    Wandelt Beträge aus Rechnungen robust in float um.
    Beherrscht:
      - Deutsches Format: '1.234,56' -> 1234.56
      - Standard Deutsch: '14,76'    -> 14.76
      - US / Cloud:       '1,234.56' -> 1234.56
      - Einfaches Float:  '14.76'    -> 14.76
    """
    if not raw:
        return None
    s = raw.strip().replace(" ", "")

    # Haben wir sowohl Punkt als auch Komma? (z. B. '1.234,56' oder '1,234.56')
    if "." in s and "," in s:
        # Der letzte Trenner entscheidet!
        if s.rfind(",") > s.rfind("."):
            # Deutsches Format (1.234,56): Punkt weg, Komma zu Punkt
            s = s.replace(".", "").replace(",", ".")
        else:
            # US Format (1,234.56): Komma weg
            s = s.replace(",", "")
    elif "," in s:
        # Nur Komma (z. B. 14,76)
        s = s.replace(",", ".")

    try:
        return float(s)
    except ValueError:
        return None


AMOUNT_PATTERN = r"(?:\d{1,3}(?:[.,]\d{3})+|\d+)[,.]\s*\d{2}(?!\.\d)(?!\s*%)"


def parse_invoice(text: str) -> Optional[Dict[str, Any]]:
    """
    Parst Kernfelder aus einem Rechnungstext.
    Pflichtfelder: Rechnungsnummer, Datum & Betrag.
    """
    # 0. Schutzfilter: Reine Anlagen/Remissionen ohne eigene Gesamtrechnung abweisen
    if re.search(r"Anlage\s+zur\s+Rechnung", text, re.IGNORECASE):
        if not re.search(r"(?:Gesamtbetrag|Endbetrag|Rechnungsbetrag|Zahlbetrag)[\s:•\-\*]*(?:EUR|€)?[\s:•\-\*]*\d+[,.]\d{2}", text, re.IGNORECASE):
            return None

    # 1. Rechnungsnummer ermitteln
    invoice_number = None

    # Spezialfall: 3-Spalten-Kassenkopf (z. B. EDEKA "Pos Bed Bon \n 105 105 9577") -> 3. Wert ist die Bon-Nummer!
    pos_bed_bon = re.search(
        r"\b(?:Pos|Kasse)\s+Bed(?:iener)?\s+Bon\s*\n\s*\d+\s+\d+\s+(\d+)",
        text,
        re.IGNORECASE,
    )
    # Spezialfall: 2-Spalten-Kassenkopf (z. B. Press & Books: "Pos Bon \n 001 8082")
    pos_bon = re.search(r"Pos\s+Bon\s*\n\s*\d+\s+(\d+)", text, re.IGNORECASE)

    # Spezialfall: Buchungscode für Tickets (z. B. Stern und Kreisschiffahrt)
    buchung_match = re.search(
        r"\bBuchungs(?:code|nummer|nr)[\s.:#-]*([A-Za-z0-9]{5,})", text, re.IGNORECASE)

    # Spezialfall: Mehrteilige Auftragsnummer mit Leerzeichen (z. B. FONIC / LOTTO: "07 17 054020001 792")
    auftrag_match = re.search(
        r"\bAuftragsnummer[\s.:#-]*\n*([0-9\s]{10,30})", text, re.IGNORECASE)

    # Spezialfall: 22-stelliger Kassen-Barcode (z. B. HIT Meschede / Supermärkte)
    barcode_match = re.search(r"\b(001\d{18,22})\b", text)

    if buchung_match:
        invoice_number = buchung_match.group(1)
    if pos_bed_bon and not invoice_number:
        invoice_number = pos_bed_bon.group(1)
    if pos_bon and not invoice_number:
        invoice_number = pos_bon.group(1)
    if auftrag_match and not invoice_number:
        invoice_number = auftrag_match.group(1).strip().split("\n")[0].strip()
    if barcode_match and not invoice_number:
        invoice_number = barcode_match.group(1)

    # Spezialfall: Parkschein / Kurzbeleg mit schlichter "Nr. 1677" (mind. 4 Ziffern; keine Steuer-/Tel-Nr.)
    nr_match = re.search(
        r"(?<!St-)(?<!USt-)(?<!NSt-)(?<!Steuer-)(?<!Tel-)(?<!Fax-)\bNr\.?[\s.:#-]*(\d{4,})\b",
        text,
        re.IGNORECASE,
    )
    if nr_match and not invoice_number:
        invoice_number = nr_match.group(1)

    if not invoice_number:
        inv_pattern = (
            r"\b(?:Rech(?:nung)?\.?[\-\s]*(?:s?nummer|s?nr\.?)|"
            r"Auft[\s\-]*rag(?:s?nummer|s?[\-\s]*nr\.?)?|"
            r"Transaktion(?:s?nummer|s?[\-\s]*nr\.?)?|"
            r"TA\b[\-\s]*(?:nummer|nr\.?)?|"
            r"Genehmigung(?:s?nummer|s?[\-\s]*nr\.?)?|"
            r"Trace[\-\s]*(?:nummer|nr\.?)?|"
            r"Bele[gs][\-\s]*(?:s?nummer|s?nr\.?)?|"
            r"Buchung[\-\s]*(?:s?code|s?nummer|s?nr\.?)?|"
            r"(?:Kassen[\-\s]*)?bo[rn](?:\b|[\-\s]*(?:s?nummer|s?nr\.?))|"
            r"BNr|"
            r"Re[tf]erenz(?:nummer|nr\.?)?|"
            r"TSE[\-\s]*(?:Transaktion|Transaktionsnummer))"
            r"[\s.:#-]*\n*(?:(?:[^\d\n]+|\b\d{1,2}:\d{2}(?:\s*Uhr)?|\b\d{2}\.\d{2}\.(?:\d{2,4})?)[\s\n]*)*?([A-Za-z0-9\-]*\d+[A-Za-z0-9\-]*)\b(?!:\d{2}|\.\d{2}\.|[,.]\s*\d{1,2}\b)"
        )
        for m in re.finditer(inv_pattern, text, re.IGNORECASE):
            candidate = m.group(1).strip()
            rest_after = text[m.end():m.end() + 10]
            if re.match(r"\s*[,.]\s*\d{1,2}", rest_after):
                continue
            if len(candidate) < 3 and candidate.isdigit():
                continue
            invoice_number = candidate
            break

    if not invoice_number:
        inv_match = re.search(
            r"\b(?:Rechnung|RECHNUNG)\b[\s\S]{0,100}?\bNummer[\s.:#-]+(?:\n[^\d\n]+:\s*)*\n?([A-Za-z0-9\-]*\d+[A-Za-z0-9\-]*)",
            text,
            re.IGNORECASE,
        )
        if inv_match:
            candidate = inv_match.group(1).strip()
            if len(candidate) >= 3 or not candidate.isdigit():
                invoice_number = candidate

    # Fallback für niederländische Belege ("Bon-/Rek.nr. : 1")
    if not invoice_number:
        rek_match = re.search(
            r"\b(?:Bon-/)?Rek\.?\s*nr\.?[\s.:#-]*([A-Za-z0-9\-]*\d+[A-Za-z0-9\-]*)", text, re.IGNORECASE)
        if rek_match:
            invoice_number = rek_match.group(1).strip()

    # Fallback für Fahrkarten ohne Nr.-Label (z. B. UBB/DB "Vkst: 24123 000343 300177", DB 457068-41, BSAG/NVV 4-stellig)
    if not invoice_number:
        vkst_match = re.search(
            r"\bVkst[\s.:#-]*(\d+(?:\s+\d+){1,3})", text, re.IGNORECASE)
        if vkst_match:
            invoice_number = re.sub(r"\s+", " ", vkst_match.group(1).strip())
        elif re.search(r"EinzelTicket|Einzelfahrkarte|Einzelfahrschein|TagesTicket|Tageskarte|Fahrschein|Fahrkarte|Einfache\s+Fahrt|\bVBN\b", text, re.IGNORECASE):
            db_nr = re.search(r"\b(\d{6}-\d{2})\b", text)
            serial_nr = re.search(r"\b(\d{12,20})\b", text)
            standalone_nr = re.search(r"(?m)^\s*(\d{4,8})\s*$", text)
            if db_nr:
                invoice_number = db_nr.group(1)
            elif serial_nr:
                invoice_number = serial_nr.group(1)
            elif standalone_nr:
                invoice_number = standalone_nr.group(1)

    if not invoice_number:
        return None

    # 2. Datum ermitteln: Zuerst 4-stelliges Jahr (20xx, auch bei Zeilenumbruch in der Jahreszahl)
    date_match = re.search(
        r"\b(0?[1-9]|[12]\d|3[01])\.\s*(0?[1-9]|1[0-2])\s*\.?\s*(20\d\n?\d|19\d\n?\d)", text
    )
    if date_match:
        day = date_match.group(1).zfill(2)
        month = date_match.group(2).zfill(2)
        year = re.sub(r"\s+", "", date_match.group(3))
        iso_date = f"{year}-{month}-{day}"
    else:
        # Fallback: 2-stelliges Jahr (aber nicht direkt von ':' gefolgt, um Uhrzeiten zu ignorieren)
        date_match = re.search(
            r"\b(0?[1-9]|[12]\d|3[01])\.\s*(0?[1-9]|1[0-2])\s*\.?\s*(\d{2}(?!:))", text
        )
        if date_match:
            day = date_match.group(1).zfill(2)
            month = date_match.group(2).zfill(2)
            year = f"20{date_match.group(3)}"
            iso_date = f"{year}-{month}-{day}"
        else:
            # Rettungsanker: Datum aus dem TSE-Block (z. B. 2026-09-12)
            tse_date_match = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
            if tse_date_match:
                iso_date = f"{tse_date_match.group(1)}-{tse_date_match.group(2)}-{tse_date_match.group(3)}"
            else:
                # Rettungsanker 2: Schrägstrich-Datum (z. B. NL "26/3/2012")
                slash_date_match = re.search(
                    r"\b(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])/(20\d{2}|19\d{2})\b",
                    text,
                )
                if slash_date_match:
                    day = slash_date_match.group(1).zfill(2)
                    month = slash_date_match.group(2).zfill(2)
                    iso_date = f"{slash_date_match.group(3)}-{month}-{day}"
                else:
                    # Rettungsanker 3: Datum hinter "Datum"/"Leistungsdatum" bei OCR-Punktverlust (z. B. 310714, 31,0714)
                    datum_label_match = re.search(
                        r"(?:Datum|Leistungsdatum)[\s:]*\n*\s*(0[1-9]|[12]\d|3[01])[.,\- ]?(0[1-9]|1[0-2])[.,\- ]?(20\d{2}|19\d{2}|\d{2})\b",
                        text,
                        re.IGNORECASE,
                    )
                    if datum_label_match:
                        day = datum_label_match.group(1).zfill(2)
                        month = datum_label_match.group(2).zfill(2)
                        yr = datum_label_match.group(3)
                        year = yr if len(yr) == 4 else f"20{yr}"
                        iso_date = f"{year}-{month}-{day}"
                    else:
                        iso_date = None

    if not iso_date:
        return None

    # 3. Gesamtbetrag ermitteln
    total_amount = None

    # A) Höchste Priorität: Expliziter Zahlbetrag des Kunden ("zu zahlen: 5,93", "Zahlung erfolgt: 11,94")
    zu_zahlen_match = re.search(
        rf"(?:zu\s*zahlen|Zahlbetrag|Endbetrag|Zahlung\s+erfolgt)[\s:•\-\*]*(?:EUR|€)?[\s:•\-\*]*\n*(?:[^\d\n]+\n)?\s*(?:EUR|€)?[\s:•\-\*]*({AMOUNT_PATTERN})",
        text,
        re.IGNORECASE,
    )
    if zu_zahlen_match:
        total_amount = normalize_amount(zu_zahlen_match.group(1))

    # B) Kartenzahlungs-Beleg (immer den höchsten EUR-Betrag im Kartenbereich nehmen)
    if not total_amount:
        card_block = re.search(
            r"(?:Kartenzahlung|girocard|gi\s*rocard|MasterCard|Visa)[\s\S]{0,500}?(?:Zahlung\s+erfolgt|Kundenbeleg|$)",
            text,
            re.IGNORECASE
        )
        if card_block:
            card_vals = [
                normalize_amount(val)
                for val in re.findall(rf"(?:EUR|€)\s*({AMOUNT_PATTERN})", card_block.group(0))
            ]
            valid_card_vals = [v for v in card_vals if v is not None]
            if valid_card_vals:
                total_amount = max(valid_card_vals)

    # C) BackWerk-Muster: 'Total' / 'Totaal' / 'Fahrpreis' für Barzahler ohne nachfolgendes Kartenterminal
    if not total_amount:
        total_match = re.search(
            rf"\b(?:Total|Totaal|Fahrpreis)\b[\s:•\-\*]*(?:[^\d\n]+\n)?\s*(?:EUR|€)?[\s:•\-\*]*({AMOUNT_PATTERN})",
            text,
            re.IGNORECASE,
        )
        if total_match:
            total_amount = normalize_amount(total_match.group(1))

    # D) Steuertabelle mit 2 Brutto-Teilbeträgen (z. B. 19% + 7% bei Kaufland & Netto)
    if not total_amount:
        brutto_table = re.search(
            rf"\bBRUTTO\b[\s:•\-\*]*\n*({AMOUNT_PATTERN})\s*\n*({AMOUNT_PATTERN})", text, re.IGNORECASE
        )
        if brutto_table:
            val1 = normalize_amount(brutto_table.group(1))
            val2 = normalize_amount(brutto_table.group(2))
            if val1 is not None and val2 is not None:
                total_amount = round(val1 + val2, 2)

    # D2) Barzahlungs-Trio (Summe, Bar gegeben, Rückgeld: 50.00 - 32.50 = 17.50)
    if not total_amount:
        pattern_trio = rf"(?:EUR|€)?\s*({AMOUNT_PATTERN})\s*\n*(?:EUR|€)?\s*-?\s*({AMOUNT_PATTERN})\s*\n*(?:EUR|€)?\s*({AMOUNT_PATTERN})"
        for m in re.finditer(pattern_trio, text):
            v1 = normalize_amount(m.group(1))
            v2 = normalize_amount(m.group(2))
            v3 = normalize_amount(m.group(3))
            if v1 and v2 and v3 and round(v2 - v3, 2) == v1 and v1 > 0:
                total_amount = v1
                break

    # D3) Steuer-Trio (Netto + MwSt = Umsatz/Brutto/Summe: z. B. EDEKA 7.26 + 0.51 = 7.77, HIT 5.33 + 0.77 = 6.10)
    if not total_amount:
        tax_header = re.search(
            r"(?:NETTO|Netto|Steuer)[\s\S]{0,80}?(?:MwSt|MWST)[\s\S]{0,80}?(?:UMSATZ|Brutto|BRUTTO|SUMME|Summe)",
            text,
            re.IGNORECASE,
        )
        if tax_header:
            block = text[tax_header.start():tax_header.start() + 400]
            amounts = [normalize_amount(m.group(0))
                       for m in re.finditer(AMOUNT_PATTERN, block)]
            valid_amounts = [a for a in amounts if a is not None]
            valid_trios = []
            for i in range(len(valid_amounts) - 2):
                v1, v2, v3 = valid_amounts[i], valid_amounts[i +
                                                             1], valid_amounts[i + 2]
                if round(v1 + v2, 2) == v3:
                    valid_trios.append(v3)
            if valid_trios:
                total_amount = max(valid_trios)

    # E) Mehrspalten-Block (Brutto, Gesamt, Summe, Betrag)
    if not total_amount:
        candidates = []
        pattern_multi = (
            r"(?:\b(?:Total|Gesamt(?:betrag|summe)?|Endbetrag|Rechnungsbetrag|Zahlbetrag|Brutto(?:betrag)?|zu\s*zahlen|girocard|Kartenzahlung)\b|Summe(?!\s*(?:mwst|netto|steuer|gezahlt))|Betrag)"
            r"(?!\s*(?:mwst|netto|steuer|rabatt|gespart|preisvorteil|ersparnis))"
            r"[\s:•\-\*]*(?:EUR|€)?[\s:•\-\*]*\n*(?:[^\n]+\n){0,3}?\s*"
            r"((?:(?:EUR|€)?[\s:•\-\*]*" +
            AMOUNT_PATTERN + r"[A-Za-z]?\s*\n*)+)"
        )
        for m in re.finditer(pattern_multi, text, re.IGNORECASE):
            raw_vals = [normalize_amount(val) for val in re.findall(
                AMOUNT_PATTERN, m.group(1))]
            raw_vals = [v for v in raw_vals if v is not None]
            if not raw_vals:
                continue
            if re.search(r"\b(?:BAR|Bar|Gegeben|Rückgabe|Rückgeld)\b", m.group(0)):
                candidates.append(raw_vals[0])
            else:
                candidates.extend(raw_vals)
        if candidates:
            total_amount = max(candidates)

    # F) Fallback Einzelzeile
    if not total_amount:
        candidates = []
        pattern_single = (
            r"(?:\b(?:Total|Gesamt(?:betrag|summe)?|Endbetrag|Rechnungsbetrag|Zahlbetrag|Brutto(?:betrag)?|zu\s*zahlen|girocard|Kartenzahlung)\b|Summe(?!\s*(?:mwst|netto|steuer|gezahlt))|Betrag)"
            r"(?!\s*(?:mwst|netto|steuer|rabatt|gespart|preisvorteil|ersparnis))"
            r"[\s:•\-\*]*(?:[^\n]+\n){0,3}?\s*(?:EUR|€)?[\s:•\-\*]*(" +
            AMOUNT_PATTERN + r")"
        )
        for m in re.finditer(pattern_single, text, re.IGNORECASE):
            val = normalize_amount(m.group(1))
            if val is not None:
                candidates.append(val)
        if candidates:
            total_amount = max(candidates)
    # G) Fallback: Euro-Symbol vor oder hinter dem Betrag (z. B. "€ \n 2.00", "EUR**21,30" oder "*16.00 €")
    if not total_amount:
        euro_match = re.search(
            rf"(?:EUR|€)[\s\*\n]*({AMOUNT_PATTERN})",
            text,
            re.IGNORECASE,
        )
        if not euro_match:
            euro_match = re.search(
                rf"\b({AMOUNT_PATTERN})[\s\*]*(?:EUR\b|€)",
                text,
                re.IGNORECASE,
            )
        if euro_match:
            total_amount = normalize_amount(euro_match.group(1))

    # H) Fallback: Betrag unmittelbar vor "Bezahlt" (Parkscheine ohne EUR-Symbol)
    if not total_amount:
        bezahlt_match = re.search(
            rf"(?<!\d\.)\b({AMOUNT_PATTERN})(?:[^\n]*\n){{0,1}}\s*Bezahlt\b",
            text,
            re.IGNORECASE,
        )
        if bezahlt_match:
            total_amount = normalize_amount(bezahlt_match.group(1))

    if not total_amount:
        return None

    # 4. Status ermitteln
    status_match = re.search(r"Status:\s*([A-Za-z]+)", text, re.IGNORECASE)
    if status_match:
        status = status_match.group(1).capitalize()
    elif re.search(r"(?:zahlbar\s+bis|fällig|überweisen|bitte\s+überweisen)", text, re.IGNORECASE):
        status = "Offen"
    else:
        status = "Bezahlt"

    return {
        "invoice_number": invoice_number,
        "date": iso_date,
        "total_amount": total_amount,
        "status": status,
    }
