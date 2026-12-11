import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")


def butonlari_dinle_ve_sil():
    if not TELEGRAM_TOKEN:
        print("⚠️ TELEGRAM_BOT_TOKEN bulunamadı!")
        return

    print("🤖 Telegram Buton Dinleyicisi Aktif! (Telefondaki 'Sohbetten Sil' butonuna bastığın an mesaj silinir)")
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
    offset = None

    while True:
        try:
            params = {"timeout": 20}
            if offset is not None:
                params["offset"] = offset

            r = requests.get(url, params=params, timeout=25)
            if r.status_code != 200:
                time.sleep(2)
                continue

            veri = r.json()
            for guncelleme in veri.get("result", []):
                offset = guncelleme["update_id"] + 1
                cb = guncelleme.get("callback_query")
                if not cb:
                    continue

                data = cb.get("data", "")
                msg = cb.get("message", {})
                chat_id = msg.get("chat", {}).get("id")
                msg_id = msg.get("message_id")

                if data == "sil_mesaj" and chat_id and msg_id:
                    sil_yanit = requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/deleteMessage",
                        json={"chat_id": chat_id, "message_id": msg_id},
                        timeout=10
                    )
                    requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/answerCallbackQuery",
                        json={
                            "callback_query_id": cb.get("id"),
                            "text": "🗑 İlan sohbetten silindi!" if sil_yanit.status_code == 200 else "Silinemedi (48 saatten eski olabilir)."
                        },
                        timeout=10
                    )
                    print(f"🗑 Mesaj silindi (ID: {msg_id})")
        except Exception:
            time.sleep(3)


if __name__ == "__main__":
    butonlari_dinle_ve_sil()