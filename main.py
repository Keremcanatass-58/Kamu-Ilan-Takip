import os
import re
import html
import json
import time
import sqlite3
import threading
import requests
from datetime import datetime
from difflib import SequenceMatcher
from dotenv import load_dotenv
from kaynaklar.sbb_scraper import sbb_ilanlari_ve_detaylari_getir
from kaynaklar.kariyer_kapisi_scraper import kariyer_kapisi_ilanlari_getir
from kaynaklar.resmi_gazete_scraper import resmi_gazete_ilanlari_getir
from kaynaklar.ilan_gov_scraper import ilan_gov_kamu_ilanlari_getir
from kaynaklar.web_sosyal_scraper import google_news_ilanlari_getir, telegram_kanallari_tara
from kaynaklar.universite_scraper import universite_ilanlarini_getir
from kaynaklar.memur_net_scraper import memurlar_net_ilanlari_getir
from analiz_motoru import ilani_analiz_et, turkce_kucuk

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
DB_YOLU = "veritabani.db"


def veritabani_hazirla():
    conn = sqlite3.connect(DB_YOLU, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ilanlar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ilan_anahtari TEXT UNIQUE,
            kaynak TEXT,
            kurum TEXT,
            baslik TEXT,
            link TEXT,
            durum TEXT,
            skor INTEGER,
            telegram_msg_id INTEGER,
            son_basvuru TEXT,
            tarih TEXT,
            kart_metni TEXT
        )
    """)
    try:
        cursor.execute("ALTER TABLE ilanlar ADD COLUMN kart_metni TEXT")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()


def tum_incelenmis_anahtarlari_getir() -> set:
    conn = sqlite3.connect(DB_YOLU, timeout=30)
    cursor = conn.cursor()
    cursor.execute("SELECT ilan_anahtari FROM ilanlar")
    sonuclar = {row[0] for row in cursor.fetchall()}
    conn.close()
    return sonuclar


def veritabani_temizle(gun: int = 15):
    """15 günden eski ELENDI ve MUKERRER_ATLANDI kayıtlarını silerek veritabanını hafif tutar."""
    conn = sqlite3.connect(DB_YOLU, timeout=30)
    cursor = conn.cursor()
    cursor.execute("""
        DELETE FROM ilanlar
        WHERE durum IN ('ELENDI', 'MUKERRER_ATLANDI')
          AND tarih < date('now', ?)
    """, (f'-{gun} day',))
    silinen = cursor.rowcount
    conn.commit()
    conn.close()
    if silinen:
        print(f"🗑 Veritabanı temizlendi: {silinen} eski kayıt silindi.")


def metin_normallestir(metin: str) -> str:
    temiz = turkce_kucuk(metin or "")
    temiz = re.sub(r"[^a-z0-9ğüşıöç\s]", " ", temiz)
    durak_kelimeler = {
        "personel", "alimi", "alımı", "sozlesmeli", "sözleşmeli", "memur",
        "ilan", "ilani", "ilanı", "basvuru", "başvuru", "kpss", "kpssp93",
        "on", "ön", "lisans", "önlisans", "adet", "kisi", "kişi", "duyuru",
        "duyurusu", "haber", "son", "dakika", "rektorlugu", "rektörlüğü",
        "baskanligi", "başkanlığı", "genel", "mudurlugu", "müdürlüğü", "ve", "ile"
    }
    kelimeler = [k for k in temiz.split() if len(k) > 2 and k not in durak_kelimeler]
    return " ".join(kelimeler)


def daha_once_bildirildi_mi(ilan: dict) -> tuple[bool, str]:
    """
    Aynı ilanın farklı haber sitelerinde, Telegram kanallarında veya resmi portallarda
    tekrar bildirilmesini (hem BILDIRILDI hem de kullanıcı tarafından SILINDI kayıtları dahil) engeller.
    """
    conn = sqlite3.connect(DB_YOLU, timeout=30)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT kurum, baslik, kaynak FROM ilanlar
        WHERE durum IN ('BILDIRILDI', 'SILINDI', 'MUKERRER_ATLANDI', 'ELENDI')
        ORDER BY id DESC
    """)
    gecmis_kayitlar = cursor.fetchall()
    conn.close()

    yeni_kurum_ham = ilan.get("kurum", "")
    yeni_baslik_ham = ilan.get("baslik", "")
    yeni_birlesik = turkce_kucuk(f"{yeni_kurum_ham} {yeni_baslik_ham}")
    yeni_norm = metin_normallestir(f"{yeni_kurum_ham} {yeni_baslik_ham}")

    for eski_kurum, eski_baslik, eski_kaynak in gecmis_kayitlar:
        eski_kurum_temiz = turkce_kucuk(eski_kurum.split("-")[0].split("/")[0]).strip()
        eski_norm = metin_normallestir(f"{eski_kurum} {eski_baslik}")

        # 1. Geçmişte bildirilen gerçek kurum adı yeni haberin başlığında veya kurumunda geçiyorsa engelle
        if (
            len(eski_kurum_temiz) >= 8
            and "duyuru" not in eski_kurum_temiz
            and not eski_kurum_temiz.startswith("@")
            and eski_kurum_temiz in yeni_birlesik
        ):
            return True, f"Aynı kurum daha önce bildirildi ({eski_kurum[:35]})"

        # 2. İki haber/ilan başlığı arasındaki kelime benzerliği %55 üzerindeyse engelle
        if yeni_norm and eski_norm:
            oran = SequenceMatcher(None, yeni_norm, eski_norm).ratio()
            if oran >= 0.55:
                return True, f"Benzer başlık tespit edildi (%{int(oran*100)} eşleşme)"

            # Ortak ayırt edici anahtar kelime kontrolü (Örn: 'tarım orman 128' veya 'marmara üniversitesi şoför')
            yeni_set = set(yeni_norm.split())
            eski_set = set(eski_norm.split())
            ortak = yeni_set.intersection(eski_set)
            if len(ortak) >= 3:
                return True, f"Ortak ilan içeriği ({', '.join(list(ortak)[:3])})"

    return False, ""


def ilan_kaydet(anahtar: str, ilan: dict, durum: str, skor: int, msg_id: int = None, son_basvuru: str = "-", kart_metni: str = ""):
    conn = sqlite3.connect(DB_YOLU, timeout=30)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO ilanlar
        (ilan_anahtari, kaynak, kurum, baslik, link, durum, skor, telegram_msg_id, son_basvuru, tarih, kart_metni)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        anahtar,
        ilan.get("kaynak"),
        ilan.get("kurum"),
        ilan.get("baslik"),
        ilan.get("link"),
        durum,
        skor,
        msg_id,
        son_basvuru,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        kart_metni
    ))
    conn.commit()
    conn.close()


def telegram_mesaj_sil(msg_id: int) -> bool:
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID or not msg_id:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/deleteMessage"
    try:
        r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "message_id": msg_id}, timeout=10)
        return r.status_code == 200
    except Exception:
        return False


def varsayilan_klavye(link: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "🌐 İlanı Aç", "url": link or "https://kamuilan.sbb.gov.tr/"},
                {"text": "🗑 Kaldır", "callback_data": "sil_sor"}
            ]
        ]
    }


def klavye_guncelle(chat_id: int, msg_id: int, onay_modu: bool = False, link: str = "https://kamuilan.sbb.gov.tr/"):
    if onay_modu:
        klavye = {
            "inline_keyboard": [
                [
                    {"text": "⚠️ Evet, Kalıcı Sil", "callback_data": "sil_onay"},
                    {"text": "↩️ Vazgeç", "callback_data": "sil_iptal"}
                ]
            ]
        }
    else:
        klavye = varsayilan_klavye(link)

    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/editMessageReplyMarkup",
        json={"chat_id": chat_id, "message_id": msg_id, "reply_markup": klavye},
        timeout=10
    )


def son_silinen_ilani_geri_getir(chat_id: int):
    conn = sqlite3.connect(DB_YOLU, timeout=30)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, kart_metni, kurum, link FROM ilanlar
        WHERE durum = 'SILINDI' AND kart_metni IS NOT NULL AND kart_metni != ''
        ORDER BY id DESC LIMIT 1
    """)
    kayit = cursor.fetchone()

    if not kayit:
        conn.close()
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": "ℹ️ Geri getirilecek silinmiş bir ilan bulunamadı."},
            timeout=10
        )
        return

    kayit_id, kart_metni, kurum, link = kayit
    r = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": f"♻️ <b>GERİ GETİRİLEN İLAN</b>\n\n{kart_metni}",
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": varsayilan_klavye(link)
        },
        timeout=15
    )
    if r.status_code == 200:
        yeni_msg_id = r.json().get("result", {}).get("message_id")
        cursor.execute(
            "UPDATE ilanlar SET durum = 'BILDIRILDI', telegram_msg_id = ? WHERE id = ?",
            (yeni_msg_id, kayit_id)
        )
        conn.commit()
        print(f"\n   ♻️ Silinen ilan geri getirildi: {kurum[:40]}")
    conn.close()


def arka_plan_buton_dinleyici(durdur_olayi: threading.Event):
    if not TELEGRAM_TOKEN:
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
    offset = None

    while not durdur_olayi.is_set():
        try:
            params = {"timeout": 5}
            if offset is not None:
                params["offset"] = offset

            r = requests.get(url, params=params, timeout=10)
            if r.status_code != 200:
                time.sleep(1)
                continue

            veri = r.json()
            for guncelleme in veri.get("result", []):
                offset = guncelleme["update_id"] + 1

                mesaj = guncelleme.get("message")
                if mesaj:
                    metin = (mesaj.get("text") or "").strip().lower()
                    chat_id = mesaj.get("chat", {}).get("id")
                    if metin in ["/geri_getir", "geri getir", "/gerigetir"] and chat_id:
                        son_silinen_ilani_geri_getir(chat_id)
                    continue

                cb = guncelleme.get("callback_query")
                if not cb:
                    continue

                data = cb.get("data", "")
                msg = cb.get("message", {})
                chat_id = msg.get("chat", {}).get("id")
                msg_id = msg.get("message_id")

                if data == "sil_sor" and chat_id and msg_id:
                    klavye_guncelle(chat_id, msg_id, onay_modu=True)
                    requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/answerCallbackQuery",
                        json={"callback_query_id": cb.get("id"), "text": "Silmek için 'Evet, Kalıcı Sil' butonuna basın."},
                        timeout=10
                    )

                elif data == "sil_iptal" and chat_id and msg_id:
                    conn = sqlite3.connect(DB_YOLU)
                    cursor = conn.cursor()
                    cursor.execute("SELECT link FROM ilanlar WHERE telegram_msg_id = ?", (msg_id,))
                    row = cursor.fetchone()
                    conn.close()
                    link = row[0] if row else "https://kamuilan.sbb.gov.tr/"
                    klavye_guncelle(chat_id, msg_id, onay_modu=False, link=link)
                    requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/answerCallbackQuery",
                        json={"callback_query_id": cb.get("id"), "text": "Silme işlemi iptal edildi."},
                        timeout=10
                    )

                elif data == "sil_onay" and chat_id and msg_id:
                    silindi = telegram_mesaj_sil(msg_id)
                    if silindi:
                        conn = sqlite3.connect(DB_YOLU)
                        cursor = conn.cursor()
                        cursor.execute("UPDATE ilanlar SET durum = 'SILINDI' WHERE telegram_msg_id = ?", (msg_id,))
                        conn.commit()
                        conn.close()
                        print(f"\n   🗑 İlan onaylanarak silindi (ID: {msg_id}).")
                    requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/answerCallbackQuery",
                        json={
                            "callback_query_id": cb.get("id"),
                            "text": "🗑 Silindi! Geri getirmek için sohbete /geri_getir yazın." if silindi else "Mesaj 48 saatten eski olduğu için silinemedi."
                        },
                        timeout=10
                    )
        except Exception:
            time.sleep(2)


def modern_kart_olustur(ilan: dict, analiz: dict) -> str:
    kurum = html.escape(ilan.get("kurum", "Kamu Kurumu").upper())
    baslik = html.escape(ilan.get("baslik", ""))
    kaynak = html.escape(ilan.get("kaynak", ""))

    skor = int(analiz.get("uygunluk_skoru", 0))
    sehirler = html.escape(str(analiz.get("sehirler", "-")))
    son_basvuru = html.escape(str(analiz.get("son_basvuru_tarihi", "-")))
    kpss_sart = html.escape(str(analiz.get("kpss_sarti", "KPSSP93")))
    mulakat = html.escape(str(analiz.get("sinav_mulakat_durumu", "-")))
    gerekce = html.escape(str(analiz.get("ozet_gerekce", "")))
    belgeler = analiz.get("gerekli_belgeler", [])
    mukafat = html.escape(str(analiz.get("mukafat_notu", "")))
    rehber = html.escape(str(analiz.get("basvuru_rehberi", "-")))

    if analiz.get("hedef_lokasyon_var_mi"):
        rozet = "🚨 <b>HEDEF BÖLGE FIRSATI — KOCAELİ / İSTANBUL</b>"
    elif skor >= 85:
        rozet = "💎 <b>YÜKSEK UYUMLU KAMU İLANI</b>"
    else:
        rozet = "📋 <b>UYGUN KAMU İLANI</b>"

    dolu = max(1, min(10, round(skor / 10)))
    skor_cubugu = "🟩" * dolu + "⬜" * (10 - dolu)

    kadrolar = analiz.get("uygun_kadrolar", [])
    if kadrolar:
        kadrolar_metni = "\n".join([f"┃  ▫️ {html.escape(str(k))}" for k in kadrolar[:6]])
    else:
        kadrolar_metni = "┃  ▫️ Şartname tablosunu kontrol ediniz"

    belge_metni = ""
    if belgeler:
        belge_metni = (
            "\n━━━━━━━━━━━━━━━━━━━━"
            "\n📎 <b>Gereken Belgeler:</b>"
            + "\n".join([f"  ▫️ {html.escape(str(b))}" for b in belgeler[:6]])
        )

    mukafat_metni = ""
    if mukafat and mukafat != "-":
        mukafat_metni = f"\n🎙 <b>Mülakat / Sınav:</b> {mukafat}"

    rehber_metni = ""
    if rehber and rehber != "-":
        rehber_metni = f"\n📝 <b>Nasıl Başvurulur?</b> {rehber}"

    return (
        f"{rozet}\n\n"
        f"🏛 <b>{kurum}</b>\n"
        f"<i>{baslik}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📍 <b>Şehir:</b> {sehirler}  │  📊 <b>KPSS:</b> {kpss_sart}\n"
        f"    <i>(Puanın: 60.95)</i>\n"
        f"{mukafat_metni}\n"
        f"⏳ <b>Son Başvuru:</b> <code>{son_basvuru}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 <b>Uygun Kadrolar:</b>\n"
        f"{kadrolar_metni}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡ <b>Uyum Skoru:</b> %{skor}\n"
        f"{skor_cubugu}"
        f"{belge_metni}"
        f"{rehber_metni}\n"
        f"<blockquote>💡 {gerekce}</blockquote>\n"
        f"──────────────────\n"
        f"📡 <i>Kaynak: {kaynak}</i>"
    )


def telegram_bildirimi_gonder(ilan: dict, analiz: dict) -> tuple[int | None, str]:
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("   ⚠️ Telegram bilgileri (.env) eksik!")
        return None, ""

    mesaj = modern_kart_olustur(ilan, analiz)
    klavye = varsayilan_klavye(ilan.get("link"))

    try:
        url_msg = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": mesaj,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": klavye
        }
        r = requests.post(url_msg, json=payload, timeout=15)
        msg_id = None
        if r.status_code == 200:
            msg_id = r.json().get("result", {}).get("message_id")
            print("   📲 Modern Telegram kartı gönderildi.")
        else:
            print(f"   ⚠️ Telegram kart hatası: {r.text}")

        dosya_baytlari = ilan.get("dosya_baytlari")
        dosya_adi = ilan.get("dosya_adi")
        if dosya_baytlari and dosya_adi:
            url_doc = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendDocument"
            files = {"document": (dosya_adi, dosya_baytlari)}
            data = {
                "chat_id": TELEGRAM_CHAT_ID,
                "caption": f"📎 <b>Resmi Şartname:</b> {html.escape(ilan.get('kurum', '')[:60])}",
                "parse_mode": "HTML"
            }
            doc_r = requests.post(url_doc, data=data, files=files, timeout=30)
            if doc_r.status_code == 200:
                print(f"   📎 Resmi şartname eklendi ({dosya_adi}).")

        return msg_id, mesaj

    except Exception as e:
        print(f"   ⚠️ Telegram bağlantı hatası: {e}")
    return None, mesaj


def calistir():
    baslangic = time.time()
    print(f"\n🚀 Hızlı Akıllı Tarama Başladı: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    veritabani_hazirla()
    veritabani_temizle()

    durdur_olayi = threading.Event()
    dinleyici_thread = threading.Thread(target=arka_plan_buton_dinleyici, args=(durdur_olayi,), daemon=True)
    dinleyici_thread.start()

    with open("profil.json", "r", encoding="utf-8") as f:
        profil = json.load(f)

    incelenmisler = tum_incelenmis_anahtarlari_getir()

    # Önce resmi devlet portalları taranır (en güvenilir birincil kaynaklar)
    sbb_ilanlari = sbb_ilanlari_ve_detaylari_getir(sayfa_limiti=40, incelenmis_anahtarlar=incelenmisler)
    kk_ilanlari = kariyer_kapisi_ilanlari_getir(sayfa_limiti=30, incelenmis_anahtarlar=incelenmisler)
    ig_ilanlari = ilan_gov_kamu_ilanlari_getir(sayfa_limiti=30, incelenmis_anahtarlar=incelenmisler)
    rg_ilanlari = resmi_gazete_ilanlari_getir(sayfa_limiti=20, incelenmis_anahtarlar=incelenmisler)

    # Ardından web haberleri, açık Telegram kanalları ve genişletilmiş kaynaklar sadece resmi portallarda olmayan yeni duyuruları yakalar
    web_ilanlari = google_news_ilanlari_getir(incelenmis_anahtarlar=incelenmisler)
    tg_ilanlari = telegram_kanallari_tara(incelenmis_anahtarlar=incelenmisler)
    uni_ilanlari = universite_ilanlarini_getir(incelenmis_anahtarlar=incelenmisler)
    memur_ilanlari = memurlar_net_ilanlari_getir(incelenmis_anahtarlar=incelenmisler)

    ilanlar = sbb_ilanlari + kk_ilanlari + ig_ilanlari + rg_ilanlari + web_ilanlari + tg_ilanlari + uni_ilanlari + memur_ilanlari

    bildirilen_sayisi = 0
    elenen_sayisi = 0

    for ilan in ilanlar:
        link_eki = ilan.get("link", "").split("i=")[-1] if "i=" in ilan.get("link", "") else ""
        anahtar = f"{ilan.get('kaynak')}|{ilan.get('kurum', '').strip()}|{ilan.get('baslik', '').strip()}|{link_eki}"

        if anahtar in incelenmisler:
            continue

        mukerrer_mi, sebep = daha_once_bildirildi_mi(ilan)
        if mukerrer_mi:
            print(f"   ⏭ Mükerrer Atlandı [{ilan.get('kaynak')}]: {sebep}")
            ilan_kaydet(anahtar, ilan, "MUKERRER_ATLANDI", 0)
            continue

        print(f"\n🔎 İnceleniyor [{ilan.get('kaynak')}]: {ilan.get('kurum')} - {ilan.get('baslik')[:50]}...")
        analiz = ilani_analiz_et(ilan, profil)
        skor = analiz.get("uygunluk_skoru", 0)

        if analiz.get("uygun") and skor >= 70:
            lokasyon_notu = "KOCAELİ/İSTANBUL" if analiz.get("hedef_lokasyon_var_mi") else "DİĞER İLLER"
            print(f"   ✅ EŞLEŞTİ [{lokasyon_notu}] (Skor: {skor}) | Mülakat: {analiz.get('sinav_mulakat_durumu')}")
            msg_id, kart_metni = telegram_bildirimi_gonder(ilan, analiz)
            ilan_kaydet(
                anahtar, ilan, "BILDIRILDI", skor,
                msg_id=msg_id,
                son_basvuru=analiz.get("son_basvuru_tarihi", "-"),
                kart_metni=kart_metni
            )
            bildirilen_sayisi += 1
        else:
            print(f"   🚫 Sessizce Elendi: {analiz.get('ozet_gerekce')}")
            ilan_kaydet(anahtar, ilan, "ELENDI", skor)
            elenen_sayisi += 1

    gecen_sure = round(time.time() - baslangic, 1)
    print(f"\n🏁 Tarama {gecen_sure} saniyede tamamlandı | 📲 Bildirilen: {bildirilen_sayisi} | 🚫 Elenen: {elenen_sayisi}")

    if os.getenv("GITHUB_ACTIONS") != "true":
        print("💡 Buton ve /geri_getir komutları için 15 sn dinleniyor...")
        time.sleep(15)
    durdur_olayi.set()


def telegram_kritik_hata_bildir(hata_mesaji: str):
    """Bot çalışırken kritik bir hata olduğunda kullanıcıya Telegram üzerinden bildirim gönderir."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        mesaj = (
            f"⚠️ <b>KRİTİK HATA - KAMU İLAN BOTU</b>\n\n"
            f"📅 Tarih: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"❌ Hata: {html.escape(str(hata_mesaji)[:500])}\n\n"
            f"Lütfen Render veya yerel sunucu loglarını kontrol ediniz."
        )
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": mesaj, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=10
        )
    except Exception:
        pass


if __name__ == "__main__":
    try:
        calistir()
    except Exception as e:
        print(f"❌ KRİTİK HATA: {e}")
        telegram_kritik_hata_bildir(e)
        raise