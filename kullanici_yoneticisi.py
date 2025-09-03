import os
import json
from datetime import datetime
from threading import Lock

# Dizinler ve yollar
BASE_DIR           = os.path.dirname(os.path.abspath(__file__))
KULLANICILAR_PATH  = os.path.join(BASE_DIR, "kullanicilar.json")
VERI_ALANLARI_PATH = os.path.join(BASE_DIR, "veri_alanlari.json")
SAYAC_PATH         = os.path.join(BASE_DIR, "sayaclar.json")
VERI_KLASORU       = os.path.join(BASE_DIR, "Kullanicilarin_Verileri")

# Çoklu istemci/işlem için dosya kilidi
dosya_kilidi = Lock()

def format_id(id_str: str) -> str:
    return id_str.replace("-", "_")

def admin_giris_kontrol(kullanici_adi, sifre):
    return kullanici_adi == "admin" and sifre == "980086"

def get_kullanicilar():
    try:
        with dosya_kilidi:
            if os.path.exists(KULLANICILAR_PATH):
                with open(KULLANICILAR_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
    except Exception as e:
        print("❌ kullanicilar.json okunamadı:", e)
    return {}

def save_kullanicilar(data):
    try:
        with dosya_kilidi:
            with open(KULLANICILAR_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        print("💾 kullanicilar.json güncellendi.")
    except Exception as e:
        print("❌ Kullanıcı verisi kaydedilemedi:", e)

def get_veri_alanlari():
    try:
        with dosya_kilidi:
            if os.path.exists(VERI_ALANLARI_PATH):
                with open(VERI_ALANLARI_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            return {}
    except Exception as e:
        print("Veri alanları okunamadı:", e)
        return {}

def _normalize_tip(tip: str) -> str:
    if not isinstance(tip, str):
        return "metin"
    t = tip.strip().lower()
    mapping = {
        "sayısal": "sayisal",
        "numeric": "sayisal",
        "number": "sayisal",
        "ondalık": "ondalik",
        "decimal": "ondalik",
        "bool": "mantiksal",
        "boolean": "mantiksal",
        "text": "metin",
        "string": "metin",
        "date": "tarih",
        "time": "saat",
        "secim": "seçim",
        "coklu secim": "çoklu seçim",
        "çoklu secim": "çoklu seçim",
        "multi": "çoklu seçim",
        "multi-select": "çoklu seçim",
        "multi select": "çoklu seçim",
    }
    return mapping.get(t, t)

def varsayilan_deger(tip):
    tip = _normalize_tip(tip)
    match tip:
        case "sayisal":        return 0
        case "ondalik":        return 0.0
        case "metin":          return "bos"
        case "mantiksal":      return False
        case "liste":          return []
        case "nesne":          return {}
        case "tarih" | "saat": return ""
        case "seçim":          return "bos_secim"
        case "çoklu seçim":    return []
        case "dosya":          return "bos_dosya"
        case "konum":          return {"lat": "bos", "lng": "bos"}
        case "telefon":        return "bos_telefon"
        case "email":          return "bos_email"
        case "url":            return "bos_url"
        case _:                return "bos"

def _veri_alanlari_dict(sablon_raw):
    # Liste şemayı sözlüğe çevir; sözlükte tipleri normalize et
    if isinstance(sablon_raw, list):
        out = {}
        for item in sablon_raw:
            alan = item.get("alan")
            tip  = _normalize_tip(item.get("tip", "metin"))
            if alan:
                out[alan] = {"tip": tip}
        return out
    elif isinstance(sablon_raw, dict):
        return {k: {"tip": _normalize_tip(v.get("tip", "metin"))}
                for k, v in sablon_raw.items()}
    return {}

def artir_ve_getir_yil_sayaci(yil: str) -> int:
    try:
        with dosya_kilidi:
            if os.path.exists(SAYAC_PATH):
                with open(SAYAC_PATH, "r", encoding="utf-8") as f:
                    sayaclar = json.load(f)
            else:
                sayaclar = {}
            yeni_deger = int(sayaclar.get(yil, 0)) + 1
            sayaclar[yil] = yeni_deger
            with open(SAYAC_PATH, "w", encoding="utf-8") as f:
                json.dump(sayaclar, f, indent=2, ensure_ascii=False)
            return yeni_deger
    except Exception as e:
        print("❌ Sayaç güncellenemedi (atomik):", e)
        return 1

def yeni_kullanici_ve_traktor_ekle(kullanici_adi, sifre, traktorler):
    veriler = get_kullanicilar()
    if kullanici_adi in veriler:
        return {"durum": "hata", "mesaj": "Kullanıcı zaten kayıtlı"}

    # Şablonu oku ve sözlüğe sabitle
    veri_sablonu_raw = get_veri_alanlari()
    veri_sablonu = _veri_alanlari_dict(veri_sablonu_raw)
    if not veri_sablonu:
        return {"durum": "hata", "mesaj": "Veri alanları tanımlı değil"}

    # ID
    yil = str(datetime.now().year)
    kullanici_sirasi = artir_ve_getir_yil_sayaci(yil)
    kullanici_id_raw = f"{yil}-{kullanici_sirasi:03d}"
    kullanici_id = format_id(kullanici_id_raw)

    # Klasör
    try:
        os.makedirs(VERI_KLASORU, exist_ok=True)
    except Exception as e:
        print("❌ Klasör oluşturulamadı:", e)

    # Başlangıç değerleri
    degerler_baslangic = {}
    for alan_adi, ozellikler in veri_sablonu.items():
        tip = _normalize_tip(ozellikler.get("tip", "metin"))
        degerler_baslangic[alan_adi] = varsayilan_deger(tip)

    id_listesi = []
    for index, traktor in enumerate(traktorler, start=1):
        traktor_id = format_id(f"{kullanici_id}-TR{index}")
        id_listesi.append({"traktor": traktor, "id": traktor_id})

        dosya_yolu = os.path.join(VERI_KLASORU, f"{traktor_id}_Veri_Alanlari.json")
        if not os.path.exists(dosya_yolu):
            try:
                with dosya_kilidi:
                    with open(dosya_yolu, "w", encoding="utf-8") as f:
                        json.dump({
                            "traktor_id": traktor_id,
                            "veri_alanlari": veri_sablonu,  # daima dict
                            "guncel_degerler": {
                                "Traktör": traktor,
                                **degerler_baslangic
                            },
                        }, f, indent=2, ensure_ascii=False)
            except Exception as e:
                print(f"❌ Dosya oluşturulurken hata: {e}")

    veriler[kullanici_adi] = {
        "sifre": sifre,
        "kullanici_id": kullanici_id,
        "traktorler": [item["traktor"] for item in id_listesi],
        "traktor_idleri": id_listesi
    }
    save_kullanicilar(veriler)
    return {
        "durum": "basarili",
        "mesaj": "Kayıt başarılı",
        "kullanici_id": kullanici_id,
        "traktor_idleri": id_listesi
    }

def get_traktorler_for_user(kullanici_adi, sifre):
    veriler = get_kullanicilar()
    kullanici = veriler.get(kullanici_adi)
    if not kullanici or kullanici.get("sifre") != sifre:
        return None
    return kullanici.get("traktorler", [])

def kullanici_sil(kullanici_adi):
    veriler = get_kullanicilar()
    if kullanici_adi not in veriler:
        return {"durum": "hata", "mesaj": "Kullanıcı bulunamadı"}

    try:
        traktor_idleri = veriler[kullanici_adi].get("traktor_idleri", [])
        for trakt in traktor_idleri:
            traktor_id = trakt.get("id")
            if traktor_id:
                dosya_yolu = os.path.join(VERI_KLASORU, f"{traktor_id}_Veri_Alanlari.json")
                if os.path.exists(dosya_yolu):
                    with dosya_kilidi:
                        os.remove(dosya_yolu)
                        print(f"🗑️ Silindi: {dosya_yolu}")
                else:
                    print(f"⚠️ Dosya bulunamadı: {dosya_yolu}")

        del veriler[kullanici_adi]
        save_kullanicilar(veriler)
        return {"durum": "basarili", "mesaj": "Kullanıcı ve traktör verileri silindi."}

    except Exception as e:
        print("❌ Silme işlemi hatası:", e)
        return {"durum": "hata", "mesaj": "Silme sırasında hata oluştu."}

def tipi_dogrula_ve_donustur(gelen_veri: dict, alan_tipi_map: dict) -> dict:
    for alan, deger in list(gelen_veri.items()):
        tip = _normalize_tip(alan_tipi_map.get(alan, "metin"))

        # Boş string → tipin varsayılanı
        if deger == "":
            gelen_veri[alan] = varsayilan_deger(tip)
            continue

        # None ise dokunma
        if deger is None:
            continue

        try:
            if tip in ("sayisal", "ondalik"):
                if isinstance(deger, str):
                    try:
                        gelen_veri[alan] = float(deger.replace(",", "."))
                    except ValueError:
                        print(f"⚠️ {alan}: '{deger}' float dönüşüm hatası")
                elif isinstance(deger, (int, float)):
                    gelen_veri[alan] = float(deger)
                else:
                    print(f"⚠️ {alan}: Beklenmeyen veri tipi → {type(deger)}")
            elif tip == "mantiksal":
                if isinstance(deger, str):
                    gelen_veri[alan] = deger.strip().lower() in ("1", "true", "evet", "yes", "doğru", "dogru")
                else:
                    gelen_veri[alan] = bool(deger)
            elif tip == "metin":
                gelen_veri[alan] = str(deger)
            # Diğer tipler için şimdilik gelen değeri koru
        except Exception as e:
            print(f"⚠️ {alan} için dönüşüm hatası: {deger} → {tip} ({e})")

    return gelen_veri

def kayit_verisini_isle(traktor_id, veri):
    dosya_yolu = os.path.join(VERI_KLASORU, f"{traktor_id}_Veri_Alanlari.json")
    if not os.path.exists(dosya_yolu):
        return {"guncel_degerler": []}

    with dosya_kilidi:
        with open(dosya_yolu, "r", encoding="utf-8") as f:
            mevcut = json.load(f)

        # Şablonu sözlüğe sabitle ve tipleri normalize et
        sablon = _veri_alanlari_dict(mevcut.get("veri_alanlari", {}))
        alan_tip_map = {alan: _normalize_tip(oz.get("tip", "metin")) for alan, oz in sablon.items()}

        # Tip doğrulama/dönüştürme
        veri = tipi_dogrula_ve_donustur(veri, alan_tip_map)

        # Bilinmeyen alanları şablona ekle (tahminî tip)
        for key, val in list(veri.items()):
            if key not in alan_tip_map:
                if isinstance(val, str):
                    yeni_tip = "metin"
                elif isinstance(val, (int, float)):
                    yeni_tip = "sayisal"
                elif isinstance(val, bool):
                    yeni_tip = "mantiksal"
                else:
                    yeni_tip = "metin"
                yeni_tip = _normalize_tip(yeni_tip)
                sablon[key] = {"tip": yeni_tip}
                alan_tip_map[key] = yeni_tip

        mevcut["veri_alanlari"] = sablon
        mevcut.setdefault("guncel_degerler", {}).update(veri)

        with open(dosya_yolu, "w", encoding="utf-8") as f:
            json.dump(mevcut, f, indent=3, ensure_ascii=False)

    guncel_raw = mevcut.get("guncel_degerler", {}) or {}
    guncel_liste = [[str(k), v] for k, v in guncel_raw.items()]
    return {"guncel_degerler": guncel_liste}

def veri_dosyasi_oku(traktor_id):
    dosya_yolu = os.path.join(VERI_KLASORU, f"{traktor_id}_Veri_Alanlari.json")
    if not os.path.exists(dosya_yolu):
        return {"durum": "hata", "mesaj": "Traktör ID geçersiz"}
    try:
        with open(dosya_yolu, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print("Veri dosyası okunamadı:", e)
        return {"durum": "hata", "mesaj": "Dosya okunamadı"}

def veri_alani_ekle(alan_adi, alan_tipi):
    try:
        with dosya_kilidi:
            # Ana tanımı oku ve sabitle
            if os.path.exists(VERI_ALANLARI_PATH):
                with open(VERI_ALANLARI_PATH, "r", encoding="utf-8") as f:
                    veri_alanlari = _veri_alanlari_dict(json.load(f))
            else:
                veri_alanlari = {}

            if alan_adi in veri_alanlari:
                return {"durum": "hata", "mesaj": "Alan zaten var."}

            tip = _normalize_tip(alan_tipi)
            veri_alanlari[alan_adi] = {"tip": tip}

            with open(VERI_ALANLARI_PATH, "w", encoding="utf-8") as f:
                json.dump(veri_alanlari, f, indent=2, ensure_ascii=False)

            # Her traktör dosyasına uygula
            os.makedirs(VERI_KLASORU, exist_ok=True)
            for dosya in os.listdir(VERI_KLASORU):
                if dosya.endswith("_Veri_Alanlari.json"):
                    tam_yol = os.path.join(VERI_KLASORU, dosya)
                    try:
                        with open(tam_yol, "r", encoding="utf-8") as f:
                            veri = json.load(f)

                        sablon = _veri_alanlari_dict(veri.get("veri_alanlari", {}))
                        sablon[alan_adi] = {"tip": tip}
                        veri["veri_alanlari"] = sablon

                        guncel = veri.get("guncel_degerler", {}) or {}
                        guncel[alan_adi] = varsayilan_deger(tip)
                        veri["guncel_degerler"] = guncel

                        with open(tam_yol, "w", encoding="utf-8") as f:
                            json.dump(veri, f, indent=2, ensure_ascii=False)

                    except Exception as e:
                        print(f"❌ {dosya} için ekleme yapılamadı:", e)

        return {"durum": "basarili", "mesaj": f"{alan_adi} tüm sistemde eklendi."}

    except Exception as e:
        print("❌ veri_alani_ekle hata:", e)
        return {"durum": "hata", "mesaj": "Ekleme sırasında hata oluştu."}

def veri_alani_sil(alan_adi):
    try:
        with dosya_kilidi:
            if os.path.exists(VERI_ALANLARI_PATH):
                with open(VERI_ALANLARI_PATH, "r", encoding="utf-8") as f:
                    veri_alanlari = _veri_alanlari_dict(json.load(f))
            else:
                return {"durum": "hata", "mesaj": "Veri alanı tanımı bulunamadı."}

            if alan_adi not in veri_alanlari:
                return {"durum": "basarisiz", "mesaj": f"{alan_adi} zaten yok."}

            del veri_alanlari[alan_adi]

            with open(VERI_ALANLARI_PATH, "w", encoding="utf-8") as f:
                json.dump(veri_alanlari, f, indent=2, ensure_ascii=False)

            # Her traktör dosyasından alanı sil
            if os.path.isdir(VERI_KLASORU):
                for dosya_adi in os.listdir(VERI_KLASORU):
                    if dosya_adi.endswith("_Veri_Alanlari.json"):
                        tam_yol = os.path.join(VERI_KLASORU, dosya_adi)
                        try:
                            with open(tam_yol, "r", encoding="utf-8") as f:
                                veri = json.load(f)

                            sablon = _veri_alanlari_dict(veri.get("veri_alanlari", {}))
                            sablon.pop(alan_adi, None)
                            veri["veri_alanlari"] = sablon

                            guncel = veri.get("guncel_degerler", {}) or {}
                            guncel.pop(alan_adi, None)
                            veri["guncel_degerler"] = guncel

                            with open(tam_yol, "w", encoding="utf-8") as f:
                                json.dump(veri, f, indent=2, ensure_ascii=False)
                        except Exception as e:
                            print(f"❌ {dosya_adi} temizlenemedi:", e)

        return {"durum": "basarili", "mesaj": f"{alan_adi} tamamen silindi."}

    except Exception as e:
        print("❌ veri_alani_sil hata:", e)
        return {"durum": "hata", "mesaj": "Silme işlemi sırasında genel hata oluştu."}

def eksik_veri_alanlarini_tamamla(traktor_dosyasi):
    sablon = _veri_alanlari_dict(traktor_dosyasi.get("veri_alanlari", {}))
    guncel = traktor_dosyasi.get("guncel_degerler", {}) or {}
    for alan, ozellik in sablon.items():
        tip = _normalize_tip(ozellik.get("tip", "metin"))
        if alan not in guncel:
            guncel[alan] = varsayilan_deger(tip)
    traktor_dosyasi["veri_alanlari"] = sablon
    traktor_dosyasi["guncel_degerler"] = guncel
    return traktor_dosyasi

def tum_traktor_dosyalarini_guncelle(dizin=VERI_KLASORU):
    if not os.path.isdir(dizin):
        return
    for dosya_adi in os.listdir(dizin):
        if dosya_adi.endswith("_Veri_Alanlari.json"):
            yol = os.path.join(dizin, dosya_adi)
            try:
                with open(yol, "r", encoding="utf-8") as f:
                    veri = json.load(f)
                veri = eksik_veri_alanlarini_tamamla(veri)
                with open(yol, "w", encoding="utf-8") as f:
                    json.dump(veri, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"❌ {dosya_adi} güncellenemedi:", e)