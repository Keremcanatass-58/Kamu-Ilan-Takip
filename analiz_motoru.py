import os
import json
import time
from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class IlanAnalizSonucu(BaseModel):
    uygun: bool = Field(
        description="Aday bu ilandaki kadrolardan EN AZ BİRİNE resmen başvurabiliyorsa True, hiçbirine başvuramazsa False."
    )
    uygunluk_skoru: int = Field(
        description="0-100 arası puan. Uygun değilse 0-40; Türkiye geneli uygunsa 75-85; Kocaeli veya İstanbul kadrosu varsa 92-100."
    )
    hedef_lokasyon_var_mi: bool = Field(
        description="Adayın başvurabileceği kadrolar arasında Kocaeli veya İstanbul (veya ilçeleri) varsa True, yoksa False."
    )
    uygun_kadrolar: list[str] = Field(
        description="Adayın başvurabileceği spesifik kadrolar, kontenjan ve şehirleri (Örn: 'Büro Personeli (3001) - 5 Kişi - Kocaeli')."
    )
    sinav_mulakat_durumu: str = Field(
        description="Alım yöntemini net belirt: 'Mülakatsız (Doğrudan KPSS Puan Sıralaması)' veya 'Sözlü Mülakat Var' veya 'Uygulamalı Sınav + Sözlü Mülakat Var' veya 'Duyuru Detayında İncelenmeli'."
    )
    sehirler: str = Field(
        description="Adayın başvurabileceği kadroların bulunduğu şehirler."
    )
    son_basvuru_tarihi: str = Field(
        description="İlandaki son başvuru tarihi ve saati."
    )
    kpss_sarti: str = Field(
        description="İstenen KPSS puan türü ve taban puan şartı (Örn: 'KPSSP93 - Taban puan şartı yok' veya 'KPSSP93 en az 60')."
    )
    gerekli_belgeler: list[str] = Field(
        description="İlandan çıkarılan gerekli evrak/belge listesi (Örn: ['Diploma', 'Ön Lisans Mezuniyet Belgesi', 'Ehliyet', 'Sigorta Kayıt Belgesi'])."
    )
    mukafat_notu: str = Field(
        description="Mülakat veya sınav ile ilgili ek ipuçları/notlar (Örn: 'Mülakatsız KPSS sıralaması tercih edilir', 'Sözlü mülakat %30 etkili')."
    )
    basvuru_rehberi: str = Field(
        description="Kısa başvuru talimatı (Örn: 'İlan.gov.tr üzerinden online başvuru yapın', 'İlan.gov.tr sayfasından ek-1 şartnameyi inceleyin')."
    )
    ozet_gerekce: str = Field(
        description="Neden uygun olduğu (özellikle 60.95 KPSS ve mülakat avantajı/dezavantajı) veya neden elendiğinin 2 cümlelik net açıklaması."
    )


YASAKLI_BASLIK_KELIMELERI = [
    "öğretim üyesi", "öğretim elemanı", "profesör", "doçent", "doktor öğretim",
    "araştırma görevlisi", "öğretim görevlisi", "akademik personel",
    "iptal ilanı", "ilanı iptal", "düzeltme ilanı", "müfettiş yardımcısı",
    "hakim", "savcı", "kaymakam", "uzman yardımcısı", "alan uzmanı",
    "denetmen yardımcısı", "kontrolör yardımcısı", "kontrolörü", "stajyer",
    "denetçi yardımcısı", "asistan", "tabip", "doktor", "eczacı", "diş tabibi",
    "hemşire", "ebe", "veteriner", "mimar", "mühendis alımı", "avukat",
    "pilot", "restoratör", "mütercim", "uzman erbaş", "sözleşmeli er",
    "erbaş", "astsubay", "subay"
]


def turkce_kucuk(metin: str) -> str:
    return (metin or "").replace("İ", "i").replace("I", "ı").lower()


def basliktan_elenir_mi(kurum: str, baslik: str) -> bool:
    birlesik = turkce_kucuk(f"{kurum} {baslik}")
    return any(yasak in birlesik for yasak in YASAKLI_BASLIK_KELIMELERI)


def akilli_metin_ozeti(detay_metni: str, limit: int = 24000) -> str:
    if len(detay_metni) <= limit:
        return detay_metni

    anahtar_kelimeler = [
        "3248", "3001", "ön lisans", "önlisans", "kpssp93", "p93",
        "internet ve ağ", "bilgisayar", "bilişim", "tekniker", "büro personeli",
        "destek personeli", "şoför", "güvenlik", "sürücü belgesi", "b sınıfı",
        "kocaeli", "istanbul", "gebze", "çayırova", "darıca", "taban puan", "60"
    ]

    baslangic = detay_metni[:11000]
    satirlar = detay_metni[11000:].splitlines()
    kritik_satirlar = []

    for i, satir in enumerate(satirlar):
        kucuk = turkce_kucuk(satir)
        if any(k in kucuk for k in anahtar_kelimeler):
            bas = max(0, i - 2)
            bit = min(len(satirlar), i + 4)
            blok = "\n".join(satirlar[bas:bit])
            if blok not in kritik_satirlar:
                kritik_satirlar.append(blok)

    ek_metin = "\n---\n".join(kritik_satirlar)
    return f"{baslangic}\n\n[KRİTİK TABLO VE NİTELİK BÖLÜMLERİ]\n{ek_metin}"[:limit]


def ilani_analiz_et(ilan: dict, profil: dict) -> dict:
    kurum = ilan.get("kurum", "")
    baslik = ilan.get("baslik", "")
    kaynak = ilan.get("kaynak", "")

    # 1. Katman: Türkçe Karakter Duyarlı Hızlı Başlık Filtresi
    if basliktan_elenir_mi(kurum, baslik):
        return {
            "uygun": False,
            "uygunluk_skoru": 5,
            "hedef_lokasyon_var_mi": False,
            "uygun_kadrolar": [],
            "sinav_mulakat_durumu": "-",
            "sehirler": "-",
            "son_basvuru_tarihi": "-",
            "kpss_sarti": "Kapsam Dışı Unvan",
            "ozet_gerekce": "Başlıkta lisans/akademik/iptal unvanı yer aldığı için ön filtrede elendi."
        }

    detay = ilan.get("detay_metni", "").strip()
    if len(detay) < 140:
        return {
            "uygun": False,
            "uygunluk_skoru": 0,
            "hedef_lokasyon_var_mi": False,
            "uygun_kadrolar": [],
            "sinav_mulakat_durumu": "-",
            "sehirler": "-",
            "son_basvuru_tarihi": "-",
            "kpss_sarti": "-",
            "ozet_gerekce": "İlan metni okunamadı (içerik yetersiz)."
        }

    islenmis_metin = akilli_metin_ozeti(detay, limit=24000)

    # 2. Katman: Gemini AI Mevzuat ve Nitelik Denetçisi
    api_key = os.getenv("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)

    prompt = f"""
Sen Türkiye kamu personeli alım mevzuatına (657 4/B, ÖSYM Nitelik Kodları: 3001, 3248, 3249 vb.) hakim çok titiz bir kariyer denetçisisin.
Aşağıdaki ADAY PROFİLİ ile İLAN METNİNİ denetle.

### ADAY PROFİLİ:
{json.dumps(profil, ensure_ascii=False, indent=2)}

### KESİN DENETİM KURALLARI (İHLAL EDİLEMEZ):
1. **Eğitim & Nitelik Kilidi:** Aday **ÖN LİSANS - İnternet ve Ağ Teknolojileri (Kod: 3248)** mezunudur. Sadece 4 yıllık Lisans (KPSSP3) veya sadece Lise (KPSSP94) arayan kadroları KESİNLİKLE ele.
2. **Alan Dışı Ön Lisans Kilidi:** İlanda geçen ön lisans kadroları YALNIZCA "Sağlık Teknikeri, Diş Protez, Ağız ve Diş Sağlığı, Hemşirelik, Ebelik, Tıbbi Sekreterlik, Paramedik, İnşaat, Makine, Harita, Elektrik, Otomotiv, Gıda, Laboratuvar" gibi özel bölümlerden oluşuyorsa ve adayın bölümü ("İnternet ve Ağ Teknolojileri / Bilgisayar") veya "Herhangi bir ön lisans programından mezun olmak (3001)" yoksa KESİNLİKLE `uygun: false` döndür.
3. **Yabancı Dil Kilidi:** YDS / YÖKDİL puanı zorunlu olan ilanları KESİNLİKLE `uygun: false` döndür.
4. **KPSS Taban Puan Kilidi:** Adayın puanı **KPSSP93: 60.95**'tir. İlanda 61 ve üzeri (örn. 65, 70, 75, 80) taban puan şartı varsa KESİNLİKLE `uygun: false` döndür. (Taban puan şartı yoksa veya 50-60 ise uygundur).
5. **Ehliyet Avantajı:** Adayın **B ve A2 sınıfı ehliyeti** aktiftir. Ön lisans şartlı ve B sınıfı ehliyet isteyen Şoför / Destek Personeli kadrolarına başvurabilir.
6. **Lokasyon Önceliği (Kocaeli & İstanbul):** Aday Kocaeli/Çayırova'da oturmaktadır. Adayın başvurabileceği kadrolar arasında **Kocaeli** veya **İstanbul** varsa `hedef_lokasyon_var_mi: true` yap ve `uygunluk_skoru` değerini **92-100** ver. Diğer iller için `hedef_lokasyon_var_mi: false` yap ve **75-85** ver.
7. **Sınav / Mülakat Tespiti:** Şartnamede sözlü sınav, mülakat veya uygulama sınavı yapılıp yapılmadığını `sinav_mulakat_durumu` alanına açıkça yaz.
8. **Web Haber / Telegram Kanal Duyuruları & Ek Tablolu Büyük Alımlar:** Kaynak "Web Haber" veya "Telegram" ise ya da şartnamede "Ek-1 tablo kurum sitesinde yayınlanmıştır" deniyorsa ve metinde adaya uygun ön lisans / 3248 / 3001 / KPSSP93 / Kocaeli / İstanbul alımı sinyali varsa (ve açıkça lisans/70+ KPSS/sağlık şartıyla elenmiyorsa) `uygun: true` ver ve gerekçede kaynak linkten detay tablonun kontrol edilmesi gerektiğini belirt.

### İLAN BİLGİLERİ:
Kaynak: {kaynak}
Kurum: {kurum}
Başlık: {baslik}
Metin:
{islenmis_metin}
"""

    time.sleep(1.5)

    for deneme in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=IlanAnalizSonucu,
                    temperature=0.05
                )
            )
            sonuc = json.loads(response.text)

            if sonuc.get("uygun"):
                if sonuc.get("hedef_lokasyon_var_mi"):
                    sonuc["uygunluk_skoru"] = max(sonuc.get("uygunluk_skoru", 95), 92)
                else:
                    sonuc["uygunluk_skoru"] = max(min(sonuc.get("uygunluk_skoru", 80), 88), 75)
            else:
                sonuc["uygunluk_skoru"] = min(sonuc.get("uygunluk_skoru", 0), 40)

            return sonuc

        except Exception as e:
            hata_metni = str(e)
            if "503" in hata_metni or "429" in hata_metni:
                bekleme = 5 * (deneme + 1)
                print(f"   ⏳ API yoğunluğu ({deneme + 1}/3), {bekleme} sn bekleniyor...")
                time.sleep(bekleme)
            else:
                print(f"   ⚠️ AI analiz hatası: {e}")
                break

    return {
        "uygun": False,
        "uygunluk_skoru": 0,
        "hedef_lokasyon_var_mi": False,
        "uygun_kadrolar": [],
        "sinav_mulakat_durumu": "-",
        "sehirler": "-",
        "son_basvuru_tarihi": "-",
        "kpss_sarti": "-",
        "ozet_gerekce": "API yoğunluğu nedeniyle analiz tamamlanamadı."
    }