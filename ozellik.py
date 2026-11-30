# -*- coding: utf-8 -*-
"""Ürün özellikleri (Ideasoft "Ürün Özellikleri": kategori sayfasındaki filtre bloğu ve ürün sayfasındaki özellik tablosu).
Yalnızca hesaplar; mağazaya yazma app.py'de ("ürün özellikleri" bölümü).

Kaynak: üreticinin ürün sayfasındaki teknik veriler (urun_ekle.uretici_oku) ve Excel satırı. Her ürünün özellikleri
[(ad, değer)] listesidir; adlar ve değerler üreticinin yazdığı gibi kalır (aynı üreticinin bütün ürünlerinde aynı yazım),
yalnızca boşluklar sadeleşir. Filtrede işe yaramayacak kadar uzun değerler alınmaz.

Ideasoft'ta bir ürünün tek özellik grubu olur; bütün özellikler aynı grubun altındaki adlara (spec_names) ve onların
değerlerine (spec_values) bağlanır.
"""
import re

import seo_text as ST
import urun_ekle as UE

AD_EN_COK = 60          # özellik adı (filtre başlığı)
DEGER_EN_COK = 60       # özellik değeri (filtre seçeneği); uzunu filtrede okunmaz, alınmaz
EN_COK = 40             # bir üründe en çok özellik

# Üreticinin teknik verisinden önce gelen, ürün adından ve kutu içeriğinden çıkarılan özellikler
SERI, TUR, PAKET, PAKET_AKU = "Seri", "Ürün Türü", "Paket", "Pakette Akü"


def _sade(s):
    return re.sub(r"\s+", " ", str(s or "")).strip(" :;,")


def _akulu_alet(teknik, tur):
    """Akü ile çalışan alet mi (akünün ve şarj cihazının kendisi değil)."""
    low = ST.tr_lower(tur)
    if re.search(r"\bakü\b|akü grubu|şarj cihazı|başlangıç seti", low):
        return False
    return any(re.match(r"akü gerilimi|akü voltajı", ST.tr_lower(a)) for a, _ in teknik)


def paket_bilgisi(kapsam_maddeleri, kapsam_metni=""):
    """Kutu içeriğindeki aküler: '2 x 4,0 Ah' ya da ''."""
    sayi, kap = 0, set()
    for x in list(kapsam_maddeleri or []) + ([kapsam_metni] if kapsam_metni else []):
        for m in UE._AKU_RX.finditer(x or ""):
            c = UE._ah(m.group(2)) if m.group(2) else (m.group(3) or m.group(4) or "").replace(",", ".")
            sayi = max(sayi, int(m.group(1)))
            kap.add(c)
    if not sayi or len(kap) != 1:
        return ""
    return f"{sayi} x {kap.pop().replace('.', ',')} Ah"


def cikar(u, uretici):
    """Bir ürünün özellikleri [(ad, değer)]. u: Excel satırı (urun_ekle.tablo), uretici: urun_ekle.uretici_oku sonucu."""
    teknik = [(_sade(a), _sade(d)) for a, d in (uretici or {}).get("teknik") or []]
    out, gorulen = [], set()

    def ekle(ad, deger):
        ad, deger = _sade(ad), _sade(deger)
        key = ST.tr_lower(ad)
        if not ad or not deger or key in gorulen or len(ad) > AD_EN_COK or len(deger) > DEGER_EN_COK:
            return
        gorulen.add(key)
        out.append((ad, deger))

    model, ad = u.get("model") or "", u.get("ad") or ""
    if re.match(r"(?i)\s*expert\b", (uretici or {}).get("ad") or ad) or re.match(r"(?i)EX[A-Z]{2}\d", model):
        ekle(SERI, "Expert")
    tur = "Başlangıç Seti" if re.match(r"(?i)set\s", model) else UE.tur_adi(ad, model)
    ekle(TUR, tur)
    if _akulu_alet(teknik, tur):
        aku = paket_bilgisi((uretici or {}).get("kapsam"), u.get("kapsam") or "")
        ekle(PAKET, "Akü ve Şarj Cihazlı Set" if aku else "Solo (Akü ve Şarj Cihazı Hariç)")
        if aku:
            ekle(PAKET_AKU, aku)
    for a, d in teknik:
        ekle(a, d)
    return out[:EN_COK]


def anahtar(s):
    """Mağazadaki ad / değerle eşleştirme anahtarı (büyük-küçük harf ve boşluk farkı yok sayılır)."""
    return re.sub(r"\s+", " ", ST.tr_lower(s or "")).strip()
