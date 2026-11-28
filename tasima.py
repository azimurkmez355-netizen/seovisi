# -*- coding: utf-8 -*-
"""Mağaza verisinin bir kurulumdan ötekine (bilgisayardaki kurulumdan sunucuya) bir kerelik taşınması. Yalnızca standart kütüphane.

Taşıma dosyası bir zip: tasima.json (sürüm, mağaza, tarih, sayılar), durum.db (tutarlı kopya), ayarlar.json (bağlantı
bilgileri ve gizli anahtarlar çıkarılmış), varsa blog_logo.<uzantı>. Ürün fotoğrafı önbelleği (blog_gorsel/) alınmaz;
sunucu gerektikçe yeniden indirir.

İçe aktarırken hedef mağazanın bağlantısı (anahtarlar, mağaza adresi), aboneliği ve kaydı korunur; eski veritabanı, ayarlar
ve logo mağaza klasöründe tasima_onceki-<zaman>/ altına konur. Otopilot ve periyodik blog yayını kapalı gelir: iki kurulum
aynı anda çalışırsa aynı işi iki kez yapardı.
"""
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime

SURUM = 1
# Kuruluma ve bağlantıya özgü ayarlar: dışarı verilmez, içe aktarılırken hedefinki kalır
BAGLANTI = ("store", "platform", "client_id", "client_secret", "redirect_uri", "access_token", "refresh_token",
            "expires_at", "secret", "kaldirildi", "kaldirma_nedeni")
LOGOLAR = ("blog_logo.png", "blog_logo.jpg", "blog_logo.webp")
ADLAR = {"tasima.json", "durum.db", "ayarlar.json"} | set(LOGOLAR)
EN_COK = {"durum.db": 2 * 1024 ** 3, "ayarlar.json": 5 * 1024 ** 2, "tasima.json": 1024 ** 2}
LOGO_EN_COK = 2 * 1024 ** 2
SAYILAR = {"seo": "SEO kaydı", "blog": "blog yazısı", "olay": "işlem", "eknot": "ek not"}


class TasimaHatasi(ValueError):
    pass


def _ana(host):
    host = (host or "").strip().lower()
    return host[4:] if host.startswith("www.") else host


def _sayilar(db):
    out = {}
    for t in SAYILAR:
        try:
            out[t] = db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.Error:
            out[t] = 0
    try:
        out["blog_gonderildi"] = db.execute("SELECT COUNT(*) FROM blog WHERE durum='gonderildi'").fetchone()[0]
    except sqlite3.Error:
        out["blog_gonderildi"] = 0
    return out


def temiz_ayarlar(ayarlar):
    return {k: v for k, v in (ayarlar or {}).items() if k not in BAGLANTI}


def disari(klasor, ayarlar, magaza):
    """Mağaza klasöründen taşıma dosyası (zip baytları). ayarlar: düz metin ayarlar (CFG); gizliler ve bağlantı çıkarılır."""
    fd, kopya = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        kaynak, hedef = sqlite3.connect(os.path.join(klasor, "durum.db")), sqlite3.connect(kopya)
        try:
            with hedef:
                kaynak.backup(hedef)
            sayilar = _sayilar(hedef)
        finally:
            kaynak.close()
            hedef.close()
        bilgi = {"surum": SURUM, "magaza": magaza, "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"), "sayilar": sayilar}
        tmp = io.BytesIO()
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("tasima.json", json.dumps(bilgi, ensure_ascii=False, indent=2))
            z.writestr("ayarlar.json", json.dumps(temiz_ayarlar(ayarlar), ensure_ascii=False, indent=2))
            z.write(kopya, "durum.db")
            for ad in LOGOLAR:
                if os.path.isfile(os.path.join(klasor, ad)):
                    z.write(os.path.join(klasor, ad), ad)
                    break
        return tmp.getvalue()
    finally:
        os.remove(kopya)


def ac(zip_yolu, calisma):
    """Taşıma dosyasını denetleyip calisma klasörüne açar. Dönüş: (bilgi, ayarlar). Bozuksa TasimaHatasi."""
    try:
        z = zipfile.ZipFile(zip_yolu)
    except (zipfile.BadZipFile, OSError):
        raise TasimaHatasi("Dosya bir seovisi taşıma dosyası değil.")
    with z:
        adlar = {i.filename: i for i in z.infolist()}
        if not {"tasima.json", "durum.db", "ayarlar.json"} <= set(adlar) or set(adlar) - ADLAR:
            raise TasimaHatasi("Dosya bir seovisi taşıma dosyası değil.")
        if sum(1 for a in adlar if a in LOGOLAR) > 1:
            raise TasimaHatasi("Dosya bozuk (birden fazla logo).")
        for ad, i in adlar.items():
            if i.file_size > EN_COK.get(ad, LOGO_EN_COK):
                raise TasimaHatasi("Dosya bozuk ya da çok büyük.")
        try:
            bilgi = json.loads(z.read("tasima.json").decode("utf-8"))
            ayarlar = json.loads(z.read("ayarlar.json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile):
            raise TasimaHatasi("Dosya bozuk.")
        if not isinstance(bilgi, dict) or not isinstance(ayarlar, dict) or bilgi.get("surum") != SURUM:
            raise TasimaHatasi("Bu taşıma dosyası programın bu sürümüyle açılamıyor; iki kurulumu da güncelleyin.")
        os.makedirs(calisma, exist_ok=True)
        for ad in adlar:
            if ad in ("durum.db",) or ad in LOGOLAR:
                with z.open(ad) as kaynak, open(os.path.join(calisma, ad), "wb") as hedef:
                    shutil.copyfileobj(kaynak, hedef, 1024 * 1024)
    db = os.path.join(calisma, "durum.db")
    try:
        c = sqlite3.connect(db)
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            tablolar = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            bilgi["sayilar"] = _sayilar(c)
        finally:
            c.close()
    except sqlite3.Error:
        ok, tablolar = False, set()
    if not ok or not {"seo", "kv"} <= tablolar:
        raise TasimaHatasi("Dosyadaki veritabanı bozuk.")
    return bilgi, temiz_ayarlar(ayarlar)


def ayni_magaza(bilgi, hedef_magaza):
    return bool(hedef_magaza) and _ana(bilgi.get("magaza")) == _ana(hedef_magaza)


def birlestir(gelen, mevcut):
    """Hedefe yazılacak ayarlar: gelenin her şeyi, hedefin bağlantısı. Otopilot ve periyodik blog yayını kapalı."""
    out = dict(temiz_ayarlar(gelen))
    for k in BAGLANTI:
        if k in mevcut:
            out[k] = mevcut[k]
    if isinstance(out.get("otopilot"), dict):
        out["otopilot"] = dict(out["otopilot"], acik=False)
    if isinstance(out.get("blog"), dict) and isinstance(out["blog"].get("oto"), dict):
        out["blog"] = dict(out["blog"], oto=dict(out["blog"]["oto"], acik=False))
    out["tasindi"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return out


def yerlestir(klasor, calisma):
    """Açılmış taşıma dosyasını mağaza klasörüne koyar (veritabanı bağlantısı kapalı olmalı). Eskiler tasima_onceki-*/
    altına taşınır. Dönüş: eski dosyaların klasörü."""
    onceki = os.path.join(klasor, f"tasima_onceki-{datetime.now():%Y%m%d-%H%M%S}")
    os.makedirs(onceki, exist_ok=True)
    for ad in ("durum.db", "durum.db-wal", "durum.db-shm", "ayarlar.json") + LOGOLAR:
        yol = os.path.join(klasor, ad)
        if os.path.exists(yol):
            shutil.copy2(yol, os.path.join(onceki, ad))
            if ad != "ayarlar.json":
                os.remove(yol)
    for ad in ("durum.db",) + LOGOLAR:
        if os.path.isfile(os.path.join(calisma, ad)):
            os.replace(os.path.join(calisma, ad), os.path.join(klasor, ad))
    shutil.rmtree(os.path.join(klasor, "blog_oto_gorsel"), ignore_errors=True)   # başka kurulumun çizdiği görseller değil
    return onceki
