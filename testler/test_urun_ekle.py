"""Excel'den ürün ekleme: tablo okuma ve denetimi, üretici sayfasından bilgi çıkarma, ad / hedef kelime, kaynak açıklama
(urun_ekle.py; yalnızca hesaplar). Mağazaya yazan kısmın testleri test_yazma_guvenligi.py içinde (UrunEkleme)."""
import os
import sys
import unittest
import zipfile
from io import BytesIO
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import urun_ekle as UE  # noqa: E402
import ozellik as OZ  # noqa: E402


def xlsx(sayfalar):
    """Sayfalar ({ad: [[hücre, ...], ...]}) için en küçük xlsx dosyası (satır içi metin hücreleri)."""
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        sheets, rels = [], []
        for i, (ad, rows) in enumerate(sayfalar.items(), start=1):
            sheets.append(f'<sheet name="{escape(ad)}" sheetId="{i}" r:id="rId{i}"/>')
            rels.append(f'<Relationship Id="rId{i}" Type="worksheet" Target="worksheets/sheet{i}.xml"/>')
            xml = []
            for n, row in enumerate(rows, start=1):
                cells = "".join(f'<c r="{chr(65 + k)}{n}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
                                for k, v in enumerate(row))
                xml.append(f'<row r="{n}">{cells}</row>')
            z.writestr(f"xl/worksheets/sheet{i}.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       f'<sheetData>{"".join(xml)}</sheetData></worksheet>')
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   f'<sheets>{"".join(sheets)}</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'{"".join(rels)}</Relationships>')
    return buf.getvalue()


BASLIK = ["Stok Kodu (SKU)", "Model", "Bosch TR Ürün Adı", "Barkod (EAN-13)", "PDF Fiyat (EUR)", "Teslimat Kapsamı (PDF)",
          "Bosch TR Açıklama", "Bosch TR Sayfa URL", "Hırdavatalalım Barkod", "Hırdavatalalım Fiyat (TL)"]
SATIRLAR = [
    ["06019R2100", "EXSR18V-90", "EXPERT EXSR18V-90 Akülü Delme/Vidalama Makinesi", "4053423619324", "260", "Solo, L-BOXX 162",
     "", "https://uretici.example/p/06019R2100", "", ""],
    ["06019R2101", "EXSR18V-90", "EXPERT EXSR18V-90 Akülü Delme/Vidalama Makinesi", "4053423619331", "500",
     "2x EXBA18V-40, GAL 18V-40, L-BOXX 162", "", "https://uretici.example/p/06019R2101", "4053423619331", "26.400,00"],
    ["1 600 A03 6ZB", "EXBA18V-80", "EXPERT EXBA18V-80 Akü Grubu", "4053423341058", "250", "1x akü 8.0Ah", "", "", "", ""],
]
RESIMLER = [["Stok Kodu", "Model", "Sıra", "Resim Türü", "Resim URL"],
            ["06019R2100", "EXSR18V-90", "1", "dimensional-drawing-image", "https://uretici.example/olcu.png"],
            ["06019R2100", "EXSR18V-90", "2", "application-image", "https://uretici.example/a.png"],
            ["06019R2100", "EXSR18V-90", "3", "application-image", "https://uretici.example/b.png"]]


def ornek_excel(satirlar=SATIRLAR):
    return xlsx({"Urunler": [BASLIK] + satirlar, "Resimler": RESIMLER})


URETICI = """<html><script type="application/ld+json">{"@type":"Product","name":"EXPERT EXSR18V-90","gtin13":"4053423619324",
"image":["https://uretici.example/r1.png"]}</script>
<div class="m-expert-upselling-varianten__carrousel-item  chosen" data-filter-value="sel-06019R2100">
 <span class="subHeadline-text">L-BOXX 136</span><span class="subHeadline-text">Yağlama tüpü (yedek parça numarası 1 615 430 010)</span></div>
<div class="m-expert-upselling-varianten__carrousel-item " data-filter-value="sel-06019R2101">
 <span class="subHeadline-text">2 x EXBA18V-40</span></div>
<button type="button" class="m-gt-accordion__trigger" aria-controls="content-A" id="a-A" > <span class="m-gt-accordion__title"> Ürünün öne çıkan özellikleri <i></i></span></button>
<div id="content-A"><p>1</p><p>Güçlü ve Çok Yönlü:</p><p>Güçlü kömürsüz motor, 36/65 Nm tork ve 2.100 dev/dak</p>
 <p>2</p><p>SMART FUNCTIONS:</p><p>Contours and sharpen for the best image</p></div>
<button type="button" class="m-gt-accordion__trigger" aria-controls="content-B" id="a-B" > <span class="m-gt-accordion__title"> Teknik veriler </span></button>
<div id="content-B"><table><tr><th>Ek veriler</th></tr><tr><th>Akü gerilimi*</th><td>18,0 V</td></tr>
 <tr><th>Titreşim emisyon değeri ah</th><td>2 m/s²</td></tr><tr><th>Tork kademeleri</th><td>21</td></tr></table></div>
<button type="button" class="m-gt-accordion__trigger" aria-controls="content-C" id="a-C" > <span class="m-gt-accordion__title"> İndirmeler </span></button>
</html>"""


class Tablo(unittest.TestCase):
    def test_excel_okunur_ve_denetlenir(self):
        urunler, hatalar = UE.tablo(UE.xlsx_oku(ornek_excel()))
        self.assertEqual(hatalar, [])
        self.assertEqual([u["sku"] for u in urunler], ["06019R2100", "06019R2101", "1600A036ZB"])   # boşluklar atılır
        u = urunler[1]
        self.assertEqual((u["barkod"], u["fiyat"], u["sayfa"]), ("4053423619331", 500.0, "https://uretici.example/p/06019R2101"))
        # ölçü çizimi sona alınır; Hırdavatalalım sütunları ana veriyle karışmaz
        self.assertEqual(urunler[0]["resimler"], ["https://uretici.example/a.png", "https://uretici.example/b.png",
                                                  "https://uretici.example/olcu.png"])
        self.assertEqual(UE.tablo(UE.xlsx_oku(ornek_excel()), en_cok_resim=1)[0][0]["resimler"], ["https://uretici.example/a.png"])

    def test_hatali_satirlar_bildirilir(self):
        bozuk = [r[:] for r in SATIRLAR]
        bozuk[0][3] = "4053423619325"          # kontrol hanesi yanlış
        bozuk[1][0] = "06019R2100"             # aynı stok kodu
        bozuk[2][4] = ""                       # fiyat yok
        urunler, hatalar = UE.tablo(UE.xlsx_oku(ornek_excel(bozuk)))
        self.assertEqual(len(hatalar), 3)
        self.assertIn("kontrol hanesi", urunler[0]["sorunlar"][0])
        self.assertIn("2. satırda da var", urunler[1]["sorunlar"][0])
        self.assertEqual(urunler[2]["sorunlar"], ["fiyat yok"])

    def test_bozuk_dosya_ve_eksik_sutun(self):
        with self.assertRaises(UE.TabloHatasi):
            UE.xlsx_oku(b"bu bir excel degil")
        with self.assertRaises(UE.TabloHatasi):
            UE.tablo(UE.xlsx_oku(xlsx({"Urunler": [["Model", "Barkod"], ["X", "1"]]})))

    def test_ean_ve_sayi(self):
        self.assertTrue(UE.ean_gecerli("4053423619324"))
        self.assertFalse(UE.ean_gecerli("4053423619325"))
        self.assertTrue(UE.ean_gecerli("96385074"))
        self.assertEqual((UE.sayi("26.400,00"), UE.sayi("1240.5"), UE.sayi("€ 389")), (26400.0, 1240.5, 389.0))


class Uretici(unittest.TestCase):
    def test_sayfadan_bilgiler(self):
        u = UE.uretici_oku(URETICI, "06019R2100")
        self.assertEqual(u["gtin"], "4053423619324")
        self.assertEqual(u["teknik"], [("Akü gerilimi", "18,0 V"), ("Tork kademeleri", "21")])     # titreşim atlanır
        self.assertEqual(u["kapsam"], ["L-BOXX 136", "Yağlama tüpü (yedek parça numarası 1 615 430 010)"])
        self.assertEqual(UE.uretici_oku(URETICI, "06019R2101")["kapsam"], ["2 x EXBA18V-40"])     # her ürün kendi kartı
        self.assertEqual([b for b, _ in u["ozellik"]], ["Güçlü ve Çok Yönlü"])                    # İngilizce madde atılır

    def test_kaynak_aciklama(self):
        u = UE.tablo(UE.xlsx_oku(ornek_excel()))[0][0]
        h = UE.kaynak_aciklama(u, UE.uretici_oku(URETICI, u["sku"]))
        self.assertIn("<li>Güçlü ve Çok Yönlü: Güçlü kömürsüz motor</li>", h)        # kısa hâli, cümlenin tamamı değil
        self.assertIn("<li>Akü gerilimi: 18,0 V</li>", h)
        self.assertNotIn("yedek parça", h)
        # kutu içeriği sade: çanta, ürünün kendisi, parçalar; solo üründe akü ve şarj cihazı olmadığı yazılır
        self.assertIn("<h2>Paket İçeriği</h2><ul><li>Taşıma Çantası</li><li>EXSR18V-90 Akülü Delme Vidalama Makinesi</li>"
                      "<li>Yağlama tüpü</li><li>Akü ve şarj cihazı dahil değildir</li></ul>", h)
        # üretici sayfası yoksa kutu içeriği Excel'den; ürün satırı hedef kelimeyi içermez
        h2 = UE.kaynak_aciklama(dict(u, kapsam="Solo, L-BOXX 162"), {}, "EXSR18V-90 Akülü Delme Vidalama Makinesi")
        self.assertIn("<li>Taşıma Çantası</li><li>EXSR18V-90 Delme Vidalama Makinesi</li>", h2)
        self.assertNotIn("Solo", h2)

    def test_setin_kutu_icerigi(self):
        k = UE.kapsam_sade(["L-BOXX 136", "1/1 L-BOXX eklentisi, alet", "2 x EXBA18V-40",
                            "Hızlı şarj cihazı GAL 18V-40 Professional", "Derinlik mesnedi"],
                           "EXSB18V-90 Darbeli Delme Vidalama Makinesi")
        self.assertEqual(k, ["Taşıma Çantası", "EXSB18V-90 Darbeli Delme Vidalama Makinesi", "2 Adet 4.0 Ah Akü",
                             "Şarj Cihazı", "Derinlik mesnedi"])
        self.assertEqual(UE.kapsam_sade(["1x GBA 18V 2,0Ah", "Şarj cihazı GAL 18V-20", "MH 1"]),
                         ["1 Adet 2.0 Ah Akü", "Şarj Cihazı", "Mıknatıslı askı (MH 1)"])


class AdVeKelime(unittest.TestCase):
    def u(self, model, ad, kapsam="", sku="X1"):
        return {"model": model, "ad": ad, "kapsam": kapsam, "sku": sku}

    def test_solo_ve_set_ayrilir(self):
        ad, kw = UE.ad_ve_kelime(self.u("EXSR18V-90", "EXPERT EXSR18V-90 Akülü Delme/Vidalama Makinesi", "Solo, L-BOXX", "06019R2100"),
                                 "Bosch Expert", True)
        self.assertEqual(ad, "Bosch Expert EXSR18V-90 Akülü Delme Vidalama Makinesi Solo 06019R2100")
        self.assertEqual(kw, "EXSR18V-90 Akülü Delme Vidalama Makinesi Solo")
        ad, kw = UE.ad_ve_kelime(self.u("EXSR18V-90", "EXPERT EXSR18V-90 Akülü Delme/Vidalama Makinesi",
                                        "2x EXBA18V-40, GAL 18V-40", "06019R2101"), "Bosch Expert", True)
        self.assertEqual(kw, "EXSR18V-90 Akülü Delme Vidalama Makinesi 2x4.0 Ah Set")
        self.assertIn(kw, ad)
        # tek hâli olan modelde ek yok
        self.assertEqual(UE.ad_ve_kelime(self.u("EXBH18V-45", "EXPERT EXBH18V-45 Akülü SDS max Kırıcı-Delici", "Solo"), "", False)[1],
                         "EXBH18V-45 Akülü SDS Max Kırıcı Delici")

    def test_hedef_kelime_adda_gecer_ve_kisa(self):
        ornekler = [self.u("EXSB18V-150", "EXPERT EXSB18V-150 Akülü darbeli delme/vidalama makineleri", "2x EXBA18V-80, GAL"),
                    self.u("EXNH18V-90MR", "EXPERT EXNH18V-90MR Akülü Çerçeve Çivi Çakma Makinesi (21°)"),
                    self.u("Set 2x EXBA18V-40 + GAL 12V/18V-80", "2x EXBA18V-40 + GAL 12V/18V-80 Başlangıç seti"),
                    self.u("EXBA18V-80", "EXPERT EXBA18V-80 Akü Grubu", "1x akü 8.0Ah")]
        for x in ornekler:
            ad, kw = UE.ad_ve_kelime(x, "Bosch Expert", True)
            self.assertIn(kw, ad)
            self.assertLessEqual(len(kw), 55)
            self.assertNotIn("(", kw)
        self.assertEqual(UE.ad_ve_kelime(ornekler[2], "Bosch Expert")[1], "Başlangıç Seti 2x EXBA18V-40 Akü")
        self.assertEqual(UE.ad_ve_kelime(ornekler[3], "Bosch Expert")[1], "EXBA18V-80 18V 8.0 Ah Akü")

    def test_akulu_eklenir(self):
        self.assertEqual(UE.tur_adi("EXPERT EXWS18V-15S Taşlama Makinesi", "EXWS18V-15S"), "Akülü Taşlama Makinesi")
        self.assertEqual(UE.tur_adi("EXPERT EXWS20-125SB Taşlama Makinesi", "EXWS20-125SB"), "Taşlama Makinesi")
        self.assertEqual(UE.tur_adi("EXPERT EXLL18V-120-33CG Çizgi Lazeri", "EXLL18V-120-33CG"), "Çizgi Lazeri")


class Ozellik(unittest.TestCase):
    """Filtre özellikleri: az, sade ve ürünler arasında ayırt edici; teknik tablo filtreye girmez."""

    def oz(self, ad, model, teknik=(), kapsam=()):
        return dict(OZ.cikar({"ad": ad, "model": model}, {"ad": ad, "teknik": list(teknik), "kapsam": list(kapsam)}))

    def test_akulu_set(self):
        o = self.oz("EXPERT EXSR18V-90 Akülü Delme/Vidalama Makinesi", "EXSR18V-90",
                    [("Akü gerilimi", "18,0 V"), ("Tork kademeleri", "21"), ("Mandren tipi", "Anahtarsız")],
                    ["2 x EXBA 18V 4.0Ah akü", "1 x EXAL18V-160 şarj cihazı"])
        self.assertEqual(o, {"Seri": "Expert", "Ürün Türü": "Delme Vidalama Makinesi", "Güç Kaynağı": "Akülü",
                             "Voltaj": "18 V", "Paket": "Akü ve Şarj Cihazlı Set", "Akü Kapasitesi": "4,0 Ah",
                             "Akü Sayısı": "2 Adet"})

    def test_ture_gore_temel_teknik_degerler_sade(self):
        o = self.oz("EXPERT EXSR18V-150 Akülü Delme/Vidalama Makinesi", "EXSR18V-150",
                    [("Akü gerilimi", "18,0 V"), ("Tork (yumuşak/sert/maks.)", "84/100/150 Nm"),
                     ("Mandren çapı, min./maks.", "1,5 / 13 mm"), ("Tork kademeleri", "25"), ("BITURBO", "Evet")])
        self.assertEqual((o["Maks. Tork"], o["Mandren Çapı"]), ("150 Nm", "13 mm"))
        self.assertNotIn("Tork kademeleri", o)
        k = self.oz("EXPERT EXDX18V-210 Darbeli Somun Sıkma Makinesi", "EXDX18V-210",
                    [("Tork, maks.", "210 Nm"), ("Uç girişi", "1/4\" altıgen Uni, 1/2'' Kare")])
        self.assertEqual((k["Maks. Tork"], k["Uç Girişi"]), ("210 Nm", '1/4" Altıgen, 1/2" Kare'))
        g = self.oz("EXPERT EXWS30-230B Taşlama Makinesi", "EXWS30-230B", [("Nominal giriş gücü", "2.800 W")])
        self.assertEqual(g["Motor Gücü"], "2800 W")
        lz = self.oz("EXPERT EXLL18V-120-33CG Çizgi Lazeri", "EXLL18V-120-33CG", [("Lazer diyodu", "500 – 540 nm, < 10mW")])
        self.assertEqual(lz["Lazer Rengi"], "Yeşil")
        self.assertNotIn("Paket", lz)                                         # kutu içeriği akü göstermiyor: bilinmez

    def test_kablolu_taslama_disk_capi(self):
        o = self.oz("EXPERT EXWS30-230B Taşlama Makinesi", "EXWS30-230B",
                    [("Nominal giriş gücü", "2800 W"), ("Disk çapı", "230 mm")])
        self.assertEqual((o["Ürün Türü"], o["Güç Kaynağı"], o["Disk Çapı"]),
                         ("Taşlama Makinesi", "Elektrikli (Kablolu)", "230 mm"))
        self.assertNotIn("Voltaj", o)
        self.assertNotIn("Paket", o)

    def test_olcu_aletinin_olctugu_gerilim_voltaj_sayilmaz(self):
        o = self.oz("EXPERT EXVT1000-17 Voltaj Test Cihazı", "EXVT1000-17", [("AC gerilimi", "12 – 1000 V")])
        self.assertEqual(o, {"Seri": "Expert", "Ürün Türü": "Voltaj Test Cihazı"})

    def test_aku_ve_baslangic_seti(self):
        self.assertEqual(self.oz("EXPERT EXBA18V-80 Akü Grubu", "EXBA18V-80", [("Akü gerilimi", "18,0 V")]),
                         {"Seri": "Expert", "Ürün Türü": "Akü Grubu", "Voltaj": "18 V", "Akü Kapasitesi": "8,0 Ah"})
        o = self.oz("2x EXBA18V-150 + EXAL18V-160 Başlangıç seti", "Set 2x EXBA18V-150 + EXAL18V-160")
        self.assertEqual((o["Ürün Türü"], o["Akü Kapasitesi"], o["Seri"], o["Akü Sayısı"]),
                         ("Akü ve Şarj Cihazı Başlangıç Seti", "15,0 Ah", "Expert", "2 Adet"))

    def test_acili_tur_tek_secenekte_bulusur(self):
        a = self.oz("EXPERT EXNH18V-90MR Akülü Çerçeve Çivi Çakma Makinesi (21°)", "EXNH18V-90MR")
        b = self.oz("EXPERT EXNH18V-90MD Akülü Çerçeve Çivi Çakma Makinesi (30-34°)", "EXNH18V-90MD")
        self.assertEqual(a["Ürün Türü"], b["Ürün Türü"])
        self.assertEqual(a["Paket"], "Solo (Akü ve Şarj Cihazı Hariç)")


if __name__ == "__main__":
    unittest.main()
