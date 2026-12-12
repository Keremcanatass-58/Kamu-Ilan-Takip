import os
import threading
import time
import subprocess
import sys
from flask import Flask

app = Flask(__name__)

@app.route("/")
def index():
    return "🤖 Kamu İlan Takip Botu 7/24 Aktif ve Çalışıyor!", 200

def arka_plan_tarayici():
    # Render ilk açılışta biraz beklesin
    time.sleep(10)
    while True:
        print("\n⏳ Render Zamanlanmış Tarama Başlatılıyor...", flush=True)
        try:
            subprocess.run([sys.executable, "main.py"], check=True)
        except Exception as e:
            print(f"⚠️ Tarama hatası: {e}", flush=True)

        # Her 3 dakikada bir (180 saniye) tekrar çalıştır
        print("💤 Sonraki tarama için 3 dakika bekleniyor...", flush=True)
        time.sleep(180)

if __name__ == "__main__":
    # Arka plan tarayıcı thread'ini başlat
    t = threading.Thread(target=arka_plan_tarayici, daemon=True)
    t.start()

    # Flask sunucusunu başlat (Render port ataması yapar)
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
