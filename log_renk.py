import logging
import re

# Kaynak desenleri
KAYNAK_DESENLERI = {
    "Arduino": re.compile(r"\bArduino\b", re.IGNORECASE),
    "App Inventor": re.compile(r"\bApp Inventor\b", re.IGNORECASE),
    "Sunucu": re.compile(r"\bserver\b|\bendpoint\b", re.IGNORECASE),
    "İstemci": re.compile(r"\bclient\b|\brequest\b", re.IGNORECASE)
}

# Renk kodları
RENKLER = {
    "Arduino": "\033[92m",         # Haki yeşil
    "App Inventor": "\033[95m",    # Mor
    "Sunucu": "\033[94m",          # Mavi
    "İstemci": "\033[93m",         # Sarı
    "RESET": "\033[0m"
}

log_tamponu = []

class GozlemPenceresiHandler(logging.Handler):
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
            print(renkli_msg)

        except Exception as e:
            print(f"Log yazım hatası: {e}")