"""Bilgisayardaki kurulumdan sunucuya veri taşıma: dosyada gizli bilgi yok, hedefin bağlantısı ve aboneliği korunur, yanlış
mağazaya / bozuk dosya yüklenmez, otopilot ve periyodik blog kapalı gelir, eski veriler saklanır. Yönetici yolu HTTP ile de
denenir. Geçici klasörde çalışır; projenin data klasörüne dokunmaz."""
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import seo_text as ST  # noqa: E402

_pf = ST.panel_factor
import app  # noqa: E402
import sifre  # noqa: E402
import tasima as TS  # noqa: E402
import yonetim as YN  # noqa: E402

ST.panel_factor = _pf
def oku(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class _Taban(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="seovisi-tasima-")
        self.eski = (app.STORES, app.DATA, app.SRV, app.SERVER["on"])
        sifre.KEY_PATH = os.path.join(self.tmp, "anahtar.key")
        sifre.reset()

    def tearDown(self):
        self.kapat()
        app.STORES, app.DATA, app.SRV, app.SERVER["on"] = self.eski
        sifre.reset()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def kapat(self):
        app._cur.t = None
        with app._tenants_lock:
            for t in app._tenants.values():
                t.dbi.c.close()
            app._tenants.clear()

    def kurulum(self, ad, sunucu):
        self.kapat()
        app.DATA = os.path.join(self.tmp, ad)
        app.STORES = os.path.join(app.DATA, "magazalar")
        os.makedirs(app.STORES, exist_ok=True)
        app.SRV = app.Config(os.path.join(app.DATA, "sunucu.json"), app.SERVER_DEFAULT)
        app.SERVER["on"] = sunucu

    def yerel_dosya(self, magaza="www.magaza.com"):
        """Bilgisayardaki kurulum: bağlı, gönderilmiş blog yazısı, logo, otopilot ve periyodik blog açık."""
        self.kurulum("bilgisayar", False)
        t = app._cur.t = app.tenant("yerel")
        app.CFG.update(store=magaza, client_id="yerel-cid", client_secret="yerel-gizli", access_token="yerel-erisim",
                       refresh_token="yerel-yenile", expires_at=123, kw_loc={"res": "product", "path": "targetKeyword"},
                       otopilot={"acik": True, "mod": "otomatik"}, blog={"oto": {"acik": True, "saatler": [10]}})
        app.BLOG.durum()               # blog tablosu kurulsun
        app.DBI.x("INSERT INTO blog(pid, plan, durum, blog_id, zaman) VALUES (7, '{}', 'gonderildi', 99, '2026-11-01')")
        app.DBI.x("INSERT INTO seo(pid, sku, name) VALUES (7, 'K-7', 'Matkap')")
        with open(t.path("blog_logo.png"), "wb") as f:
            f.write(PNG)
        veri, ad = app.tasima_dosyasi()
        app._cur.t = None
        return veri, ad

    def sunucu(self, tid="magaza-com", store="magaza.com"):
        """Sunucudaki kurulum: mağaza bir kez giriş yapmış, kendi anahtarları ve aboneliği var."""
        self.kurulum("sunucu", True)
        t = app._cur.t = app.tenant(tid)
        app.CFG.update(store=store, access_token="sunucu-erisim", refresh_token="sunucu-yenile", expires_at=456)
        app.AB.yaz(t.dir, paket="baslangic", durum="aktif", bitis="2027-10-31", kaynak="yonetici")
        app.log("Mağazaya bağlanıldı.", "ok")
        app._cur.t = None
        return t

    def yaz(self, veri):
        yol = os.path.join(self.tmp, "tasima.zip")
        with open(yol, "wb") as f:
            f.write(veri)
        return yol


class Tasima(_Taban):
    def test_dosyada_gizli_bilgi_yok(self):
        veri, ad = self.yerel_dosya()
        self.assertTrue(ad.startswith("seovisi-tasima-www-magaza-com-") and ad.endswith(".zip"))
        with zipfile.ZipFile(io.BytesIO(veri)) as z:
            self.assertEqual(set(z.namelist()), {"tasima.json", "ayarlar.json", "durum.db", "blog_logo.png"})
            ayar = json.loads(z.read("ayarlar.json"))
            bilgi = json.loads(z.read("tasima.json"))
            ham = b"".join(z.read(n) for n in z.namelist())
        for gizli in ("yerel-gizli", "yerel-erisim", "yerel-yenile", "yerel-cid"):
            self.assertNotIn(gizli.encode(), ham)
        for k in ("store", "client_secret", "access_token", "refresh_token", "client_id", "expires_at"):
            self.assertNotIn(k, ayar)
        self.assertEqual(ayar["sablon"]["gorunum"], "bantli")          # bilgisayardaki varsayılan şablon olduğu gibi gider
        self.assertEqual(bilgi["magaza"], "www.magaza.com")
        self.assertEqual((bilgi["sayilar"]["blog"], bilgi["sayilar"]["blog_gonderildi"]), (1, 1))

    def test_sunucuya_tasinir_baglanti_ve_abonelik_korunur(self):
        veri, _ = self.yerel_dosya()
        t = self.sunucu()
        abonelik = oku(os.path.join(t.dir, app.AB.FILE))
        r = app.yonetim_tasima("magaza-com", self.yaz(veri))
        self.assertEqual(r["sayilar"]["blog_gonderildi"], 1)
        self.assertEqual(r["magaza"]["abonelik"]["durum"], "aktif")
        app._cur.t = yeni = app.tenant("magaza-com")
        self.assertIsNot(yeni, t)
        self.assertEqual(app.DBI.q("SELECT blog_id FROM blog WHERE pid=7", one=True)["blog_id"], 99)
        self.assertEqual(app.DBI.q("SELECT sku FROM seo WHERE pid=7", one=True)["sku"], "K-7")
        self.assertEqual((app.CFG.get("store"), app.CFG.get("access_token"), app.CFG.get("refresh_token")),
                         ("magaza.com", "sunucu-erisim", "sunucu-yenile"))
        self.assertEqual(app.CFG.get("client_secret"), "")             # bilgisayarın API anahtarı gelmez
        self.assertEqual(app.CFG.get("kw_loc"), {"res": "product", "path": "targetKeyword"})
        self.assertEqual(app.sablon()["gorunum"], "bantli")
        self.assertFalse(app.oto_ayar()["acik"])
        self.assertFalse(app.blog_oto_ayar()["acik"])
        self.assertEqual(app.blog_oto_ayar()["saatler"], [10])
        self.assertEqual(app.blog_logo()[0], PNG)
        disk = oku(yeni.path("ayarlar.json"))
        self.assertNotIn("sunucu-erisim", disk)                         # anahtarlar diskte yine şifreli
        self.assertEqual(oku(os.path.join(yeni.dir, app.AB.FILE)), abonelik)
        onceki = [d for d in os.listdir(yeni.dir) if d.startswith("tasima_onceki-")]
        self.assertEqual(len(onceki), 1)
        self.assertTrue(os.path.isfile(os.path.join(yeni.dir, onceki[0], "durum.db")))
        self.assertFalse([d for d in os.listdir(yeni.dir) if d.startswith("tasima-")])   # geçici klasör kalmaz
        self.assertIn("veri taşındı", oku(yeni.path("islem.log")))

    def test_www_farki_ayni_magaza(self):
        veri, _ = self.yerel_dosya("www.magaza.com")
        self.sunucu(store="magaza.com")
        app.yonetim_tasima("magaza-com", self.yaz(veri))

    def test_baska_magazaya_yuklenmez(self):
        veri, _ = self.yerel_dosya("baska.com")
        t = self.sunucu()
        with self.assertRaises(ValueError) as c:
            app.yonetim_tasima("magaza-com", self.yaz(veri))
        self.assertIn("baska.com", str(c.exception))
        self.assertIs(app.tenant("magaza-com"), t)                      # mağazaya dokunulmadı
        self.assertFalse([d for d in os.listdir(t.dir) if d.startswith("tasima")])
        app.yonetim_tasima("magaza-com", self.yaz(veri), zorla=True)    # yönetici aynı mağaza olduğunu onaylarsa
        app._cur.t = app.tenant("magaza-com")
        self.assertEqual(app.CFG.get("store"), "magaza.com")

    def test_giris_yapmamis_magazaya_yuklenmez(self):
        veri, _ = self.yerel_dosya()
        self.sunucu()
        os.makedirs(os.path.join(app.STORES, "yeni-com"))
        with self.assertRaises(ValueError):
            app.yonetim_tasima("yeni-com", self.yaz(veri))

    def test_bozuk_ya_da_yabanci_dosya(self):
        veri, _ = self.yerel_dosya()
        t = self.sunucu()
        b = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(veri)) as z, zipfile.ZipFile(b, "w") as y:
            for n in z.namelist():
                y.writestr(n, z.read(n))
            y.writestr("../kotu.py", "x")
        bozuk_db = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(veri)) as z, zipfile.ZipFile(bozuk_db, "w") as y:
            for n in z.namelist():
                y.writestr(n, b"cop" * 100 if n == "durum.db" else z.read(n))
        for kotu in (b"zip degil", b.getvalue(), bozuk_db.getvalue()):
            with self.assertRaises(TS.TasimaHatasi):
                app.yonetim_tasima("magaza-com", self.yaz(kotu))
        self.assertIs(app.tenant("magaza-com"), t)
        app._cur.t = t
        self.assertEqual(app.CFG.get("access_token"), "sunucu-erisim")

    def test_is_suren_magazaya_yuklenmez(self):
        veri, _ = self.yerel_dosya()
        t = self.sunucu()
        t.seoscan.running = True
        try:
            with self.assertRaises(ValueError):
                app.yonetim_tasima("magaza-com", self.yaz(veri))
        finally:
            t.seoscan.running = False
        self.assertIs(app.tenant("magaza-com"), t)


class TasimaHttp(_Taban):
    """Yönetici yolu: oturum ve X-Seovisi başlığı ister, dosyayı akış olarak alır."""

    def istek(self, yol, govde, basliklar):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
            c.request("POST", yol, body=govde, headers=basliklar)
            r = c.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_yonetici_yolu(self):
        veri, _ = self.yerel_dosya()
        self.sunucu()
        app.SRV.update(secret="s" * 32)
        YN.yaz(app.DATA, "parola-123456")
        cerez = "svy=" + YN.cerez(app.SRV.get("secret"), YN.oku(app.DATA))
        yol = "/yonetim/api/tasima?magaza=magaza-com"
        self.assertEqual(self.istek(yol, veri, {"X-Seovisi": "1"})[0], 401)                 # oturum yok
        self.assertEqual(self.istek(yol, veri, {"Cookie": cerez})[0], 403)                 # başlık yok
        kod, j = self.istek(yol, veri, {"Cookie": cerez, "X-Seovisi": "1", "Content-Type": "application/zip"})
        self.assertEqual(kod, 200, j)
        self.assertEqual(j["sayilar"]["blog_gonderildi"], 1)
        b = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(veri)) as z, zipfile.ZipFile(b, "w") as y:
            for n in z.namelist():
                y.writestr(n, z.read(n).replace(b"www.magaza.com", b"baska.com") if n == "tasima.json" else z.read(n))
        kod, j = self.istek(yol, b.getvalue(), {"Cookie": cerez, "X-Seovisi": "1"})
        self.assertEqual((kod, j.get("farkli")), (409, True))
        self.assertEqual(self.istek(yol + "&zorla=1", b.getvalue(), {"Cookie": cerez, "X-Seovisi": "1"})[0], 200)
        kod, j = self.istek("/yonetim/api/tasima?magaza=yok-com", veri, {"Cookie": cerez, "X-Seovisi": "1"})
        self.assertEqual(kod, 400)
        self.assertFalse([f for f in os.listdir(app.DATA) if f.endswith(".zip")])           # geçici dosya kalmaz


if __name__ == "__main__":
    unittest.main()
