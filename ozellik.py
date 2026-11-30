# -*- coding: utf-8 -*-
"""Ürün özellikleri (Ideasoft "Ürün Özellikleri": kategori sayfasındaki filtre bloğu ve ürün sayfasındaki özellik tablosu).
Yalnızca hesaplar; mağazaya yazma app.py'de ("ürün özellikleri" bölümü).

Filtreler müşterinin ürünü kolayca bulması içindir: her ürüne az sayıda, sade ve ürünler arasında ayırt edici özellik
yazılır (seri, ürün türü, güç kaynağı, voltaj, paket, akü kapasitesi, disk çapı). Üreticinin bütün teknik tablosu
(tork kademeleri, mandren tipi, ağırlık…) filtreye girmez; o bilgiler ürün açıklamasında durur.

Kaynak: üreticinin ürün sayfası (urun_ekle.uretici_oku) ve Excel satırı. Ideasoft'ta bir ürünün tek özellik grubu olur.
"""
import re

import seo_text as ST
import urun_ekle as UE

AD_EN_COK = 60          # özellik adı (filtre başlığı)
DEGER_EN_COK = 60       # özellik değeri (filtre seçeneği)

# Filtre başlıkları. "Voltaj" mağazada elle açılmış adla aynıdır (değeri "18 V").
SERI, TUR, GUC, VOLTAJ, PAKET, KAPASITE, DISK = (
    "Seri", "Ürün Türü", "Güç Kaynağı", "Voltaj", "Paket", "Akü Kapasitesi", "Disk Çapı")
AKULU, KABLOLU = "Akülü", "Elektrikli (Kablolu)"
SOLO, SET = "Solo (Akü ve Şarj Cihazı Hariç)", "Akü ve Şarj Cihazlı Set"


def _sade(s):
    return re.sub(r"\s+", " ", str(s or "")).strip(" :;,")


def _teknik(teknik, *adlar):
    """Teknik tablodaki ilk eşleşen satırın değeri (ad başı, küçük harf)."""
    for a, d in teknik:
        if any(ST.tr_lower(a).startswith(x) for x in adlar):
            return d
    return ""


def _ah_yaz(x):
    """'4.0' → '4,0 Ah'."""
    try:
        return f"{float(str(x).replace(',', '.')):.1f}".replace(".", ",") + " Ah"
    except ValueError:
        return ""


def paket_bilgisi(kapsam_maddeleri, kapsam_metni=""):
    """Kutu içeriğindeki aküler: (sayı, '4,0 Ah') ya da (0, '')."""
    sayi, kap = 0, set()
    for x in list(kapsam_maddeleri or []) + ([kapsam_metni] if kapsam_metni else []):
        for m in UE._AKU_RX.finditer(x or ""):
            c = UE._ah(m.group(2)) if m.group(2) else (m.group(3) or m.group(4) or "").replace(",", ".")
            sayi = max(sayi, int(m.group(1)))
            kap.add(c)
    if not sayi or len(kap) != 1:
        return 0, ""
    return sayi, _ah_yaz(kap.pop())


def urun_turu(tur):
    """Filtrede ürün türü: 'Akülü' ayrı filtrede (güç kaynağı), açı / ölçü parantezleri atılır;
    akülü ve kablolu taşlama makinesi aynı türde buluşur."""
    t = re.sub(r"^Akülü\s+", "", tur or "")
    t = re.sub(r"\s*\([^)]*\)", "", t)
    if re.search(r"başlangıç seti", ST.tr_lower(t)):
        return "Akü ve Şarj Cihazı Başlangıç Seti"
    return _sade(t)


def cikar(u, uretici):
    """Bir ürünün filtre özellikleri [(ad, değer)]. u: Excel satırı (urun_ekle.tablo), uretici: urun_ekle.uretici_oku sonucu."""
    uretici = uretici or {}
    teknik = [(_sade(a), _sade(d)) for a, d in uretici.get("teknik") or []]
    out = []

    def ekle(ad, deger):
        ad, deger = _sade(ad), _sade(deger)
        if ad and deger and len(ad) <= AD_EN_COK and len(deger) <= DEGER_EN_COK and ad not in dict(out):
            out.append((ad, deger))

    model, ad = u.get("model") or "", u.get("ad") or ""
    if re.match(r"(?i)\s*expert\b", uretici.get("ad") or ad) or re.match(r"(?i)EX[A-Z]{2}\d", model) \
            or re.search(r"(?i)\bEXBA\s?18V", model + " " + ad):
        ekle(SERI, "Expert")
    tur = "Başlangıç Seti" if re.match(r"(?i)set\s", model) else UE.tur_adi(ad, model)
    ekle(TUR, urun_turu(tur))
    low = ST.tr_lower(tur)
    aksesuar = bool(re.search(r"\bakü\b|akü grubu|şarj cihazı|başlangıç seti", low))

    # voltaj: modelin akü platformundan (EXSR18V-90, EXWS18V2-230P, D-tect18V → 18 V), yoksa teknik tablodan.
    # Ölçü aletlerinin ölçtüğü gerilim (EXVT1000) ve model ekleri (-17) voltaj sayılmaz.
    m = re.search(r"(?<=[A-Za-z])(\d{2})V", model + " " + ad)
    if not m:
        m = re.match(r"\s*(?:\d+\s*x\s*)?(\d+)(?:,0)?\s*V\b", _teknik(teknik, "akü gerilimi", "akü voltajı"))
    volt = f"{m.group(1)} V" if m else ""

    if aksesuar:
        if volt:
            ekle(VOLTAJ, volt)
        m = re.search(r"EXBA\s?18V-(\d+)", model + " " + ad, re.I)
        kap = _ah_yaz(UE._ah(m.group(1))) if m else ""
        if not kap:
            c = _teknik(teknik, "akü kapasitesi", "akü 1 kapasitesi")
            kap = _ah_yaz(re.sub(r"[^\d,.]", "", c)) if c else ""
        ekle(KAPASITE, kap)
        return out

    alet = re.search(r"makine|testere|taşlama|zımpara|alet|kırıcı|delici", low)
    if volt:
        ekle(GUC, AKULU)
        ekle(VOLTAJ, volt)
        if alet:
            sayi, kap = paket_bilgisi(uretici.get("kapsam"), u.get("kapsam") or "")
            ekle(PAKET, SET if sayi else SOLO)
            ekle(KAPASITE, kap)
    elif alet or _teknik(teknik, "nominal giriş gücü"):
        ekle(GUC, KABLOLU)
    if "taşlama" in low:
        ekle(DISK, _teknik(teknik, "disk çapı"))
    return out


def anahtar(s):
    """Mağazadaki ad / değerle eşleştirme anahtarı (büyük-küçük harf ve boşluk farkı yok sayılır)."""
    return re.sub(r"\s+", " ", ST.tr_lower(s or "")).strip()
