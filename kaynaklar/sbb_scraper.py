import os
import sys
from playwright.sync_api import sync_playwright
import time
import io
import re
from urllib.parse import urljoin
from pypdf import PdfReader
from docx import Document
from bs4 import BeautifulSoup


def _with_retry(func, *args, retries: int = 3, bekleme: float = 3.0, **kwargs):
    """Basit tekrar-deneme yardımcı fonksiyonu: ağ kopmaları için."""
    son_hata = None
    for deneme in range(1, retries + 1):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            son_hata = e
            if deneme < retries:
                time.sleep(bekleme * deneme)
    raise son_hata

ANA_DIZIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ANA_DIZIN not in sys.path:
    sys.path.insert(0, ANA_DIZIN)

from analiz_motoru import basliktan_elenir_mi


def dosyadan_metin_ve_uzanti_cikar(icerik_baytlari: bytes, content_type: str, content_disp: str) -> tuple[str, str]:
    bilgi = f"{content_type} {content_disp}".lower()

    if "pdf" in bilgi or icerik_baytlari[:4] == b"%PDF":
        reader = PdfReader(io.BytesIO(icerik_baytlari))
        sayfalar = [sayfa.extract_text() or "" for sayfa in reader.pages]
        return "\n".join(sayfalar), ".pdf"

    if "word" in bilgi or "docx" in bilgi or icerik_baytlari[:4] == b"PK\x03\x04":
        doc = Document(io.BytesIO(icerik_baytlari))
        paragraflar = [p.text for p in doc.paragraphs if p.text.strip()]
        tablolar = []
        for tablo in doc.tables:
            for satir in tablo.rows:
                hucreler = [h.text.strip() for h in satir.cells if h.text.strip()]
                if hucreler:
                    tablolar.append(" | ".join(hucreler))
        return "\n".join(paragraflar + tablolar), ".docx"

    soup = BeautifulSoup(icerik_baytlari.decode("utf-8", errors="ignore"), "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    return soup.get_text(separator="\n"), ".html"


def temiz_dosya_adi(metin: str, uzanti: str) -> str:
    temiz = re.sub(r'[^a-zA-Z0-9çğıöşüÇĞİÖŞÜ _-]', '', metin).strip()
    temiz = re.sub(r'\s+', '_', temiz)[:50] or "Ilan_Sartnamesi"
    return f"{temiz}{uzanti}"


def sbb_ilanlari_ve_detaylari_getir(sayfa_limiti: int = 25, incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    ilanlar = []
    ana_url = "https://kamuilan.sbb.gov.tr/"

    print("🔍 Kamu İlan (SBB) hızlı taranıyor...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        try:
            page.goto(ana_url, wait_until="domcontentloaded", timeout=35000)
            page.wait_for_selector("a[href*='ilanDetay.aspx']", timeout=15000)
            time.sleep(1.5)

            ham_liste = page.evaluate("""() => {
                const links = Array.from(document.querySelectorAll("a[href*='ilanDetay.aspx']"));
                return links.map(a => ({
                    href: a.getAttribute('href'),
                    text: a.innerText.trim()
                }));
            }""")

            gorulen_metinler = set()
            aday_ilanlar = []

            for item in ham_liste:
                if len(aday_ilanlar) >= sayfa_limiti:
                    break

                href = item.get("href") or ""
                metin = item.get("text") or ""

                if len(metin) < 8 or metin in gorulen_metinler:
                    continue
                gorulen_metinler.add(metin)

                satirlar = [s.strip() for s in metin.splitlines() if s.strip()]
                kurum = satirlar[0] if satirlar else "Kamu Kurumu"
                baslik = " - ".join(satirlar[1:]) if len(satirlar) > 1 else kurum
                tam_link = urljoin(ana_url, href)

                anahtar = f"Kamu İlan (SBB)|{kurum.strip()}|{baslik.strip()}|"

                # 1. Hız Kilidi: Daha önce incelendiyse PDF'ini HİÇ indirme
                if anahtar in incelenmis_anahtarlar:
                    continue

                # 2. Hız Kilidi: Başlıkta yasak unvan varsa PDF'ini HİÇ indirme
                if basliktan_elenir_mi(kurum, baslik):
                    continue

                aday_ilanlar.append({
                    "kaynak": "Kamu İlan (SBB)",
                    "kurum": kurum,
                    "baslik": baslik,
                    "link": ana_url,
                    "indirme_linki": tam_link,
                    "detay_metni": "",
                    "dosya_baytlari": None,
                    "dosya_adi": ""
                })

            print(f"⚡ SBB üzerinden filtreden geçen {len(aday_ilanlar)} yeni aday ilan indiriliyor...")

            for idx, ilan in enumerate(aday_ilanlar, 1):
                try:
                    yanit = context.request.get(
                        ilan["indirme_linki"],
                        headers={"Referer": ana_url},
                        timeout=20000
                    )
                    if yanit.status == 200:
                        baytlar = yanit.body()
                        c_type = yanit.headers.get("content-type", "")
                        c_disp = yanit.headers.get("content-disposition", "")
                        ham_detay, uzanti = dosyadan_metin_ve_uzanti_cikar(baytlar, c_type, c_disp)
                        temiz = "\n".join([s.strip() for s in ham_detay.splitlines() if s.strip()])
                        ilan["detay_metni"] = temiz[:18000]
                        if uzanti in [".pdf", ".docx"] and len(baytlar) > 500:
                            ilan["dosya_baytlari"] = baytlar
                            ilan["dosya_adi"] = temiz_dosya_adi(ilan["kurum"], uzanti)
                        print(f"   📄 [{idx}/{len(aday_ilanlar)}] {ilan['kurum'][:35]}... ({len(ilan['detay_metni'])} karakter)")
                        ilanlar.append(ilan)
                except Exception as e:
                    print(f"   ⚠️ Dosya indirme atlandı ({idx}): {ilan['kurum'][:30]} -> Zaman aşımı")

        except Exception as e:
            print(f"⚠️ SBB tarama hatası: {e}")
        finally:
            browser.close()

    return ilanlar