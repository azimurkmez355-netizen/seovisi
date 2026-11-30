# -*- coding: utf-8 -*-
"""Excel'den yeni ürün ekleme: tabloyu okur, denetler, üreticinin ürün sayfasından teknik veri, kutu içeriği ve öne çıkan
özellikleri çıkarır, ürün adını ve hedef kelimeyi kurar. Yalnızca hesaplar; mağazaya yazan kısım app.py'de
("yeni ürün ekleme" bölümü). Sadece Python standart kütüphanesi.

Excel: "Urunler" sayfası (başlık satırı + her satırda bir ürün) ve isteğe bağlı "Resimler" sayfası (stok kodu, sıra, tür, adres).
Sütunlar başlık adından tanınır (SUTUNLAR); soldaki ilk uyan sütun alınır."""
import html as _html
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO

import seo_text as ST

# ------------------------------------------------------------ Excel (xlsx) okuma

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
_M = "{%s}" % _NS["m"]


class TabloHatasi(ValueError):
    pass


def _sutun_no(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def xlsx_oku(veri):
    """xlsx dosyasının baytlarından {sayfa adı: [[hücre metni, ...], ...]}."""
    try:
        z = zipfile.ZipFile(BytesIO(veri))
        names = set(z.namelist())
        ss = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
                ss.append("".join(t.text or "" for t in si.iter(_M + "t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        out = {}
        for s in wb.find("m:sheets", _NS):
            hedef = rels.get(s.get("{%s}id" % _NS["r"]), "").lstrip("/")
            hedef = hedef if hedef.startswith("xl/") else "xl/" + hedef
            if hedef not in names:
                continue
            rows = []
            for row in ET.fromstring(z.read(hedef)).iter(_M + "row"):
                r = {}
                for c in row.findall("m:c", _NS):
                    v, ty = c.find("m:v", _NS), c.get("t")
                    if ty == "s" and v is not None:
                        val = ss[int(v.text)]
                    elif ty == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(_M + "t"))
                    else:
                        val = v.text if v is not None else ""
                    if c.get("r"):
                        r[_sutun_no(c.get("r"))] = (val or "").strip()
                if any(r.values()):
                    rows.append([r.get(i, "") for i in range(max(r) + 1)])
            out[s.get("name")] = rows
        return out
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError, IndexError) as e:
        raise TabloHatasi(f"Excel dosyası okunamadı ({str(e)[:80]}). Dosyayı .xlsx olarak kaydedip yeniden yükleyin.")


# ------------------------------------------------------------ tablo

# alan: başlıkta aranan parçalar (küçük harf). Soldaki ilk uyan sütun alınır.
SUTUNLAR = {
    "sku": ("stok kodu", "sku", "sipariş kodu"),
    "model": ("model",),
    "ad": ("ürün adı", "urun adi"),
    "barkod": ("barkod", "ean", "gtin"),
    "fiyat": ("fiyat",),
    "kapsam": ("kapsam", "paket içeriği", "teslimat"),
    "aciklama": ("açıklama", "aciklama"),
    "sayfa": ("sayfa url", "sayfa adresi", "ürün sayfası", "kaynak sayfa"),
}
RESIM_SUTUN = {"sku": ("stok kodu", "sku"), "sira": ("sıra", "sira"), "tur": ("tür", "tur"), "url": ("url", "adres")}


def _eslestir(baslik, tanim):
    low = [ST.tr_lower(b or "") for b in baslik]
    out = {}
    for alan, parcalar in tanim.items():
        for i, b in enumerate(low):
            if any(p in b for p in parcalar) and i not in out.values():
                out[alan] = i
                break
    return out


def ean_gecerli(e):
    """EAN-13 / EAN-8 kontrol hanesi doğru mu."""
    if not re.fullmatch(r"\d{8}|\d{13}", e or ""):
        return False
    d = [int(c) for c in e]
    agirlik = [1, 3] if len(d) == 13 else [3, 1]
    return (10 - sum(x * agirlik[i % 2] for i, x in enumerate(d[:-1])) % 10) % 10 == d[-1]


def sayi(s):
    """'1.240,50' / '1240.5' / '1240' → 1240.5; okunamazsa None."""
    s = re.sub(r"[^\d,.\-]", "", str(s or ""))
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _sayfa(sayfalar, *adlar):
    for ad, rows in sayfalar.items():
        if any(a in ST.tr_lower(ad) for a in adlar):
            return rows
    return None


def tablo(sayfalar, en_cok_resim=8):
    """Excel sayfalarından ürün listesi. Dönüş: (ürünler, hatalar). Her ürün: sira, sku, model, ad, barkod, fiyat, kapsam,
    aciklama, sayfa, resimler (en çok en_cok_resim; ölçü çizimi sonda), sorunlar (o satırın hataları)."""
    rows = _sayfa(sayfalar, "urun", "ürün") or next(iter(sayfalar.values()), None)
    if not rows or len(rows) < 2:
        raise TabloHatasi("Excel'de ürün satırı bulunamadı (ilk satır başlık olmalı).")
    col = _eslestir(rows[0], SUTUNLAR)
    eksik = [a for a in ("sku", "ad", "fiyat") if a not in col]
    if eksik:
        adlar = {"sku": "Stok Kodu", "ad": "Ürün Adı", "fiyat": "Fiyat"}
        raise TabloHatasi("Excel'de şu sütunlar bulunamadı: " + ", ".join(adlar[a] for a in eksik) + ".")

    resimler = {}
    rr = _sayfa(sayfalar, "resim", "görsel", "gorsel")
    if rr and len(rr) > 1:
        rc = _eslestir(rr[0], RESIM_SUTUN)
        if "sku" in rc and "url" in rc:
            for r in rr[1:]:
                g = lambda a: r[rc[a]] if a in rc and rc[a] < len(r) else ""   # noqa: E731
                sku, url = re.sub(r"\s+", "", g("sku")).upper(), g("url")
                if sku and url.startswith("https://"):
                    resimler.setdefault(sku, []).append((sayi(g("sira")) or 0, g("tur"), url))

    urunler, hatalar = [], []
    gorulen_sku, gorulen_barkod = {}, {}
    for n, r in enumerate(rows[1:], start=2):
        g = lambda a: r[col[a]] if a in col and col[a] < len(r) else ""   # noqa: E731
        sku = re.sub(r"\s+", "", g("sku")).upper()
        if not sku and not g("ad"):
            continue
        u = {"sira": n, "sku": sku, "model": re.sub(r"\s+", " ", g("model")).strip(), "ad": re.sub(r"\s+", " ", g("ad")).strip(),
             "barkod": re.sub(r"\s+", "", g("barkod")), "fiyat": sayi(g("fiyat")), "kapsam": g("kapsam"),
             "aciklama": g("aciklama"), "sayfa": g("sayfa") if g("sayfa").startswith("https://") else "", "sorunlar": []}
        if not re.fullmatch(r"[0-9A-Z][0-9A-Z.\-_/]{2,39}", sku):
            u["sorunlar"].append("stok kodu boş ya da geçersiz")
        elif sku in gorulen_sku:
            u["sorunlar"].append(f"stok kodu {gorulen_sku[sku]}. satırda da var")
        if u["barkod"]:
            if not ean_gecerli(u["barkod"]):
                u["sorunlar"].append("barkodun kontrol hanesi yanlış")
            elif u["barkod"] in gorulen_barkod:
                u["sorunlar"].append(f"barkod {gorulen_barkod[u['barkod']]}. satırda da var")
        if not u["fiyat"] or u["fiyat"] <= 0:
            u["sorunlar"].append("fiyat yok")
        if not u["ad"]:
            u["sorunlar"].append("ürün adı yok")
        gorulen_sku.setdefault(sku, n)
        if u["barkod"]:
            gorulen_barkod.setdefault(u["barkod"], n)
        liste = sorted(resimler.get(sku, []), key=lambda x: (_cizim(x[1], x[2]), x[0]))
        u["resimler"] = [x[2] for x in liste][:en_cok_resim]
        if u["sorunlar"]:
            hatalar.append(f"{n}. satır ({sku or '?'}): " + ", ".join(u["sorunlar"]) + ".")
        urunler.append(u)
    if not urunler:
        raise TabloHatasi("Excel'de ürün satırı bulunamadı.")
    return urunler, hatalar


def _cizim(tur, url):
    """Ölçü çizimi resimleri sona."""
    return 1 if re.search(r"dimension|drawing|ölçü|cizim|çizim", (tur or "") + " " + (url or ""), re.I) else 0


# ------------------------------------------------------------ üreticinin ürün sayfası

def _metin(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    return re.sub(r"[\s​ ]+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _bolum(h, baslik_rx):
    """Akordeon bölümünün içeriği (başlığı baslik_rx'e uyan)."""
    for m in re.finditer(r'aria-controls="(content-[^"]+)"[^>]*>\s*<span class="m-gt-accordion__title">\s*([^<]+?)\s*<', h):
        if re.search(baslik_rx, m.group(2), re.I):
            i = h.find(f'id="{m.group(1)}"')
            if i < 0:
                return ""
            j = h.find("m-gt-accordion__trigger", i)
            j = h.rfind("<", i, j) if j > 0 else i + 200_000      # sonraki bölümün açılmamış etiketi alınmasın
            return h[i: j]
    return ""


_TURKCE = re.compile(r"[çğıöşüÇĞİÖŞÜ]|\b(ve|ile|için|bir|daha)\b", re.I)
_INGILIZCE = re.compile(r"\b(the|and|with|for|your|of)\b", re.I)
# teknik veride yazılmayan satırlar (ölçüm belirsizliği, gürültü ve titreşim ayrıntıları)
_TEKNIK_ATLA = re.compile(r"belirsizlik|titreşim|gürültü|ses (gücü|basınç)|emisyon|\bK\b$", re.I)


def uretici_oku(h, sku=""):
    """Bosch Professional ürün sayfasından: gtin (barkod), ad, teknik [(ad, değer)], kapsam [madde], ozellik [madde],
    resimler [adres]. Bulunamayan alan boş kalır."""
    out = {"gtin": "", "ad": "", "teknik": [], "kapsam": [], "ozellik": [], "resimler": []}
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S):
        try:
            j = json.loads(m.group(1))
        except ValueError:
            continue
        for o in j if isinstance(j, list) else [j]:
            if isinstance(o, dict) and o.get("@type") == "Product":
                out["gtin"] = str(o.get("gtin13") or o.get("gtin") or "")
                out["ad"] = _metin(str(o.get("name") or ""))
                im = o.get("image")
                out["resimler"] = [x for x in (im if isinstance(im, list) else [im] if im else []) if isinstance(x, str)]

    # teknik veriler: tablolar; alt başlık satırı grubu, diğer satırlar ad / değer
    tek = _bolum(h, r"^teknik veriler")
    grup = ""
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tek, re.S):
        th = re.findall(r"<th[^>]*>(.*?)</th>", tr, re.S)
        td = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if th and not td:
            grup = _metin(th[0]).rstrip(":")
            continue
        if th and td:
            ad, deger = _metin(th[0]).rstrip("*: ").strip(), _metin(td[0])
            if not ad or not deger or _TEKNIK_ATLA.search(ad) or _TEKNIK_ATLA.search(grup):
                continue
            out["teknik"].append((ad, deger))

    # kutu içeriği: varyant seçicide bu ürünün kartı (data-filter-value="sel-<kod>"; "Bu varyanta dahil" maddeleri)
    kod = re.sub(r"\s+", "", sku or "").upper()
    i = h.find(f'data-filter-value="sel-{kod}"') if kod else -1
    if i >= 0:
        m = re.search(r'class="m-expert-upselling-varianten__carrousel-item[ "]', h[i:])
        kart = h[i: i + m.start() if m else i + 30_000]
        out["kapsam"] = [_metin(x) for x in re.findall(r'class="subHeadline-text">(.*?)</span>', kart, re.S)]

    # öne çıkan özellikler: numaralı "Başlık: açıklama" maddeleri; Türkçe olmayanlar atılır
    oz = _metin(_bolum(h, r"öne çıkan özellik"))
    for m in re.finditer(r"(?:^|\s)\d\s+([^:]{3,70}?)\s*:\s*(.+?)(?=\s\d\s+[^:]{3,70}?\s*:|$)", oz):
        bas, acik = m.group(1).strip(" :​"), m.group(2).strip(" .​")
        if _INGILIZCE.search(bas + " " + acik) or not _TURKCE.search(bas + " " + acik):
            continue
        out["ozellik"].append((bas, acik))
    return out


def ozellik_kisa(bas, acik, sinir=90):
    """Üreticinin özellik cümlesinin kısa hâli: başlık ve açıklamanın ilk bölümü (metin olduğu gibi kopyalanmaz)."""
    ilk = re.split(r",\s|;\s|\s–\s|\.\s", acik)[0].strip(" .")
    if len(ilk) > sinir:                       # yarım kalan cümle son "ve"den kesilir
        ilk = ilk[:sinir].rsplit(" ", 1)[0]
        if " ve " in ilk:
            ilk = ilk.rsplit(" ve ", 1)[0]
    bas = bas[:1].upper() + bas[1:]
    return f"{bas}: {ilk}" if ilk else bas


def kapsam_temiz(maddeler):
    """Kutu içeriği maddeleri: yedek parça numaraları atılır, '2 x' → '2x'."""
    out = []
    for x in maddeler:
        x = re.sub(r"\s*\((yedek parça|sipariş) numarası[^)]*\)", "", x, flags=re.I)
        x = re.sub(r"\b(\d)\s+x\s+", r"\1x ", x).strip(" ,")
        if x and x not in out:
            out.append(x)
    return out


# ------------------------------------------------------------ ad ve hedef kelime

_HEPSI_BUYUK = re.compile(r"^[A-ZÇĞİÖŞÜ0-9\-/]{2,}$")


def _buyuk_bas(w):
    if not w or _HEPSI_BUYUK.match(w) or re.search(r"\d", w) or w[0] in "(°":
        return w
    return {"i": "İ", "ı": "I"}.get(w[0], w[0].upper()) + w[1:]


def tur_adi(ad, model, ek_akulu=True):
    """Ürün türü: üretici adından marka / seri ve model atılır, kelimeler büyük harfle başlar.
    'EXPERT EXSR18V-90 Akülü Delme/Vidalama Makinesi' → 'Akülü Delme Vidalama Makinesi'."""
    t = re.sub(r"^\s*EXPERT\s+", "", ad or "", flags=re.I)
    if model:
        t = re.sub(r"\s*" + re.escape(model) + r"\s*", " ", t, count=1, flags=re.I)
    t = re.sub(r"(?<=[^\W\d_])[/\-](?=[^\W\d_])", " ", t)
    t = re.sub(r"\bmakineleri\b", "makinesi", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -")
    t = " ".join(_buyuk_bas(w) for w in t.split())
    t = re.sub(r"\bPlus\b|\bplus\b", "Plus", t)
    if ek_akulu and re.search(r"18V|12V|36V", model or "") and "akülü" not in ST.tr_lower(t) \
            and re.search(r"makine|testere|taşlama|zımpara", ST.tr_lower(t)):
        t = "Akülü " + t
    return t


def _ah(x):
    x = x.replace(",", ".")
    if "." not in x and len(x) >= 2:          # EXBA18V-40 → 4.0, EXBA18V-150 → 15.0
        x = f"{int(x) / 10:.1f}"
    return x


def ek_etiket(kapsam, kardes_var):
    """Aynı modelin birden çok hâli varsa ayırt edici kısa ek: 'Solo' ya da '2x4.0 Ah Set'."""
    if not kardes_var:
        return ""
    k = kapsam or ""
    m = re.search(r"(\d)\s*x\s*(?:EXBA|GBA)\s?18V[\s\-]?(\d+(?:[.,]\d)?)", k, re.I)
    if m:
        return f"{m.group(1)}x{_ah(m.group(2))} Ah Set"
    if re.match(r"\s*solo", k, re.I):
        return "Solo"
    return ""


def ad_ve_kelime(u, onek="", kardes_var=False, kelime_sinir=55):
    """Ürünün mağazadaki adı ve hedef kelimesi. Ad: '<önek> <model> <tür> <ek> <stok kodu>'; hedef kelime adın içinde
    geçen '<model> <tür> [ek]' (en çok kelime_sinir karakter)."""
    model, ad = u.get("model") or "", u.get("ad") or ""
    if re.match(r"(?i)set\s", model):                       # başlangıç setleri: 'Set 2x EXBA18V-40 + GAL 12V/18V-80'
        icerik = re.sub(r"(?i)^set\s+", "", model).strip()
        ilk = icerik.split("+")[0].strip()
        kelime = f"Başlangıç Seti {ilk} Akü"
        tam = f"Başlangıç Seti {ilk} Akü + {icerik.split('+', 1)[1].strip()} Şarj Cihazı" if "+" in icerik else kelime
    else:
        tur = tur_adi(ad, model)
        if re.search(r"akü grubu", ST.tr_lower(tur)):
            m = re.search(r"(\d+(?:[.,]\d)?)\s*Ah", u.get("kapsam") or "", re.I)
            tur = f"18V {m.group(1).replace(',', '.')} Ah Akü" if m else "Akü"
        ek = ek_etiket(u.get("kapsam"), kardes_var)
        temel = f"{model} {tur}".strip() if model and ST.tr_lower(model) not in ST.tr_lower(tur) else tur
        kelime = f"{temel} {ek}".strip()
        if len(kelime) > kelime_sinir:
            kelime = temel
        tam = f"{temel} {ek}".strip()
    kelime = re.sub(r"\s*\([^)]*\)", "", kelime).strip()       # parantez hedef kelimede sorun çıkarır (adda kalır)
    if len(kelime) > kelime_sinir:
        kelime = kelime[:kelime_sinir].rsplit(" ", 1)[0]
    adi =re.sub(r"\s+", " ", f"{onek} {tam} {u.get('sku') or ''}").strip()
    return adi, kelime


_AKU_RX = re.compile(r"(\d+)\s*x\s*(?:(?:EXBA|GBA)\s?18\s?V(?:-(\d+)|\s+(\d+(?:[.,]\d)?)\s*Ah)|akü\s*(\d+(?:[.,]\d)?)\s*Ah)", re.I)


# kutu içeriğinde yalnızca koduyla geçen parçalar
_KOD_ADI = {"MH 1": "Mıknatıslı askı (MH 1)", "MS 90": "Ölçüm kabloları (MS 90)"}


def ana_urun_satiri(u, kelime=""):
    """Kutu içeriğindeki ürünün kendisi ('EXSB18V-90 Darbeli Delme Vidalama Makinesi'). Satır hedef kelimeyi içermez
    (açıklama üreticisi hedef kelimeli maddeleri atar ve yoğunluğu kendisi ayarlar). Akü, şarj cihazı ve setlerde yok."""
    model = u.get("model") or ""
    if not model or re.match(r"(?i)set\s", model):
        return ""
    tur = tur_adi(u.get("ad"), model)
    if re.search(r"\bakü\b|akü grubu", ST.tr_lower(tur)):
        return ""
    kw = ST.tr_lower(kelime)
    for aday in (f"{model} {tur}", f"{model} {re.sub(r'(?i)^akülü ', '', tur)}", f"1 Adet {model}"):
        if not kw or kw not in ST.tr_lower(aday):
            return aday
    return ""


def kapsam_sade(maddeler, ana="", akusuz=False):
    """Kutu içeriğinin müşteri için sade hâli: taşıma çantası, ürünün kendisi, '2 Adet 4.0 Ah Akü', şarj cihazı, diğer parçalar.
    Çanta eklentileri, karton kutu ve parça numaraları atılır. akusuz: akü ve şarj cihazı olmadığı yazılır (solo)."""
    canta, akuler, sarj, diger = False, [], False, []
    for x in kapsam_temiz(maddeler):
        low = ST.tr_lower(x)
        if re.search(r"eklenti|karton|poster|^solo\b|başlangıç seti|sertifika", low):
            continue
        if re.search(r"l-?boxx|çanta|taşıma", low):
            canta = True
            continue
        m = _AKU_RX.search(x)
        if m:
            cap = _ah(m.group(2)) if m.group(2) else (m.group(3) or m.group(4)).replace(",", ".")
            akuler.append(f"{m.group(1)} Adet {cap} Ah Akü")
            continue
        m = re.match(r"(?i)^BA\s+(\d+(?:[.,]\d)?)\s*V\s+(\d+(?:[.,]\d)?)\s*Ah", x)     # ölçüm aletlerinin küçük aküsü
        if m:
            akuler.append(f"1 Adet {m.group(1).replace(',', '.')}V {m.group(2).replace(',', '.')} Ah Akü")
            continue
        if re.search(r"\bgal\b|exal|şarj", low):
            sarj = True
            continue
        x = re.sub(r"\s+Professional\b", "", x).strip()
        x = _KOD_ADI.get(x, x)
        if re.fullmatch(r"[A-Z0-9/\-]+", x) and "/" in x:   # yalnızca kod ('EXWS/EXWX18V-15S/PS'): müşteriye bilgi vermez
            continue
        x = re.sub(r"\s*\([^()]*ayrı biçimde temin edilebilir[^()]*\)", "", x)   # ayrıca satılan set notu
        x = re.sub(r"^(\d+)x\s+", r"\1 Adet ", x)
        diger.append(x[:1].upper() + x[1:])
    out = (["Taşıma Çantası"] if canta else []) + ([ana] if ana else []) + akuler + (["Şarj Cihazı"] if sarj else []) + diger
    if akusuz and not akuler:
        out.append("Akü ve şarj cihazı dahil değildir")
    return out


def kaynak_aciklama(u, uretici, kelime=""):
    """Açıklama üreticisine (seo_machine.build_machine_seo) verilecek kaynak HTML: öne çıkan özellikler, teknik özellikler,
    paket içeriği (sade hâli, kapsam_sade). Bilgi yalnızca üreticinin sayfasından ve Excel'den; uydurma değer yok."""
    e = lambda s: _html.escape(s, quote=False)   # noqa: E731
    parca = []
    oz = [ozellik_kisa(b, a) for b, a in (uretici or {}).get("ozellik", [])][:6]
    if oz:
        parca.append("<h2>Öne Çıkan Özellikler</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in oz) + "</ul>")
    tek = [(a, d) for a, d in (uretici or {}).get("teknik", []) if len(a) + len(d) < 150][:16]
    if tek:
        parca.append("<h2>Teknik Özellikler</h2><ul>" + "".join(f"<li>{e(a)}: {e(d)}</li>" for a, d in tek) + "</ul>")
    kap = (uretici or {}).get("kapsam") or []
    if not kap:                                      # üretici sayfasında yoksa Excel'deki kapsam
        k = re.sub(r"\(.*?\)", "", u.get("kapsam") or "")
        kap = [x.strip() for x in re.split(r",|\+", k) if x.strip()]
        m = re.match(r"(?i)set\s+(.+)", u.get("model") or "")
        if m:
            kap = [x.strip() for x in m.group(1).split("+")] + kap
    solo = bool(re.match(r"\s*solo", u.get("kapsam") or "", re.I)) and bool(re.search(r"18V|12V", u.get("model") or ""))
    kap = kapsam_sade(kap, ana_urun_satiri(u, kelime), akusuz=solo)
    if kap:
        parca.append("<h2>Paket İçeriği</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in kap[:15]) + "</ul>")
    return "\n".join(parca)
