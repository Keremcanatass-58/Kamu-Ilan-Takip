from playwright.sync_api import sync_playwright
import time
from urllib.parse import urljoin


def kariyer_kapisi_ilanlari_getir(sayfa_limiti: int = 25, incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    ilanlar = []
    ana_url = "https://kariyerkapisi.gov.tr/isealim"

    print("🔍 Kariyer Kapısı (kariyerkapisi.gov.tr/isealim) hızlı taranıyor...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 900}
        )
        page = context.new_page()

        try:
            # Retry mekanizması ile ana sayfa yükleme
            basarili = False
            for deneme in range(3):
                try:
                    page.goto(ana_url, wait_until="domcontentloaded", timeout=30000)
                    basarili = True
                    break
                except Exception as e:
                    if deneme == 2:
                        raise e
                    time.sleep(2 * (deneme + 1))

            if not basarili:
                return []

            time.sleep(2)

            for _ in range(3):
                page.mouse.wheel(0, 1500)
                time.sleep(0.5)

            dom_linkler = page.evaluate("""() => {
                const links = Array.from(document.querySelectorAll("a[href*='IlanDetay']"));
                return links.map(a => a.getAttribute('href'));
            }""")

            gorulen_linkler = set()
            aday_ilanlar = []

            for href in dom_linkler:
                if len(aday_ilanlar) >= sayfa_limiti:
                    break
                if not href or "turkiye.gov.tr" in href or "IlanDetay" not in href:
                    continue

                tam_link = urljoin("https://kariyerkapisi.gov.tr/", href)
                if tam_link in gorulen_linkler:
                    continue
                gorulen_linkler.add(tam_link)

                ilan_kodu = tam_link.split("i=")[-1] if "i=" in tam_link else ""
                if any(ilan_kodu and ilan_kodu in k for k in incelenmis_anahtarlar):
                    continue

                aday_ilanlar.append({
                    "kaynak": "Kariyer Kapısı",
                    "kurum": f"Kamu Kurumu ({ilan_kodu[:8]})",
                    "baslik": "Sözleşmeli / Kamu Personel Alımı",
                    "link": tam_link,
                    "detay_metni": "",
                    "dosya_baytlari": None,
                    "dosya_adi": ""
                })

            print(f"⚡ Kariyer Kapısı üzerinden {len(aday_ilanlar)} yeni ilan detayı çekiliyor...")

            for idx, ilan in enumerate(aday_ilanlar, 1):
                detay_sayfasi = context.new_page()
                try:
                    # Retry ile detay sayfası yükleme
                    detay_yuklendi = False
                    for deneme in range(2):
                        try:
                            detay_sayfasi.goto(ilan["link"], wait_until="domcontentloaded", timeout=25000)
                            detay_yuklendi = True
                            break
                        except Exception:
                            time.sleep(2 * (deneme + 1))
                    if not detay_yuklendi:
                        print(f"   ⚠️ Kariyer Kapısı detay atlandı ({idx}): Sayfa yüklenemedi")
                        continue

                    time.sleep(1.5)

                    govde = detay_sayfasi.inner_text("body")
                    temiz_satirlar = [
                        s.strip() for s in govde.splitlines()
                        if s.strip() and len(s.strip()) > 3
                    ]

                    yasak_satirlar = {
                        "kariyer kapısı", "anasayfa", "giriş yap", "e-devlet ile giriş",
                        "kamu ilanları", "başvur", "ilan detayı", "genel bilgiler",
                        "paylaş", "yazdır", "geri dön"
                    }
                    anlamli_satirlar = [
                        s for s in temiz_satirlar
                        if s.lower() not in yasak_satirlar and not s.lower().startswith("son başvuru")
                    ]

                    if anlamli_satirlar:
                        ilan["kurum"] = anlamli_satirlar[0][:100]
                        if len(anlamli_satirlar) > 1:
                            ilan["baslik"] = anlamli_satirlar[1][:150]

                    temiz_metin = "\n".join(temiz_satirlar)
                    if len(temiz_metin) > 200:
                        ilan["detay_metni"] = temiz_metin[:18000]

                    print(f"   📄 [{idx}/{len(aday_ilanlar)}] {ilan['kurum'][:35]} | {ilan['baslik'][:30]}... ({len(ilan['detay_metni'])} karakter)")
                    ilanlar.append(ilan)
                except Exception as e:
                    print(f"   ⚠️ Kariyer Kapısı detay atlandı ({idx}): {e}")
                finally:
                    detay_sayfasi.close()

        except Exception as e:
            print(f"⚠️ Kariyer Kapısı tarama hatası: {e}")
        finally:
            browser.close()

    return ilanlar