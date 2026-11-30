"""Mağazaya yazma güvenliği (CLAUDE.md: "Bu kurallar hiçbir zaman gevşetilmemeli").

Bellekteki uydurma bir Ideasoft ile: yazmadan önce yeniden okuma, korunan alan (fiyat, stok, ad…) değişirse
ürünün eski hâline yazılması, yedek ve geri alma. Gerçek Ideasoft'a hiç istek gitmez; projenin data klasörüne dokunmaz."""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import seo_text as ST  # noqa: E402

_pf = ST.panel_factor
import app  # noqa: E402

import sifre  # noqa: E402

_app_pf, ST.panel_factor = ST.panel_factor, _pf    # app, katsayıyı mağaza ayarından okur; yalnızca bu testlerde
_KEYDIR = tempfile.mkdtemp(prefix="seovisi-anahtar-")


def setUpModule():
    # şifreleme anahtarı projenin data klasöründe değil, geçici klasörde üretilir
    sifre.KEY_PATH = os.path.join(_KEYDIR, "anahtar.key")
    sifre.reset()


def tearDownModule():
    sifre.reset()
    shutil.rmtree(_KEYDIR, ignore_errors=True)

URUN = {"id": 7, "name": "Bosch Darbeli Matkap 750W", "sku": "HR-7", "barcode": "8690001", "price1": 1499.9,
        "stockAmount": 12, "status": 1, "currency": {"id": 1}, "brand": {"id": 3, "name": "Bosch"},
        "categories": [{"id": 11, "name": "Matkaplar"}], "detail": {"id": 70}, "targetKeyword": "",
        "pageTitle": "", "metaDescription": "", "metaKeywords": "", "updatedAt": "2026-10-01"}
DETAY = {"id": 70, "sku": "HR-7", "details": "<p>Eski açıklama</p>", "product": {"id": 7}}


class SahteIdeasoft:
    """products, product_details ve product_to_categories kaynaklarını bellekte tutar.
    bozuk=True iken ilk PUT products isteği fiyatı da değiştirir (Ideasoft'un beklenmedik davranışı)."""

    def __init__(self):
        self.urun = copy.deepcopy(URUN)
        self.detay = copy.deepcopy(DETAY)
        self.istekler = []
        self.bozuk = False
        self.put_kabul = True

    def call(self, method, path, params=None, body=None, tries=6):
        self.istekler.append((method, path))
        parts = path.strip("/").split("/")
        if method == "GET" and parts == ["products", "7"]:
            return copy.deepcopy(self.urun)
        if method == "GET" and parts == ["products"]:
            return [dict(copy.deepcopy(self.urun), solvedCount=13, seoTotalRuleCount=13)]
        if method == "PUT" and parts == ["products", "7"]:
            if not self.put_kabul:
                raise app.ApiError(400, "kabul edilmedi")
            for k in app.READONLY:
                assert k not in body, f"salt okunur alan gönderildi: {k}"
            self.urun.update(copy.deepcopy(body))
            if self.bozuk:
                self.bozuk = False
                self.urun["price1"] = 0
            return copy.deepcopy(self.urun)
        if method == "GET" and parts == ["product_details", "70"]:
            return copy.deepcopy(self.detay)
        if method == "PUT" and parts == ["product_details", "70"]:
            self.detay.update(copy.deepcopy(body))
            return copy.deepcopy(self.detay)
        if method == "POST" and parts == ["product_to_categories"]:
            self.urun["categories"].append({"id": body["category"]["id"]})
            return {"id": 1}
        raise app.ApiError(404, f"sahte api: {method} {path}")

    def yazmalar(self):
        return [i for i in self.istekler if i[0] != "GET"]


class Ortam(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="seovisi-yazma-")
        self._stores, app.STORES = app.STORES, self.tmp
        self.t = app.Tenant("deneme-com")
        app._cur.t = self.t
        ST.panel_factor = _app_pf
        app.CFG.update(store="deneme.com", kw_loc={"res": "product", "path": "targetKeyword"})
        self.api = SahteIdeasoft()
        self.t.api.call = self.api.call

    def tearDown(self):
        app._cur.t = None
        ST.panel_factor = _pf
        app.STORES = self._stores
        self.t.dbi.c.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def korunanlar(self):
        return {k: self.api.urun.get(k) for k in ("name", "sku", "price1", "stockAmount", "status")}


class KategoriYazma(Ortam):
    def test_kategori_eklenir_diger_alanlar_degismez(self):
        once = self.korunanlar()
        durum, msg, onceki, sonraki = app.apply_categories(7, [12], [])
        self.assertEqual(durum, "uygulandi", msg)
        self.assertEqual(sorted(sonraki), [11, 12])
        self.assertEqual(self.korunanlar(), once)

    def test_fiyat_bozulursa_eski_haline_yazilir(self):
        self.api.bozuk = True
        durum, msg, _, _ = app.apply_categories(7, [12], [11])
        self.assertEqual(durum, "koruma", msg)
        self.assertIn("price1", msg)
        self.assertEqual(self.api.urun["price1"], 1499.9)

    def test_analizden_sonra_degisen_urune_dokunulmaz(self):
        durum, _, _, _ = app.apply_categories(7, [12], [11], expect=[99])
        self.assertEqual(durum, "degisti")
        self.assertEqual(self.api.yazmalar(), [])

    def test_urun_kategorisiz_birakilmaz(self):
        durum, _, _, _ = app.apply_categories(7, [], [11])
        self.assertEqual(durum, "hata")
        self.assertEqual(self.api.yazmalar(), [])

    def test_put_reddedilirse_baglanti_yontemi_denenir(self):
        self.api.put_kabul = False
        durum, msg, _, sonraki = app.apply_categories(7, [12], [])
        self.assertEqual(durum, "uygulandi", msg)
        self.assertIn(("POST", "product_to_categories"), self.api.istekler)
        self.assertEqual(app.CFG.get("cat_write_mode"), "link")

    def test_duzeltme_geri_alinir(self):
        self.assertEqual(app.cat_fix(7, [12], [11])[0], "uygulandi")
        self.api.put_kabul = True
        self.assertEqual(app.cat_undo(7)[0], "uygulandi")
        self.assertEqual([c["id"] for c in self.api.urun["categories"]], [11])
        self.assertEqual(app.cat_undo(7)[0], "hata")     # ikinci kez geri alınacak bir şey yok


class AciklamaGonderme(Ortam):
    def hazirla(self):
        app.DBI.x("INSERT INTO seo(pid, sku, name) VALUES(7, 'HR-7', ?)", (URUN["name"],))
        return app.prepare_plan(7)

    def test_hazirlama_magazaya_yazmaz(self):
        plan = self.hazirla()
        self.assertTrue(plan["details_html"])
        self.assertEqual(self.api.yazmalar(), [])

    def test_gorunum_kurulum_turune_gore(self):
        self.assertIn("1b4f72", self.hazirla()["details_html"])        # bilgisayardaki kurulum: Ustapazar görünümü
        with mock.patch.dict(app.SERVER, {"on": True}):
            sade = app.prepare_plan(7)["details_html"]                   # sunucuda satılan sürüm: sade
        self.assertNotIn("1b4f72", sade)
        self.assertIn(app.TPL.stiller(app.TPL.yukle({}))["h"], sade)

    def test_sablon_hazirlanan_aciklamaya_uygulanir(self):
        app.CFG.update(sablon={"gorunum": "kutulu", "renk": "#c0392b", "madde": "•", "barkod": False,
                               "bolumler": [{"k": "teknik", "baslik": "Ürün Bilgileri"}]})
        h = self.hazirla()["details_html"]
        self.assertIn("border:1px solid #c0392b", h)
        self.assertIn("Ürün Bilgileri", h)
        self.assertNotIn("Barkod", h)
        self.assertNotIn("✔", h)

    def test_gonderim_aciklamayi_yazar_ve_yedek_alir(self):
        plan = self.hazirla()
        once = self.korunanlar()
        durum, msg = app.send_plan(7)
        self.assertEqual(durum, "gonderildi", msg)
        self.assertEqual(self.api.detay["details"], plan["details_html"])
        self.assertEqual(self.api.urun["targetKeyword"], plan["keyword"])
        self.assertEqual(self.korunanlar(), once)
        yedek = json.loads(app.DBI.q("SELECT backup FROM seo WHERE pid=7", one=True)["backup"])
        self.assertEqual(yedek["detail"]["details"], "<p>Eski açıklama</p>")

    def test_fiyat_bozulursa_eski_haline_yazilir_ve_toplu_is_durur(self):
        self.hazirla()
        self.api.bozuk = True
        durum, msg = app.send_plan(7)
        self.assertEqual(durum, "hata")
        self.assertIn("Korunan alan", msg)
        self.assertEqual(self.api.urun["price1"], 1499.9)

    def test_kullanici_duzenlemesi_gonderilir(self):
        self.hazirla()
        app.send_plan(7, {"pageTitle": "Bosch Darbeli Matkap 750W | Deneme"})
        self.assertEqual(self.api.urun["pageTitle"], "Bosch Darbeli Matkap 750W | Deneme")

    def test_hazirlik_yoksa_gonderilmez(self):
        durum, _ = app.send_plan(7)
        self.assertEqual(durum, "hata")
        self.assertEqual(self.api.yazmalar(), [])


class Kurulum(Ortam):
    """Kurulum sihirbazının ihtiyaçları: hedef kelime yerinin varsayılanı, mağaza başına görünüm, sihirbazın kime çıkacağı."""

    def srv(self, **d):
        return mock.patch.object(app, "SRV", mock.Mock(get=lambda k, default=None: d.get(k, default)))

    def test_hedef_kelime_yeri_sunucu_varsayilanindan(self):
        app.CFG.update(kw_loc={})
        with self.srv(kw_loc={"res": "seo_settings", "path": "keyword"}):
            self.assertEqual(app.kw_loc(), {"res": "seo_settings", "path": "keyword"})
            app.CFG.update(kw_loc={"res": "product", "path": "targetKeyword"})       # mağazanın kendi keşfi önce gelir
            self.assertEqual(app.kw_loc()["res"], "product")
        with self.srv(kw_loc={"res": "bilinmeyen", "path": "x"}):
            app.CFG.update(kw_loc={})
            self.assertEqual(app.kw_loc(), {})                                         # bozuk varsayılan kullanılmaz

    def test_varsayilan_yerle_gonderim_calisir(self):
        app.CFG.update(kw_loc={})
        with self.srv(kw_loc={"res": "product", "path": "targetKeyword"}):
            app.DBI.x("INSERT INTO seo(pid, sku, name) VALUES(7, 'HR-7', ?)", (URUN["name"],))
            plan = app.prepare_plan(7)
            self.assertEqual(app.send_plan(7)[0], "gonderildi")
        self.assertEqual(self.api.urun["targetKeyword"], plan["keyword"])

    def test_sablon_varsayilani_kurulum_turune_gore(self):
        self.assertEqual(app.sablon()["gorunum"], "bantli")                   # bilgisayar kurulumu (Ustapazar)
        with mock.patch.dict(app.SERVER, {"on": True}):
            self.assertEqual(app.sablon()["gorunum"], "sade")                 # sunucu
            app.CFG.update(sablon={"gorunum": "cizgili"})
            self.assertEqual(app.sablon()["gorunum"], "cizgili")              # mağazanın seçimi

    def test_onizleme_seo_puani_ve_tum_bolumler(self):
        o = app.sablon_onizleme(app.TPL.yukle({"gorunum": "bantli"}))
        self.assertEqual(o["puan"], 100, o["eksikler"])
        self.assertTrue(2.0 <= o["yogunluk"] <= 3.0, o["yogunluk"])
        for b in ("Öne Çıkan Özellikler", "Teknik Özellikler", "Kullanım Alanları", "Paket İçeriği"):
            self.assertIn(b, o["html"])

    def test_tema_rengi_ic_aga_istek_gondermez(self):
        app.CFG.update(store="magaza.com")
        with mock.patch.object(app, "public_host", return_value=False), \
                mock.patch.object(app.urllib.request.OpenerDirector, "open") as op:
            self.assertIsNone(app.tema_rengi_oner())
        op.assert_not_called()
        h = app._PublicRedirects()
        with mock.patch.object(app, "public_host", return_value=False):
            with self.assertRaises(app.urllib.error.URLError):
                h.redirect_request(None, None, 302, "", {}, "http://169.254.169.254/")

    def test_sihirbaz_yalnizca_yeni_magazaya(self):
        self.assertFalse(app.kurulum_gerekli())                                 # bilgisayar kurulumunda yok
        with mock.patch.dict(app.SERVER, {"on": True}):
            self.assertTrue(app.kurulum_gerekli())                              # yeni, taranmamış mağaza
            app.DBI.x("INSERT INTO seo(pid, sku, name) VALUES(7, 'HR-7', 'x')")
            self.assertTrue(app.kurulum_gerekli())                              # sihirbaz sırasında tarandı: sürer
            app.CFG.update(kurulum_bitti=None)                                  # bu ayardan önce kurulmuş, taranmış mağaza
            self.assertFalse(app.kurulum_gerekli())
            self.assertIs(app.CFG.get("kurulum_bitti"), True)


class Oturum(unittest.TestCase):
    def setUp(self):
        self._srv = app.SRV
        app.SRV = app.Config(os.path.join(tempfile.mkdtemp(prefix="seovisi-oturum-"), "sunucu.json"),
                             app.SERVER_DEFAULT)
        app.SRV.update(secret="test-anahtari")

    def tearDown(self):
        shutil.rmtree(os.path.dirname(app.SRV.path), ignore_errors=True)
        app.SRV = self._srv

    def test_cerez_imzali_ve_suresi_var(self):
        c = app.session_cookie("deneme-com")
        self.assertRegex(c, r"^sv=deneme-com\.\d+\.[0-9a-f]{64}; Path=/; HttpOnly")

    def test_https_cerezi_cercevede_calisir(self):
        app.SRV.update(public_url="https://app.seovisi.com.tr")
        c, f = app.session_cookie("deneme-com"), app.session_cookie("deneme-com", framed=True)
        self.assertIn("SameSite=None; Secure", c)
        self.assertNotIn("Partitioned", c)
        self.assertIn("SameSite=None; Secure; Partitioned", f)
        self.assertEqual([("Partitioned" in x, "Max-Age=0" in x) for x in app.clear_cookies()], [(False, True), (True, True)])
        app.SRV.update(public_url="http://localhost:8770")
        self.assertIn("SameSite=Lax", app.session_cookie("deneme-com"))
        self.assertNotIn("Secure", app.session_cookie("deneme-com"))

    def test_ideasoft_acilis_bilgisine_henuz_guvenilmez(self):
        self.assertIsNone(app.ideasoft_launch({"store": "magaza.com", "sig": "x", "shop": "magaza.com"}))

    def test_klasor_adi_temiz(self):
        self.assertEqual(app.tenant_id(app.store_host("https://Magaza.MyIdeasoft.com/")), "magaza-myideasoft-com")
        self.assertEqual(app.tenant_id("mağaza.com"), "ma-aza-com")
        self.assertFalse(app.known_tenant("../../data"))
        self.assertFalse(app.known_tenant(""))

    def test_ic_ag_adresi_kabul_edilmez(self):
        for h in ("localhost", "127.0.0.1", "10.0.0.5", "metadata.google.internal", ""):
            self.assertFalse(app.public_host(h), h)

    def test_cerceve_adresleri_baslik_icine_kod_sokamaz(self):
        app.SRV.update(frame_hosts=["panel.ornek.com", "kotu.com; script-src *", "https://x.com\r\nSet-Cookie: a=b"])
        fa = app.frame_ancestors("magaza.com")
        self.assertEqual(fa, "'self' https://magaza.com https://*.myideasoft.com https://*.ideasoft.com.tr "
                             "https://panel.ornek.com")
        self.assertEqual(app.frame_ancestors("kotu.com; script-src *"),
                         "'self' https://*.myideasoft.com https://*.ideasoft.com.tr https://panel.ornek.com")

    def test_guvenilir_vekil(self):
        self.assertTrue(app.guvenilir_vekil("127.0.0.1"))
        self.assertFalse(app.guvenilir_vekil("172.18.0.5"))                       # ayar yokken Docker ağı güvenilmez
        with mock.patch.dict(os.environ, {"SEOVISI_VEKIL": "172.16.0.0/12, 10.1.0.0/16"}):
            self.assertTrue(app.guvenilir_vekil("172.18.0.5"))
            self.assertTrue(app.guvenilir_vekil("10.1.2.3"))
            self.assertFalse(app.guvenilir_vekil("203.0.113.9"))                  # internetten gelen başlığa güvenilmez
            self.assertFalse(app.guvenilir_vekil("bozuk"))

    def test_deneme_siniri(self):
        rl = app.RateLimit(3, 60)
        self.assertEqual([rl.hit("1.1.1.1") for _ in range(3)], [0, 0, 0])
        self.assertGreater(rl.hit("1.1.1.1"), 0)
        self.assertEqual(rl.hit("2.2.2.2"), 0)
        rl.hits["1.1.1.1"] = app.deque(t - 61 for t in rl.hits["1.1.1.1"])   # süre doldu
        self.assertEqual(rl.hit("1.1.1.1"), 0)

    def test_magaza_adresi_temizlenir(self):
        self.assertEqual(app.store_host("https://A-Magaza.com/panel/"), "a-magaza.com")


# ---------------------------------------------------------------- Excel'den ürün ekleme

ORNEK = {"id": 7, "name": "Bosch GBH 240", "sku": "ORNEK-1", "price1": 133.0, "stockAmount": 5, "status": 1,
         "currency": {"id": 2, "abbr": "EUR"}, "tax": 20, "taxIncluded": 1, "brand": {"id": 24, "name": "Bosch"},
         "warranty": 24, "moneyOrderDiscount": 2.0, "stockTypeLabel": "Piece", "discountType": 0, "fullName": "Bosch GBH 240",
         "categories": [{"id": 11}], "detail": {"id": 70}, "targetKeyword": "", "shortDetails": "846721990000"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 3000


class SahteMagaza:
    """Ürün ekleme için bellekte Ideasoft: products (stok koduyla arama, ekleme, okuma, yazma), product_details,
    product_images, categories. fiyat_boz: Ideasoft yeni ürünü farklı fiyatla kaydeder."""

    def __init__(self):
        self.urunler = {7: copy.deepcopy(ORNEK)}
        self.detaylar, self.gorseller, self.istekler = {}, [], []
        self.sira, self.fiyat_boz = 100, False
        # ürün özellikleri: grup / ad / değer kayıtları; ürünün bağları ayrı tutulur (GET products/<id> vermez)
        self.spec = {"spec_groups": {}, "spec_names": {}, "spec_values": {}}
        self.bag, self.spec_sira, self.ozellik_fiyat_boz, self.kaldirma_reddet = {}, 900, False, False

    def call(self, method, path, params=None, body=None, tries=6):
        self.istekler.append((method, path))
        parts, params = path.strip("/").split("/"), params or {}
        if parts[0] in self.spec:
            return self._spec(method, parts, params, body)
        if method == "GET" and parts == ["products"] and "specValue" in params:
            v = int(params["specValue"])
            return [copy.deepcopy(self.urunler[pid]) for pid, d in self.bag.items() if v in d] if params.get("page", 1) == 1 else []
        if method == "GET" and parts == ["products"]:
            sku = params.get("q[sku]") or params.get("sku")
            return [copy.deepcopy(p) for p in self.urunler.values() if sku and p.get("sku") == sku]
        if method == "GET" and parts[0] == "products" and len(parts) == 2:
            return copy.deepcopy(self.urunler[int(parts[1])])
        if method == "POST" and parts == ["products"]:
            if not int(body.get("discountType") or 0) and float(body.get("discount") or 0) <= 0:   # Ideasoft'un gerçek cevabı
                raise app.ApiError(400, '{"code":400,"errorMessage":"Discounted price can not be equal or below zero."}')
            self.sira += 1
            p = dict(copy.deepcopy(body), id=self.sira)
            if self.fiyat_boz:
                p["price1"] = 0
            self.urunler[self.sira] = p
            return copy.deepcopy(p)
        if method == "PUT" and parts[0] == "products":
            for k in app.READONLY:
                assert k not in body, f"salt okunur alan gönderildi: {k}"
            body = copy.deepcopy(body)
            if "specGroup" in body:
                sg = body.pop("specGroup")
                if sg is None:
                    if self.kaldirma_reddet:
                        raise app.ApiError(400, '{"errors":{"specGroup":"This value should not be null."}}')
                    self.bag.pop(int(parts[1]), None)
                elif not sg.get("specNames"):                      # Ideasoft'un gerçek cevabı (2026-11-29)
                    raise app.ApiError(400, '{"errors":{"specGroup":{"specNames":"This value should not be blank."}}}')
                else:
                    self.bag[int(parts[1])] = {v["id"] for n in sg["specNames"] for v in n["specValues"]}
                    if self.ozellik_fiyat_boz:
                        body["price1"] = 1.0
            self.urunler[int(parts[1])].update(body)
            return copy.deepcopy(self.urunler[int(parts[1])])
        if method == "GET" and parts == ["product_details"]:
            return [copy.deepcopy(d) for d in self.detaylar.values() if d["product"]["id"] == params.get("product")]
        if method == "POST" and parts == ["product_details"]:
            did = 500 + len(self.detaylar)
            self.detaylar[did] = dict(copy.deepcopy(body), id=did)
            return copy.deepcopy(self.detaylar[did])
        if method == "POST" and parts == ["product_images"]:
            assert body["attachment"].startswith("data:image/png;base64,")
            self.gorseller.append(body)
            self.urunler[body["product"]["id"]].setdefault("images", []).append({"id": len(self.gorseller)})
            return {"id": len(self.gorseller)}
        if method == "GET" and parts[0] == "categories" and len(parts) == 2:
            return {"id": 50, "name": "Expert Serisi"} if parts[1] == "50" else {}
        raise app.ApiError(404, f"sahte api: {method} {path}")

    def yazmalar(self):
        return [i for i in self.istekler if i[0] != "GET"]

    def _spec(self, method, parts, params, body):
        tablo = self.spec[parts[0]]
        if method == "GET":
            if params.get("page", 1) != 1:
                return []
            out = list(tablo.values())
            if "specGroup" in params:
                out = [x for x in out if (x.get("specGroup") or {}).get("id") == params["specGroup"]]
            if "specName" in params:
                out = [x for x in out if (x.get("specName") or {}).get("id") == params["specName"]]
            return copy.deepcopy(out)
        if method == "POST":
            assert body.get("name"), "adsız özellik"
            self.spec_sira += 1
            tablo[self.spec_sira] = dict(copy.deepcopy(body), id=self.spec_sira)
            return copy.deepcopy(tablo[self.spec_sira])
        raise app.ApiError(404, "sahte api")


class _UrunTaban(unittest.TestCase):
    def setUp(self):
        from testler.test_urun_ekle import URETICI, ornek_excel
        self.tmp = tempfile.mkdtemp(prefix="seovisi-urunekle-")
        self._stores, app.STORES = app.STORES, self.tmp
        self.t = app.Tenant("deneme-com")
        app._cur.t = self.t
        app.CFG.update(store="deneme.com", kw_loc={"res": "product", "path": "targetKeyword"}, lookup_mode="qsku")
        self.api = SahteMagaza()
        self.t.api.call = self.api.call
        self.sayfalar = {"https://uretici.example/p/06019R2100": URETICI.encode(),
                         "https://uretici.example/p/06019R2101": URETICI.replace("4053423619324", "4053423619331").encode()}
        self._getir, app.UE_GETIR = app.UE_GETIR, self.getir
        self.excel = ornek_excel()

    def tearDown(self):
        app.UE_GETIR = self._getir
        app._cur.t = None
        app.STORES = self._stores
        self.t.dbi.c.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def getir(self, url, sinir):
        if url in self.sayfalar:
            return self.sayfalar[url]
        if url.endswith(".png"):
            return PNG
        raise app.urllib.error.URLError("yok")

    def hazirla(self):
        app.ue_yukle(self.excel)
        app.ue_ayar_yaz({"ornek_sku": "ORNEK-1", "kategori": 50, "onek": "Bosch Expert"})
        ornek, hata = app._ue_ornek()
        self.assertIsNone(hata)
        kardes = Counter(json.loads(r["veri"])["model"] for r in app.DBI.q("SELECT veri FROM yeniurun"))
        for r in app.DBI.q("SELECT * FROM yeniurun ORDER BY sira"):
            app.ue_hazirla_bir(r, ornek, kardes)
        return {r["sku"]: r for r in app.DBI.q("SELECT * FROM yeniurun")}

    def plan(self, sku):
        return json.loads(app.DBI.q("SELECT plan FROM yeniurun WHERE sku=?", (sku,), one=True)["plan"])


class UrunEkleme(_UrunTaban):
    def test_hazirlama_magazaya_yazmaz(self):
        rows = self.hazirla()
        self.assertEqual(self.api.yazmalar(), [])
        self.assertEqual({k: r["durum"] for k, r in rows.items()}, {"06019R2100": "hazir", "06019R2101": "hazir", "1600A036ZB": "hazir"})
        p = self.plan("06019R2100")
        self.assertEqual(p["ad"], "Bosch Expert EXSR18V-90 Akülü Delme Vidalama Makinesi Solo 06019R2100")
        self.assertEqual(p["puan"], 100)
        self.assertEqual(p["fiyat"], 312.0)                       # 260 € + %20 KDV (örnek ürün KDV dahil)
        self.assertIn("Akü gerilimi", p["html"])
        self.assertNotIn("Günlük kullanım", p["html"])            # uydurma kullanım alanı yazılmaz
        self.assertEqual(app.ue_ayar_yaz({"kdv_ekle": False})["kdv_ekle"], False)
        self.assertEqual(app.DBI.q("SELECT durum FROM yeniurun WHERE sku='06019R2100'", one=True)["durum"], "bekliyor")

    def test_barkod_uretici_sayfasiyla_tutmazsa_eklenmez(self):
        self.sayfalar["https://uretici.example/p/06019R2101"] = self.sayfalar["https://uretici.example/p/06019R2100"]
        rows = self.hazirla()
        self.assertEqual(rows["06019R2101"]["durum"], "sorunlu")
        self.assertIn("Barkod", rows["06019R2101"]["mesaj"])
        self.assertEqual(app.ue_ekle_bir("06019R2101")[0], "hata")
        self.assertEqual(self.api.yazmalar(), [])

    def test_ekleme_urunu_aciklamayi_ve_gorselleri_yazar(self):
        self.hazirla()
        durum, msg = app.ue_ekle_bir("06019R2100")
        self.assertEqual(durum, "eklendi", msg)
        pid = app.DBI.q("SELECT pid FROM yeniurun WHERE sku='06019R2100'", one=True)["pid"]
        u, p = self.api.urunler[pid], self.plan("06019R2100")
        self.assertEqual((u["sku"], u["barcode"], u["price1"], u["stockAmount"], u["status"]), ("06019R2100", "4053423619324", 312.0, 0, 1))
        self.assertEqual(u["categories"], [{"id": 50}])
        self.assertEqual((u["currency"], u["brand"], u["tax"], u["taxIncluded"]), (ORNEK["currency"], ORNEK["brand"], 20, 1))
        self.assertEqual(u["targetKeyword"], p["kelime"])
        self.assertNotIn("shortDetails", u)                       # GTİP örnekten kopyalanmaz
        self.assertEqual((u["discount"], u["discountType"]), (0, 1))   # indirim yok (yüzde %0)
        self.assertEqual(next(iter(self.api.detaylar.values()))["details"], p["html"])
        self.assertEqual(len(self.api.gorseller), 3)
        self.assertEqual([g["sortOrder"] for g in self.api.gorseller], [1, 2, 3])
        self.assertEqual(self.api.urunler[7], ORNEK)              # örnek ürüne dokunulmaz
        self.assertEqual(app.DBI.q("SELECT tur FROM olay", one=True)["tur"], "urun_ekle")

    def test_magazada_varsa_eklenmez(self):
        self.hazirla()
        self.api.urunler[90] = {"id": 90, "sku": "06019R2101", "name": "Elle eklenmiş"}   # hazırlıktan sonra eklendi
        durum, _ = app.ue_ekle_bir("06019R2101")
        self.assertEqual(durum, "var")
        self.assertEqual(self.api.yazmalar(), [])

    def test_kaydedilen_fiyat_farkliysa_pasife_alinir_ve_toplu_is_durur(self):
        self.hazirla()
        self.api.fiyat_boz = True
        app.UEKLE.running = True
        app.UEKLE._run("ekle", ["06019R2100", "06019R2101"], None)
        rows = {r["sku"]: r for r in app.DBI.q("SELECT * FROM yeniurun")}
        self.assertEqual(rows["06019R2100"]["durum"], "hata")
        self.assertIn("price1", rows["06019R2100"]["mesaj"])
        self.assertEqual(self.api.urunler[rows["06019R2100"]["pid"]]["status"], 0)
        self.assertEqual(rows["06019R2101"]["durum"], "hazir")    # ikinci ürüne geçilmedi
        self.assertEqual(self.api.gorseller, [])

    def test_pasife_alma_geri_almadir(self):
        self.hazirla()
        app.ue_ekle_bir("06019R2100")
        pid = app.DBI.q("SELECT pid FROM yeniurun WHERE sku='06019R2100'", one=True)["pid"]
        once = {k: self.api.urunler[pid][k] for k in ("name", "sku", "price1", "barcode")}
        self.assertEqual(app.ue_pasif("06019R2100")[0], "pasif")
        self.assertEqual(self.api.urunler[pid]["status"], 0)
        self.assertEqual({k: self.api.urunler[pid][k] for k in once}, once)
        self.assertEqual(app.ue_pasif("1600A036ZB")[0], "hata")   # seovisi'nin eklemediği ürün
        self.assertNotIn("/api/urun_ekle/pasif", app.WRITE_ROUTES)
        self.assertEqual(app.WRITE_ROUTES["/api/urun_ekle/ekle"], "urun_ekle")

    def test_reddedilen_urun_yeniden_hazirlanabilir(self):
        self.hazirla()
        app.DBI.x("UPDATE yeniurun SET durum='hata', mesaj='HTTP 400' WHERE sku='06019R2100'")   # Ideasoft reddetti, ürün açılmadı
        app.DBI.x("UPDATE yeniurun SET durum='hata', pid=55 WHERE sku='06019R2101'")              # açıldı ama tutmadı
        with mock.patch.object(app, "spawn", lambda *a: None):
            app.UEKLE.start("hazirla")
        self.assertEqual(app.UEKLE.todo, 2)                       # 06019R2100 ve 1600A036ZB; açılmış olan hariç
        app.UEKLE.running = False

    def test_yeniden_yukleme_eklenenleri_korur(self):
        self.hazirla()
        app.ue_ekle_bir("06019R2100")
        app.ue_yukle(self.excel)
        rows = {r["sku"]: r["durum"] for r in app.DBI.q("SELECT sku, durum FROM yeniurun")}
        self.assertEqual(rows, {"06019R2100": "eklendi", "06019R2101": "bekliyor", "1600A036ZB": "bekliyor"})

    def test_ic_aga_istek_gonderilmez(self):
        for url in ("http://uretici.example/a", "https://127.0.0.1/a", "https://localhost/a", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                self._getir(url, 1000)


class UrunOzellik(_UrunTaban):
    """Eklenen ürünlere ürün özellikleri (filtreler)."""

    def ekle(self, *skus):
        self.hazirla()
        for sku in skus:
            self.assertEqual(app.ue_ekle_bir(sku)[0], "eklendi")
        return {sku: app.DBI.q("SELECT pid FROM yeniurun WHERE sku=?", (sku,), one=True)["pid"] for sku in skus}

    def ozellik(self, sku):
        r = app.DBI.q("SELECT * FROM ozellik WHERE sku=?", (sku,), one=True)
        return dict(r) if r else None

    def test_hazirlama_yazmaz_ve_ureticiden_okur(self):
        self.ekle("06019R2100", "06019R2101")
        once = len(self.api.yazmalar())
        self.assertEqual(app.oz_hazirla_bir("06019R2100"), "hazir")
        self.assertEqual(app.oz_hazirla_bir("06019R2101"), "hazir")
        self.assertEqual(app.oz_hazirla_bir("1600A036ZB"), "atla")            # eklenmemiş ürün
        self.assertEqual(len(self.api.yazmalar()), once)
        solo = dict(json.loads(self.ozellik("06019R2100")["liste"]))
        sett = dict(json.loads(self.ozellik("06019R2101")["liste"]))
        self.assertEqual((solo["Seri"], solo["Ürün Türü"], solo["Güç Kaynağı"], solo["Voltaj"]),
                         ("Expert", "Delme Vidalama Makinesi", "Akülü", "18 V"))
        self.assertNotIn("Tork kademeleri", solo)                           # teknik tablo filtreye girmez
        self.assertNotIn("Akü Kapasitesi", solo)
        self.assertTrue(solo["Paket"].startswith("Solo"))
        self.assertEqual((sett["Paket"], sett["Akü Kapasitesi"]), ("Akü ve Şarj Cihazlı Set", "4,0 Ah"))
        self.assertEqual(sett["Akü Sayısı"], "2 Adet")
        self.assertLessEqual(len(sett), 10)

    def test_yazma_grubu_adlari_degerleri_acar_ve_baglar(self):
        pid = self.ekle("06019R2100", "06019R2101")
        app.oz_hazirla_bir("06019R2100")
        app.oz_hazirla_bir("06019R2101")
        once = copy.deepcopy(self.api.urunler)
        app.OZIS.running = True
        app.OZIS._run("yaz", ["06019R2100", "06019R2101"])
        self.assertEqual(self.ozellik("06019R2100")["durum"], "yazildi", self.ozellik("06019R2100")["mesaj"])
        self.assertEqual(self.ozellik("06019R2101")["durum"], "yazildi")
        g = self.api.spec["spec_groups"]
        self.assertEqual([x["name"] for x in g.values()], ["Elektrikli El Aletleri"])
        adlar = [x["name"] for x in self.api.spec["spec_names"].values()]
        self.assertEqual(len(adlar), len(set(adlar)))                         # aynı ad ikinci üründe yeniden açılmaz
        v18 = [k for k, x in self.api.spec["spec_values"].items() if x["name"] == "18 V"]
        self.assertEqual(len(v18), 1)
        self.assertEqual({p for p, d in self.api.bag.items() if v18[0] in d}, set(pid.values()))
        for p in pid.values():                                                # başka hiçbir alan değişmedi
            self.assertEqual(self.api.urunler[p], once[p])
        self.assertEqual(app.DBI.q("SELECT COUNT(*) n FROM olay WHERE tur='ozellik'", one=True)["n"], 2)
        self.assertEqual(app.WRITE_ROUTES["/api/ozellik/yaz"], "urun_ekle")
        self.assertNotIn("/api/ozellik/kaldir", app.WRITE_ROUTES)

    def test_var_olan_grup_ve_ad_kullanilir(self):
        self.ekle("06019R2100")
        self.api.spec["spec_groups"][10] = {"id": 10, "name": "elektrikli el aletleri"}
        self.api.spec["spec_names"][11] = {"id": 11, "name": "voltaj", "specGroup": {"id": 10}}
        self.api.spec["spec_values"][12] = {"id": 12, "name": "18 v", "specName": {"id": 11}}
        app.oz_hazirla_bir("06019R2100")
        durum, msg = app.oz_yaz_bir("06019R2100", app._OzSozluk(app.oz_grup_adi()))
        self.assertEqual(durum, "yazildi", msg)
        self.assertEqual(len(self.api.spec["spec_groups"]), 1)
        self.assertIn(12, self.api.bag[self.ozellik("06019R2100")["pid"]])

    def test_yalnizca_seovisinin_ekledigi_urune_yazar(self):
        pid = self.ekle("06019R2100")["06019R2100"]
        app.oz_hazirla_bir("06019R2100")
        self.api.urunler[pid]["sku"] = "BASKA"                                # panelde değiştirildi
        sozluk = app._OzSozluk(app.oz_grup_adi())
        yazma = len(self.api.yazmalar())
        self.assertEqual(app.oz_yaz_bir("06019R2100", sozluk)[0], "hata")
        self.assertEqual(len(self.api.yazmalar()), yazma)
        self.assertNotIn(pid, self.api.bag)

    def test_korunan_alan_degisirse_eski_haline_yazilir_ve_durur(self):
        pid = self.ekle("06019R2100", "06019R2101")
        app.oz_hazirla_bir("06019R2100")
        app.oz_hazirla_bir("06019R2101")
        fiyat = self.api.urunler[pid["06019R2100"]]["price1"]
        self.api.ozellik_fiyat_boz = True
        app.OZIS.running = True
        app.OZIS._run("yaz", ["06019R2100", "06019R2101"])
        self.assertEqual(self.api.urunler[pid["06019R2100"]]["price1"], fiyat)
        self.assertEqual(self.ozellik("06019R2100")["durum"], "hata")
        self.assertIn("price1", self.ozellik("06019R2100")["mesaj"])
        self.assertEqual(self.ozellik("06019R2101")["durum"], "hazir")       # ikinci ürüne geçilmedi

    def test_kaldirma_geri_almadir(self):
        pid = self.ekle("06019R2100")["06019R2100"]
        app.oz_hazirla_bir("06019R2100")
        app.oz_yaz_bir("06019R2100", app._OzSozluk(app.oz_grup_adi()))
        self.assertIn(pid, self.api.bag)
        self.assertEqual(app.oz_kaldir("06019R2100")[0], "kaldirildi")
        self.assertNotIn(pid, self.api.bag)
        self.assertEqual(self.ozellik("06019R2100")["durum"], "kaldirildi")
        self.assertEqual(app.oz_kaldir("06019R2100")[0], "hata")              # yazılmamış ürün

    def test_ideasoft_kaldirmayi_reddederse_bildirilir(self):
        self.ekle("06019R2100")
        app.oz_hazirla_bir("06019R2100")
        app.oz_yaz_bir("06019R2100", app._OzSozluk(app.oz_grup_adi()))
        self.api.kaldirma_reddet = True
        durum, msg = app.oz_kaldir("06019R2100")
        self.assertEqual(durum, "hata")
        self.assertIn("panelde", msg)
        self.assertEqual(self.ozellik("06019R2100")["durum"], "yazildi")


if __name__ == "__main__":
    unittest.main()
