# ============================================================
# app.py - Üretim Optimizasyonlu Sürüm
# - Thread-safe durum yönetimi
# - Tekrar eden uyarıları bastırma
# - Asenkron loglama + rotasyon
# - Opsiyonel rate limiting
# ============================================================

from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import logging
from logging.handlers import RotatingFileHandler
from collections import deque
import threading
import time
import queue  # Asenkron log kuyruğu

# Opsiyonel: Rate limiting (yüklü değilse devre dışı kalır)
try:
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address
    RATE_LIMIT_AVAILABLE = True
except Exception:
    RATE_LIMIT_AVAILABLE = False

from kullanici_yoneticisi import (
    admin_giris_kontrol,
    yeni_kullanici_ve_traktor_ekle,
    get_kullanicilar,
    kullanici_sil,
    get_veri_alanlari,
    veri_dosyasi_oku,
    kayit_verisini_isle,
    veri_alani_ekle,
    veri_alani_sil
)

# ------------------------------------------------------------
# 0) Genel Ayarlar
# ------------------------------------------------------------
MAX_BELLEK_LOG = 50_000           # RAM FIFO kapasitesi
MAX_GORUNEN_SATIR = 200           # Terminalde gösterilecek satır
LOG_DOSYASI = 'server.log'        # Disk log dosyası
LOG_MAX_BYTES = 5 * 1024 * 1024   # 5 MB
LOG_BACKUP_COUNT = 5

# Sağlık kontrol ve uyarı bastırma
KAYNAK_ZAMAN_ASIMI = 10           # saniye
KONTROL_ARALIGI = 5               # sağlık kontrol döngüsü aralığı (s)
UYARI_TEKRAR_SURESI = 60          # aynı uyarıyı yeniden yazmadan önce bekleme (s)

# Terminal yenileme throttling
TERM_REFRESH_INTERVAL = 0.5       # en fazla saniyede 2 kez ekran yenile

# RAM FIFO
log_tamponu = deque(maxlen=MAX_BELLEK_LOG)

# Paylaşılan durumlar ve kilit
kaynak_lock = threading.Lock()
kaynak_durum = {
    "App Inventor": {"son_gelis": time.time(), "durum": "aktif"},
    "Arduino": {"son_gelis": time.time(), "durum": "aktif"}
}
son_uyari_zamani = {k: 0 for k in kaynak_durum.keys()}

import logging
import logging.handlers
import os
import time
import queue
import re
from logging.handlers import RotatingFileHandler

# ------------------------------------------------------------
# 1a) Renk ve Kaynak Tanımı
# ------------------------------------------------------------
KAYNAK_DESENLERI = {
    "Arduino": re.compile(r"\bArduino\b", re.IGNORECASE),
    "App Inventor": re.compile(r"\bApp Inventor\b", re.IGNORECASE),
    "Sunucu": re.compile(r"\bserver\b|\bendpoint\b", re.IGNORECASE),
    "İstemci": re.compile(r"\bclient\b|\brequest\b", re.IGNORECASE)
}

RENKLER = {
    "Arduino": "\033[92m",         # Haki yeşil
    "App Inventor": "\033[95m",    # Mor
    "Sunucu": "\033[94m",          # Mavi
    "İstemci": "\033[93m",         # Sarı
    "RESET": "\033[0m"
}

log_tamponu = []

# ------------------------------------------------------------
# 1b) Gözlem Penceresi Handler (renkli + kaynak tanımlı)
# ------------------------------------------------------------
class GozlemPenceresiHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self._last_refresh = 0.0

    def emit(self, record):
        try:
            msg = self.format(record)

            # Kaynağı otomatik tanı
            kaynak = None
            for isim, desen in KAYNAK_DESENLERI.items():
                if desen.search(msg):
                    kaynak = isim
                    break

            # Renk uygula
            if kaynak and kaynak in RENKLER:
                renkli_msg = f"{RENKLER[kaynak]}{msg}{RENKLER['RESET']}"
            else:
                renkli_msg = msg

            log_tamponu.append(renkli_msg)

            now = time.time()
            if (now - self._last_refresh) < TERM_REFRESH_INTERVAL:
                return

            self._last_refresh = now
            os.system('cls' if os.name == 'nt' else 'clear')

            for satir in list(log_tamponu)[-MAX_GORUNEN_SATIR:]:
                print(satir)

            with kaynak_lock:
                for kaynak, info in kaynak_durum.items():
                    if info["durum"] != "aktif":
                        print(f"⚠️  Uyarı: {kaynak} bağlantısı {int(time.time() - info['son_gelis'])} sn'dir yok!")

        except Exception:
            pass

# ------------------------------------------------------------
# 1c) Loglama Yapılandırması
# ------------------------------------------------------------
# Dosya loglama (rotasyonlu)
file_handler = RotatingFileHandler(
    LOG_DOSYASI,
    maxBytes=LOG_MAX_BYTES,
    backupCount=LOG_BACKUP_COUNT,
    encoding='utf-8'
)
file_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))

# Terminal loglama (renkli gözlem penceresi)
term_handler = GozlemPenceresiHandler()
term_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))

# Asenkron log kuyruğu
log_queue = queue.Queue(-1)
queue_handler = logging.handlers.QueueHandler(log_queue)
queue_listener = logging.handlers.QueueListener(log_queue, term_handler, file_handler)

# Werkzeug logger’ı
werk_log = logging.getLogger('werkzeug')
werk_log.setLevel(logging.INFO)
werk_log.handlers.clear()
werk_log.addHandler(queue_handler)

# Listener başlat
queue_listener.start()

# ------------------------------------------------------------
# 2) Bağlantı Sağlık Kontrolü
# ------------------------------------------------------------
def kaynak_guncelle(kaynak_adi):
    now = time.time()
    with kaynak_lock:
        info = kaynak_durum.get(kaynak_adi)
        if info is not None:
            info["son_gelis"] = now
            if info["durum"] != "aktif":
                info["durum"] = "aktif"
                werk_log.info(f"{kaynak_adi} bağlantısı geri geldi.")

def kaynak_kontrol():
    while True:
        simdi = time.time()
        with kaynak_lock:
            for kaynak, info in kaynak_durum.items():
                # Zaman aşımı
                if simdi - info["son_gelis"] > KAYNAK_ZAMAN_ASIMI:
                    # İlk kez "bağlantı yok"
                    if info["durum"] != "bağlantı yok":
                        info["durum"] = "bağlantı yok"
                        son_uyari_zamani[kaynak] = simdi
                        werk_log.warning(f"{kaynak} bağlantısı {KAYNAK_ZAMAN_ASIMI} sn'dir yok!")
                    else:
                        # Durum zaten "bağlantı yok": tekrar uyarı bastırma
                        if simdi - son_uyari_zamani[kaynak] > UYARI_TEKRAR_SURESI:
                            son_uyari_zamani[kaynak] = simdi
                            werk_log.warning(f"{kaynak} bağlantısı hâlâ yok!")
        time.sleep(KONTROL_ARALIGI)

# Sağlık kontrolünü arka planda başlat
threading.Thread(target=kaynak_kontrol, daemon=True).start()

# ------------------------------------------------------------
# 3) Flask Uygulaması + CORS + Rate Limiting
# ------------------------------------------------------------
app = Flask(__name__)
CORS(app)

if RATE_LIMIT_AVAILABLE:
    limiter = Limiter(
        get_remote_address,
        app=app,
        default_limits=["200 per minute"]  # IP başına varsayılan limit
    )
    werk_log.info("Rate limiting etkin: 200/dakika IP başına.")
else:
    werk_log.info("Flask-Limiter bulunamadı, rate limiting devre dışı.")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
werk_log.info(f"📁 Uygulama dizini: {BASE_DIR}")

# App Inventor/Arduino trafiğinde bağlantı durumunu otomatik güncelle
@app.before_request
def otomatik_kaynak_guncelle():
    path = request.path or ""
    if path.startswith("/arduino"):
        kaynak_guncelle("Arduino")
    else:
        # App Inventor uygulaması, /arduino* dışındaki tüm API isteklerini kullanır
        kaynak_guncelle("App Inventor")

# ------------------------------------------------------------
# 4) Endpoint’ler
# ------------------------------------------------------------
@app.route('/ping')
def ping():
    kaynak_guncelle("App Inventor")
    return jsonify({"status": "ok"})

@app.route('/arduino_ping')
def arduino_ping():
    kaynak_guncelle("Arduino")
    return jsonify({"status": "ok"})

# 1) Kullanıcı Girişi (Admin ve Normal) + LOG
@app.route('/giris', methods=['POST'])
def giris():
    veri = request.get_json(silent=True)
    if not veri:
        return jsonify({"durum": "hata", "mesaj": "Geçersiz JSON"}), 400

    kullanici_adi = veri.get("kullanici_adi")
    sifre         = veri.get("sifre")
    if not kullanici_adi or not sifre:
        return jsonify({"durum": "hata", "mesaj": "Eksik alan"}), 400

    # Güvenli/minimal log: parolayı veya ham kullanıcı verisini yazma
    werk_log.info(f"Giriş denemesi: kullanıcı='{kullanici_adi}'")

    if admin_giris_kontrol(kullanici_adi, sifre):
        werk_log.info(f"Admin girişi başarılı: '{kullanici_adi}'")
        return jsonify({"durum": "admin", "mesaj": "Admin girişi başarılı"}), 200

    veriler = get_kullanicilar()
    if kullanici_adi in veriler and str(veriler[kullanici_adi].get("sifre")) == str(sifre):
        werk_log.info(f"Kullanıcı girişi başarılı: '{kullanici_adi}'")
        return jsonify({
            "durum": "basarili",
            "mesaj": "Giriş başarılı",
            "traktorler":     veriler[kullanici_adi].get("traktorler", []),
            "traktor_idleri": veriler[kullanici_adi].get("traktor_idleri", [])
        }), 200

    werk_log.info(f"Giriş başarısız: '{kullanici_adi}'")
    return jsonify({"durum": "hata", "mesaj": "Geçersiz kullanıcı"}), 401

# Yeni: Kullanıcı Çıkış + LOG
@app.route('/cikis', methods=['POST'])
def cikis():
    veri = request.get_json(silent=True) or {}
    kullanici_adi = veri.get("kullanici_adi")
    if not kullanici_adi:
        return jsonify({"durum": "hata", "mesaj": "Kullanıcı adı eksik"}), 400

    werk_log.info(f"Kullanıcı çıkışı: '{kullanici_adi}'")
    return jsonify({"durum": "basarili", "mesaj": f"{kullanici_adi} çıkış yaptı"}), 200

# 2) Yeni Kullanıcı / Traktör Kayıt
@app.route('/kayit', methods=['POST'])
def kayit():
    veri = request.get_json(silent=True)
    if not veri:
        return jsonify({"durum": "hata", "mesaj": "Geçersiz JSON"}), 400

    kullanici_adi = veri.get("kullanici_adi")
    sifre         = veri.get("sifre")
    traktorler    = veri.get("traktorler", [])
    if not kullanici_adi or not sifre or not traktorler:
        return jsonify({"durum": "hata", "mesaj": "Eksik veri"}), 400

    sonuc = yeni_kullanici_ve_traktor_ekle(kullanici_adi, sifre, traktorler)
    status = 409 if sonuc.get("durum") == "hata" else 201
    return jsonify(sonuc), status

# 3) Kullanıcı Silme
@app.route('/kullanici_sil', methods=['POST'])
def silme():
    veri = request.get_json(silent=True)
    if not veri:
        return jsonify({"durum": "hata", "mesaj": "Geçersiz JSON"}), 400

    kullanici_adi = veri.get("kullanici_adi")
    if not kullanici_adi:
        return jsonify({"durum": "hata", "mesaj": "Kullanıcı eksik"}), 400

    sonuc = kullanici_sil(kullanici_adi)
    status = 200 if sonuc.get("durum") == "basarili" else 404
    return jsonify(sonuc), status

# 4) Veri Alanları Listesi
@app.route('/veri_alanlari', methods=['GET'])
def veri_alanlari():
    try:
        alanlar = get_veri_alanlari()
        return jsonify({"alanlar": alanlar}), 200
    except Exception as e:
        logging.getLogger(__name__).exception("Alan okuma hatası")
        return jsonify({"alanlar": []}), 500

# 5) Ortak Veri İşleme Fonksiyonu
def islem_veri_gonder(kaynak_adi, veri_json):
    """
    Ortak veri işleme fonksiyonu.
    kaynak_adi: "App Inventor" veya "Arduino"
    veri_json: request.get_json() ile alınan dict
    """
    try:
        # 1. Bağlantı güncelle
        kaynak_guncelle(kaynak_adi)

        # 2. JSON doğrulama
        if not veri_json:
            werk_log.warning(f"{kaynak_adi} veri isteği: Geçersiz veya boş JSON")
            return {"durum": "hata", "mesaj": "Geçersiz JSON"}, 400

        traktor_id = veri_json.get("traktor_id")

        # 3. Esnek veri alanı yakalama
        veri_icerik = (
            veri_json.get("veri")
            or veri_json.get("guncel_degerler")
            or next((v for v in veri_json.values() if isinstance(v, dict)), {})
        )

        # 4. Temel doğrulama
        if not traktor_id:
            return {"durum": "hata", "mesaj": "traktor_id eksik"}, 400
        if not isinstance(veri_icerik, dict):
            return {"durum": "hata", "mesaj": "Veri dict formatında olmalı"}, 400

        # 5. Loglama
        werk_log.info(
            f"{kaynak_adi} veri alındı: traktor_id={traktor_id}, alan_sayisi={len(veri_icerik)}"
        )

        # 6. Veriyi işle
        sonuc = kayit_verisini_isle(traktor_id, veri_icerik)
        return sonuc, 200

    except Exception as e:
        werk_log.exception(f"{kaynak_adi} veri işleme hatası: {e}")
        return {"durum": "hata", "mesaj": "Sunucu hatası"}, 500


# ------------------------------------------------------------
# Endpoint’ler
# ------------------------------------------------------------
# 5.1 APP Inventor'un veri gönderdiği endpoint
@app.route('/veri', methods=['POST'])
def veri_gonder():
    veri_json = request.get_json(silent=True)
    sonuc, status = islem_veri_gonder("App Inventor", veri_json)
    return jsonify(sonuc), status

# 5.2 Arduino'un veri gönderdiği endpoint
@app.route('/arduino_veri', methods=['POST'])
def arduino_veri():
    veri_json = request.get_json(silent=True)
    sonuc, status = islem_veri_gonder("Arduino", veri_json)
    return jsonify(sonuc), status


# 6) /veri_getir → Okuma
@app.route("/veri_getir", methods=["POST"])
def veri_getir():
    req = request.get_json(silent=True) or {}
    traktor_id = req.get("traktor_id")
    data = veri_dosyasi_oku(traktor_id)

    if not data or (isinstance(data, dict) and data.get("durum") == "hata"):
        return jsonify({
            "durum": "hata",
            "mesaj": f"Geçersiz traktör ID: {traktor_id}"
        }), 404

    veri_alanlari_raw   = data.get("veri_alanlari", {})
    guncel_degerler_raw = data.get("guncel_degerler", {})

    guncel_degerler = []
    for alan, deger in (guncel_degerler_raw or {}).items():
        # Tip alma: çoğunlukla sözlük (yeni şema). Eski şema desteği korunur.
        if isinstance(veri_alanlari_raw, dict):
            tip = (veri_alanlari_raw.get(alan, {}) or {}).get("tip", "metin")
        else:
            tip = "metin"
            for item in veri_alanlari_raw:
                if item.get("alan") == alan:
                    tip = item.get("tip", "metin")
                    break
        guncel_degerler.append([alan, deger])

    return jsonify({
        "durum": "basarili",
        "veri": {
            "guncel_degerler": guncel_degerler
        }
    }), 200

# 7) Veri Alanı Ekleme
@app.route("/veri_alani_ekle", methods=["POST"])
def endpoint_veri_alani_ekle():
    veri = request.get_json(silent=True) or {}
    alan_adi = veri.get("alan")
    alan_tipi = veri.get("tip")

    if not alan_adi or not alan_tipi:
        return jsonify({"durum": "hata", "mesaj": "Eksik parametre"}), 400

    sonuc = veri_alani_ekle(alan_adi, alan_tipi)
    status = 200 if sonuc.get("durum") == "basarili" else 409
    return jsonify(sonuc), status

# 8) Veri Alanı Silme
@app.route('/veri_alani_sil', methods=['POST'])
def endpoint_veri_alani_sil():
    veri = request.get_json(silent=True) or {}
    alan_adi = veri.get("alan")

    if not alan_adi:
        return jsonify({"durum": "hata", "mesaj": "Alan adı eksik"}), 400

    sonuc = veri_alani_sil(alan_adi)
    status = 200 if sonuc.get("durum") == "basarili" else 404
    return jsonify(sonuc), status

# Basit healthcheck (NGINX/Gunicorn için)
@app.route('/healthz', methods=['GET'])
def healthz():
    return jsonify({"status": "ok"}), 200

# ------------------------------------------------------------
# 5) Sunucu
# ------------------------------------------------------------
if __name__ == "__main__":
    werk_log.info("🚀 Geliştirme sunucusu başlatılıyor (üretimde Gunicorn + gevent kullanın).")
    # Not: Üretimde şu komut önerilir:
    # gunicorn -w 4 -k gevent app:app --bind 0.0.0.0:5000 --worker-connections 1000
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)