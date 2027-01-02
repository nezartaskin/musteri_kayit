"""Müşteri Kayıt - yalnızca Client. Başka bilgisayara bu programın exe'si kurulur."""
import ssl, base64, csv, hashlib, io, json, os, queue, re, subprocess, sys, threading, time
import urllib.error, urllib.request
import xml.etree.ElementTree as ET
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from datetime import date, datetime
try:
    from surum import SURUM, REPO  # GitHub derlemesi oluşturur
except ImportError:
    SURUM, REPO = 0, ""

KLASOR = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
AYAR_KLASORU = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "MusteriKayitClient")
BULUT_URL = "https://vaakufxfaxpjjfvikdpy.supabase.co"

BULUT_ANAHTAR = "sb_publishable_iv1xhxQYk4pTK_M3Gg1ZsQ_iHpS9HRH"

ZEMIN, KOYU, MAVI = "#F8FAFC", "#0F172A", "#2563EB"

def sayi(s, binlik=True):
    s = s.strip().replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif binlik and re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    d = float(s or 0)
    if not 0 <= d < 1e12:
        raise ValueError("Geçersiz sayı")
    return d

def iso(s):
    return datetime.strptime(s.strip(), "%d.%m.%Y").date().isoformat()

def trt(s):
    return date.fromisoformat(s).strftime("%d.%m.%Y")

def tl(x):
    return f"{x:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".") + " TL"

TEL_ON = "+90 5"

def tel_yaz(metin):
    if metin.startswith(TEL_ON):
        d = re.sub(r"\D", "", metin[len(TEL_ON):])
    elif metin.startswith("+") and len(re.sub(r"\D", "", metin)) < 12:
        d = ""
    else:
        d = re.sub(r"\D", "", metin)
    for on in ("905", "05", "5"):
        if len(d) > 9 and d.startswith(on):
            d = d[len(on):]
            break
    d = d[:9]
    parcalar = [p for p in (d[2:5], d[5:7], d[7:9]) if p]
    return " ".join([TEL_ON + d[:2]] + parcalar)

def bugun():
    return date.today().strftime("%d.%m.%Y")

def tablo(ana, sutunlar):
    kutu = ttk.Frame(ana)
    kutu.pack(fill="both", expand=True, pady=5)
    t = ttk.Treeview(kutu, columns=sutunlar, show="headings")
    for s in sutunlar:
        t.heading(s, text=s)
        t.column(s, width=95, anchor="w")
    t.tag_configure("cift", background="#F1F5F9")
    dikey = ttk.Scrollbar(kutu, orient="vertical", command=t.yview)
    yatay = ttk.Scrollbar(kutu, orient="horizontal", command=t.xview)
    t.configure(yscrollcommand=dikey.set, xscrollcommand=yatay.set)
    dikey.pack(side="right", fill="y")
    yatay.pack(side="bottom", fill="x")
    t.pack(fill="both", expand=True)
    return t

def doldur(t, satirlar):
    t.delete(*t.get_children())
    for n, (kimlik, degerler) in enumerate(satirlar):
        t.insert("", "end", iid=str(kimlik), values=degerler, tags=("cift",) if n % 2 else ())

def oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""

def yaz_dosya(yol, metin):
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)

def desen_noktasi(n, boy):
    return (n % 3 + 0.5) * boy / 3, (n // 3 + 0.5) * boy / 3

class DesenKutusu(tk.Canvas):
    """3x3 ekran kilidi deseni. Noktalar 1-9 arası numaralanır."""
    def __init__(self, ana, boy=180):
        super().__init__(ana, width=boy, height=boy, bg="#F1F5F9", highlightthickness=1,
                         highlightbackground="#CBD5E1", cursor="hand2")
        self.boy, self.yol = boy, []
        self.degisti = None  # fareyle çizilince çağrılır
        self.bind("<Button-1>", self.dokun)
        self.bind("<B1-Motion>", self.dokun)
        self.ciz()

    def dokun(self, e):
        for n in range(9):
            x, y = desen_noktasi(n, self.boy)
            if (e.x - x) ** 2 + (e.y - y) ** 2 <= (self.boy / 8) ** 2 and n not in self.yol:
                if self.yol:  # aradaki atlanan nokta da desene girer
                    son = self.yol[-1]
                    satir, sutun = son // 3 + n // 3, son % 3 + n % 3
                    orta = satir // 2 * 3 + sutun // 2
                    if satir % 2 == 0 and sutun % 2 == 0 and orta not in self.yol:
                        self.yol.append(orta)
                self.yol.append(n)
                self.ciz()
                if self.degisti:
                    self.degisti()

    def ciz(self):
        self.delete("all")
        for a, b in zip(self.yol, self.yol[1:]):
            self.create_line(*desen_noktasi(a, self.boy), *desen_noktasi(b, self.boy), fill="#2563EB", width=4,
                             arrow="last", arrowshape=(16, 18, 6))
        r = self.boy / 16
        for n in range(9):
            x, y = desen_noktasi(n, self.boy)
            renk = "#16A34A" if self.yol[:1] == [n] else "#2563EB" if n in self.yol else "#94A3B8"
            self.create_oval(x - r, y - r, x + r, y + r, fill=renk, outline="")
            if n in self.yol:
                self.create_text(x, y, text=str(self.yol.index(n) + 1), fill="white",
                                 font=("Segoe UI", 8, "bold"))

    def al(self):
        return "-".join(str(n + 1) for n in self.yol)

    def yaz(self, metin):
        self.yol = [int(n) - 1 for n in (metin or "").split("-") if n]
        self.ciz()

    def temizle(self):
        self.yaz("")

def desen_bagla(kutu_sifre, desen):
    """Şifre yazılınca desen çizilir, desen çizilince şifre yazılır."""
    def sifreden(*_):
        m = kutu_sifre.get().strip()
        # yalnızca 1-9 arası, tekrarsız rakamlar desene çevrilebilir
        uygun = m and set(m) <= set("123456789") and len(set(m)) == len(m)
        desen.yaz("-".join(m) if uygun else "")

    def desenden():
        kutu_sifre.delete(0, "end")
        kutu_sifre.insert(0, desen.al().replace("-", ""))

    desen.degisti = desenden
    kutu_sifre.bind("<KeyRelease>", sifreden, add="+")
    for olay in ("<<Paste>>", "<<Cut>>"):
        kutu_sifre.bind(olay, lambda e: kutu_sifre.after_idle(sifreden), add="+")

def desen_sil(kutu_sifre, desen):
    if desen.yol and kutu_sifre.get() == desen.al().replace("-", ""):
        kutu_sifre.delete(0, "end")
    desen.temizle()

def kart(ana, baslik, renk, buyu=False):
    dis = tk.Frame(ana, bg="white", highlightbackground=renk, highlightthickness=2)
    dis.pack(fill="both", expand=buyu, pady=(0, 10))
    tk.Label(dis, text=baslik, bg=renk, fg="white", font=("Segoe UI", 12, "bold"),
             anchor="w", padx=14, pady=6).pack(fill="x")
    ic = tk.Frame(dis, bg="white", padx=8, pady=8)
    ic.pack(fill="both", expand=True)
    return ic

dugme_resimleri = []

def yuvarlak_dugme(ad, renk, uzerinde, basili, yazi="white", punto=10):
    """Yuvarlak köşeli ttk düğme stili oluşturur."""
    from PIL import Image, ImageDraw, ImageTk
    def resim(dolgu):
        img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, 127, 127), 44, fill=dolgu)
        foto = ImageTk.PhotoImage(img.resize((32, 32), Image.LANCZOS))
        dugme_resimleri.append(foto)
        return foto
    oge = f"Yuvarlak{len(dugme_resimleri)}.button"
    stil.element_create(oge, "image", resim(renk), ("disabled", resim("#CBD5E1")), ("pressed", resim(basili)),
                        ("active", resim(uzerinde)), border=12, sticky="nsew")
    stil.layout(ad, [(oge, {"sticky": "nsew", "children": [("Button.padding", {
        "sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    stil.configure(ad, background=ZEMIN, foreground=yazi, padding=(8, 1), anchor="center",
                   font=("Segoe UI", punto, "bold"))
    stil.map(ad, background=[("active", ZEMIN)], foreground=[("disabled", "#F8FAFC")])

def yuvarlak_menu():
    from PIL import Image, ImageDraw, ImageTk
    def resim(dolgu):  # kenarlardaki boşluk menü düğmelerini ayırır
        img = Image.new("RGBA", (160, 144), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((16, 4, 143, 139), 48, fill=dolgu)
        foto = ImageTk.PhotoImage(img.resize((40, 36), Image.LANCZOS))
        dugme_resimleri.append(foto)
        return foto
    stil.element_create("Menu.tab", "image", resim("#E2E8F0"), ("selected", resim(MAVI)),
                        ("active", resim("#CBD5E1")), border=(16, 12), sticky="nsew")
    stil.layout("TNotebook.Tab", [("Menu.tab", {"sticky": "nsew", "children": [("Notebook.padding", {
        "sticky": "nsew", "children": [("Notebook.label", {"sticky": ""})]})]})])
    stil.configure("TNotebook", tabmargins=(0, 6, 0, 6), lightcolor=ZEMIN, darkcolor=ZEMIN, bordercolor=ZEMIN)
    stil.configure("TNotebook.Tab", background=ZEMIN, padding=(12, 2))
    stil.map("TNotebook.Tab", background=[("selected", ZEMIN), ("active", ZEMIN)],
             foreground=[("selected", "white")], padding=[("selected", (12, 2))], expand=[("selected", (0, 0, 0, 0))])


# ---------- AYARLAR VE BULUT ----------
def ayarlari_oku(ad, varsayilan):
    try:
        return json.loads(oku(os.path.join(AYAR_KLASORU, ad)))
    except ValueError:
        return varsayilan

def ayarlari_yaz(ad, veri):
    yaz_dosya(os.path.join(AYAR_KLASORU, ad), json.dumps(veri, ensure_ascii=False))

os.makedirs(AYAR_KLASORU, exist_ok=True)
ayar = ayarlari_oku("ayar.json", {})
if ayar.get("hatirla") is False and ayar.get("yenileme"):  # hatırlanmıyorsa her açılışta giriş istenir
    ayar["yenileme"] = ""
    ayarlari_yaz("ayar.json", ayar)
kuyruk = ayarlari_oku("kuyruk.json", [])      # internet yokken alınan kayıtlar
veri = ayarlari_oku("onbellek.json", {"bekleyen": [], "onayli": []})
oturum = {"jeton": None, "son": 0}
kilit = threading.RLock()
sonuclar = queue.Queue()
uyandir = threading.Event()

def ayar_oku(anahtar, varsayilan=""):
    return ayar.get(anahtar, varsayilan)

def ayar_yaz(**kw):
    ayar.update(kw)
    ayarlari_yaz("ayar.json", ayar)

def istek(yontem, yol, govde=None, sure=20):
    basliklar = {"apikey": BULUT_ANAHTAR, "Content-Type": "application/json", "Prefer": "return=representation"}
    if oturum["jeton"] and not yol.startswith("/auth/"):
        basliklar["Authorization"] = "Bearer " + oturum["jeton"]
    r = urllib.request.Request(BULUT_URL + yol, method=yontem, headers=basliklar,
                               data=None if govde is None else json.dumps(govde).encode())
    try:
        with urllib.request.urlopen(r, timeout=sure) as c:
            return json.loads(c.read() or "null")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Sunucu hatası {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")

def oturum_al(c):
    oturum.update(jeton=c["access_token"], son=time.time() + 3000)
    ayar_yaz(yenileme=c["refresh_token"])  # şifre bilgisayarda saklanmaz

def baglan():
    with kilit:
        if time.time() < oturum["son"]:
            return
        if not ayar.get("yenileme"):
            raise RuntimeError("Giriş yapılmadı.")
        def yenile_jetonu(jeton):
            oturum_al(istek("POST", "/auth/v1/token?grant_type=refresh_token", {"refresh_token": jeton}, sure=8))
        eski = ayar["yenileme"]
        try:
            yenile_jetonu(eski)
        except RuntimeError as hata:
            if "refresh_token" not in str(hata):
                raise  # sunucu geçici olarak yanıt vermiyor, oturum korunur
            diskteki = ayarlari_oku("ayar.json", {}).get("yenileme")
            if diskteki and diskteki != eski:
                ayar["yenileme"] = diskteki
                return yenile_jetonu(diskteki)
            ayar_yaz(yenileme="")  # jeton geçersiz: yeniden giriş gerekir
            oturum.update(jeton=None, son=0, bitti=True)
            raise RuntimeError("Oturum sona erdi, yeniden giriş yapın.")

def gonder(kayit):
    return istek("POST", "/rest/v1/bekleyen", kayit, sure=8)[0]["id"]

def esitle():
    """Bekleyen gönderileri yollar, listeleri indirir."""
    baglan()
    while True:
        with kilit:
            if not kuyruk:
                break
            gonder(kuyruk[0])
            kuyruk.pop(0)
            ayarlari_yaz("kuyruk.json", kuyruk)
    try:
        sip_gonder()
    except RuntimeError:  # siparis.sql henüz çalıştırılmamış: kuyrukta bekler
        pass
    yeni = {"bekleyen": istek("GET", "/rest/v1/bekleyen?select=*&order=id.desc&limit=1000"),
            "onayli": istek("POST", "/rest/v1/rpc/client_onaylananlar", {})}
    try:
        yeni["pin"] = istek("POST", "/rest/v1/rpc/client_pin_al", {})
    except RuntimeError:  # client_pin.sql henüz çalıştırılmamış
        yeni["pin"] = veri.get("pin")
    ayarlari_yaz("onbellek.json", yeni)
    return yeni

def esit_dongusu():
    while True:
        if ayar.get("yenileme"):
            try:
                sonuclar.put((esitle(), f"Eşitlendi {datetime.now():%H:%M}"))
            except Exception as hata:
                sonuclar.put((None, f"Çevrimdışı: {hata}"))
        uyandir.wait(10)
        uyandir.clear()

# ---------- PENCERE ----------
# Program iki kez açılırsa ikisi aynı oturumu kullanıp birbirini düşürür
import socket
tek_kopya = socket.socket()
for deneme in range(10):  # güncellemeden sonra eski program kapanana kadar bekler
    try:
        tek_kopya.bind(("127.0.0.1", 47653))
        break
    except OSError:
        time.sleep(0.5)
else:
    k = tk.Tk()
    k.withdraw()
    messagebox.showwarning("Program zaten açık", "Client programı zaten çalışıyor.\n"
                           "İkinci kez açılamaz; görev çubuğundan açık olan pencereye geçin.")
    sys.exit()

# ---------- GÜNCELLEMEDEN KALAN ESKİ DOSYA ----------
def gizle(yol):
    """Windows'ta dosyayı gizli yapar."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(yol, 2)
    except Exception:
        pass

def eski_temizle():
    if not getattr(sys, "frozen", False):
        return
    eski = sys.executable + ".eski"

    def calis():
        for _ in range(60):  # eski program tam kapanana kadar silinemez
            if not os.path.exists(eski):
                return
            gizle(eski)
            try:
                os.remove(eski)
            except OSError:
                time.sleep(1)
    threading.Thread(target=calis, daemon=True).start()

eski_temizle()

pencere = tk.Tk()
pencere.title("Müşteri Kayıt - Client")
pencere.geometry("1200x720")
pencere.minsize(1000, 640)
pencere.configure(bg=ZEMIN)
pencere.withdraw()
pencere.option_add("*Font", ("Segoe UI", 10))
stil = ttk.Style()
stil.theme_use("clam")
stil.configure(".", background=ZEMIN, foreground=KOYU, font=("Segoe UI", 10))
stil.configure("TNotebook", tabposition="n", borderwidth=0)
stil.configure("Treeview", rowheight=26, background="white", fieldbackground="white")
stil.configure("Treeview.Heading", background=KOYU, foreground="white", font=("Segoe UI", 10, "bold"))
stil.map("Treeview", background=[("selected", MAVI)], foreground=[("selected", "white")])
yuvarlak_menu()
yuvarlak_dugme("TButton", "#E2E8F0", "#CBD5E1", "#94A3B8", KOYU)
yuvarlak_dugme("Ana.TButton", MAVI, "#1D4ED8", "#1E40AF")
yuvarlak_dugme("Yesil.TButton", "#16A34A", "#15803D", "#166534", punto=14)

logo_kucuk = tk.PhotoImage(data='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')

logo_buyuk = tk.PhotoImage(data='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')

logo_giris = logo_buyuk.subsample(2)

# ---------- FİŞ ----------
def fis_resmi(k, genislik):
    from PIL import Image, ImageDraw, ImageFont
    def yazi_tipi(boy, kalin=False):
        for yol in ((r"C:\Windows\Fonts\arialbd.ttf" if kalin else r"C:\Windows\Fonts\arial.ttf"),
                    f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if kalin else ''}.ttf"):
            if os.path.exists(yol):
                return ImageFont.truetype(yol, boy)
        return ImageFont.load_default()
    img = Image.new("L", (genislik, 3000), 255)
    c = ImageDraw.Draw(img)
    olcek = genislik / (576 if genislik > 400 else 470)  # dar kağıtta yazı büyük
    buyuk, orta, kalin = (yazi_tipi(int(44 * olcek), True), yazi_tipi(int(26 * olcek)),
                          yazi_tipi(int(28 * olcek), True))
    y = 10

    def satir(metin, tip, ortala=False):
        nonlocal y
        parcalar, simdiki = [], ""
        for harf in metin:  # uzun metni alt satıra böl
            if c.textlength(simdiki + harf, font=tip) > genislik - 16:
                kes = simdiki.rfind(" ")
                parcalar.append(simdiki[:kes] if kes > 0 else simdiki)
                simdiki = simdiki[kes + 1:] if kes > 0 else ""
            simdiki += harf
        for p in parcalar + [simdiki]:
            x = (genislik - c.textlength(p, font=tip)) / 2 if ortala else 8
            c.text((x, y), p, font=tip, fill=0)
            y += int(tip.size * 1.35)

    def cizgi():
        nonlocal y
        c.line((8, y + 8, genislik - 8, y + 8), fill=0, width=2)
        y += 20

    satir("YILDIRIM BİLİŞİM", buyuk, True)
    satir("Teslim Fişi", orta, True)
    cizgi()
    satir(f"Fiş No: {k['no']}", kalin)
    satir(f"Tarih: {k['tarih']}", orta)
    cizgi()
    for baslik, anahtar in (("Müşteri", "ad"), ("Telefon", "tel"), ("Model", "model"), ("Arıza", "ariza"),
                            ("Malzeme", "malzeme"), ("Cihaz Şifresi", "sifre"),
                            ("Ücret", "ucret"), ("Personel", "personel")):
        if k[anahtar]:
            satir(f"{baslik}: {k[anahtar]}", kalin if anahtar in ("ad", "sifre") else orta)
    if k["desen"]:
        yol = [int(n) - 1 for n in k["desen"].split("-")]
        cizgi()
        satir("Ekran Deseni", kalin, True)
        boy = int(300 * olcek)
        sol_x, ust_y = (genislik - boy) // 2, y

        def nokta(n):
            x, yy = desen_noktasi(n, boy)
            return sol_x + x, ust_y + yy
        for a, b in zip(yol, yol[1:]):
            c.line((*nokta(a), *nokta(b)), fill=0, width=5)
        r = int(22 * olcek)
        for n in range(9):
            x, yy = nokta(n)
            if n in yol:
                c.ellipse((x - r, yy - r, x + r, yy + r), fill=0)
                c.text((x, yy), str(yol.index(n) + 1), font=orta, fill=255, anchor="mm")
            else:
                c.ellipse((x - r / 3, yy - r / 3, x + r / 3, yy + r / 3), fill=0)
        y += boy + 10
    cizgi()
    y += 50
    satir("İmza: ______________", orta)
    y += 40
    return img.crop((0, 0, genislik, y)).point(lambda p: 255 if p > 150 else 0)

def etiket_resmi(k, w, h):
    """Tüm fişi tek etikete sığdırır: sığana kadar yazı ve desen küçülür."""
    from PIL import Image, ImageDraw, ImageFont
    def tip(boy, kalin):
        for yol in ((r"C:\Windows\Fonts\arialbd.ttf" if kalin else r"C:\Windows\Fonts\arial.ttf"),
                    f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if kalin else ''}.ttf"):
            if os.path.exists(yol):
                return ImageFont.truetype(yol, boy)
        return ImageFont.load_default()
    yatay = w > h
    metinler = [("YILDIRIM BİLİŞİM", True), (f"No:{k['no']}  {k['tarih']}", False), (k["ad"], True), (k["tel"], True),
                (k["model"], False), (k.get("ucret", ""), True), (k["ariza"], False), (k["malzeme"], False),
                (f"Şifre: {k['sifre']}" if k["sifre"] else "", True)]
    yol = [int(n) - 1 for n in (k["desen"] or "").split("-") if n]
    for boy in range(24, 9, -1):
        img = Image.new("L", (w, h), 255)
        c = ImageDraw.Draw(img)
        desen = min(int(boy * 6.5), h - 16 if yatay else w - 16) if yol else 0
        genis = w - 12 - (desen if yatay else 0)
        y = 4
        for metin, kalin in metinler:
            if not metin:
                continue
            f, satir = tip(boy, kalin), ""
            for kelime in str(metin).split():
                aday = (satir + " " + kelime).strip()
                if satir and c.textlength(aday, font=f) > genis:
                    c.text((6, y), satir, font=f, fill=0)
                    y, satir = y + int(boy * 1.15), kelime
                else:
                    satir = aday
            while c.textlength(satir, font=f) > genis and len(satir) > 1:
                satir = satir[:-1]
            c.text((6, y), satir, font=f, fill=0)
            y += int(boy * 1.15)
        if y + (0 if yatay else desen) <= h - 4:
            break
    if yol:
        sx, sy = (w - desen - 2, (h - desen) // 2) if yatay else ((w - desen) // 2, h - desen - 2)
        def nokta(n):
            x, yy = desen_noktasi(n, desen)
            return sx + x, sy + yy
        for a, b in zip(yol, yol[1:]):
            c.line((*nokta(a), *nokta(b)), fill=0, width=3)
        for n in range(9):
            x, yy = nokta(n)
            r = desen / 11 if n in yol else desen / 40
            c.ellipse((x - r, yy - r, x + r, yy + r), fill=0)
            if n in yol:
                c.text((x, yy), str(yol.index(n) + 1), font=tip(max(int(r * 1.5), 8), True), fill=255, anchor="mm")
    return img.point(lambda p: 255 if p > 150 else 0)

def ps_calistir(komut):
    return subprocess.run(["powershell", "-NoProfile", "-Command",
                           "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                           "Add-Type -AssemblyName System.Drawing; " + komut],
                          check=True, timeout=30, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode("utf-8", "replace")

def ps_metin(m):
    for t in ("'", "\u2018", "\u2019"):
        m = m.replace(t, t * 2)
    return f"'{m}'"

def fis_yazdir(k):
    try:
        mm = ayar_oku("kagit", "30x40")
        yol = os.path.join(AYAR_KLASORU, "fis.png")
        etiket = "x" in mm
        if etiket:
            en, boy_mm = map(int, mm.split("x"))
            resim = etiket_resmi(k, en * 8, boy_mm * 8)  # 203 dpi: 8 nokta/mm
        else:
            resim = fis_resmi(k, 576 if mm == "80" else 384)
        resim.save(yol, dpi=(203, 203))
        gen = round(en / 0.254) if etiket else 283 if mm == "80" else 189  # genişlik, 1/100 inç
        pay = 0 if etiket else 20  # etikette fazladan boşluk ikinci etikete taşar
        yazici = ayar_oku("yazici")
        secim = f"$d.PrinterSettings.PrinterName={ps_metin(yazici)}; " if yazici else ""
        sonuc = ps_calistir(
            f"$img=[System.Drawing.Image]::FromFile({ps_metin(yol)}); "
            "$d=New-Object System.Drawing.Printing.PrintDocument; " + secim +
            "$d.PrintController=New-Object System.Drawing.Printing.StandardPrintController; "
            f"$y=[int]({gen}*$img.Height/$img.Width); "
            f"$d.DefaultPageSettings.PaperSize=New-Object System.Drawing.Printing.PaperSize('Fis',{gen},($y+{pay})); "
            "$d.DefaultPageSettings.Margins=New-Object System.Drawing.Printing.Margins(0,0,0,0); "
            f"$d.add_PrintPage({{param($s,$e) $g=[Math]::Min({gen},$e.PageSettings.PrintableArea.Width); "
            "$e.Graphics.DrawImage($img,0,0,$g,$g*$img.Height/$img.Width)}); if ($d.PrinterSettings.PrinterName -match 'PDF|XPS') { 'SANAL' } else { $d.Print() }")
        if "SANAL" in sonuc:  # PDF yazıcısı pencere açıp bekler: fişi doğrudan dosyaya kaydet
            klasor = os.path.join(KLASOR, "fisler")
            os.makedirs(klasor, exist_ok=True)
            pdf = os.path.join(klasor, f"fis_{k['no']}_{datetime.now():%Y%m%d_%H%M%S}.pdf")
            resim.save(pdf, resolution=203)
            os.startfile(pdf)
        return True
    except subprocess.TimeoutExpired:
        messagebox.showerror("Yazdırılamadı", "Yazıcı 30 saniye içinde yanıt vermedi.\n"
                             "Yazıcının açık ve bağlı olduğunu kontrol edin.")
        return False
    except Exception as hata:
        ayrinti = getattr(hata, "stderr", None)
        messagebox.showerror("Yazdırılamadı", "Kayıt alındı ama fiş yazdırılamadı.\nYazıcıyı kontrol edin.\n\n"
                             + (ayrinti.decode("utf-8", "replace")[:300] if ayrinti else str(hata)))
        return False

# ---------- MODEL ÖNERİSİ ----------
def modelleri(marka, liste):
    return [f"{marka} {m.strip()}" for m in liste.split(",")]

HAZIR_MODELLER = (
    modelleri("iPhone", "6, 6 Plus, 6s, 6s Plus, 7, 7 Plus, 8, 8 Plus, X, XR, XS, XS Max, SE 2020, SE 2022")
    + [f"iPhone {n}{e}" for n in (11,) for e in ("", " Pro", " Pro Max")]
    + [f"iPhone {n}{e}" for n in (12, 13) for e in (" mini", "", " Pro", " Pro Max")]
    + [f"iPhone {n}{e}" for n in (14, 15, 16) for e in ("", " Plus", " Pro", " Pro Max")]
    + modelleri("iPhone", "16e, 17, 17e, 17 Pro, 17 Pro Max, Air, 18 Pro, 18 Pro Max, Duo, 18, 18e, Air 2")
    + modelleri("iPad", "5, 6, 7, 8, 9, 10, Air, Air 2, Air 3, Air 4, Air 5, mini 2, mini 3, mini 4, mini 5, "
                "mini 6, Pro 9.7, Pro 10.5, Pro 11, Pro 12.9, Pro 13")
    + modelleri("Apple Watch", "SE, Series 3, Series 4, Series 5, Series 6, Series 7, Series 8, Series 9, "
                "Series 10, Ultra, Ultra 2")
    + [f"Samsung Galaxy S{n}{e}" for n in range(20, 27) for e in ("", "+", " Ultra")]
    + modelleri("Samsung Galaxy", "S20 FE, S21 FE, S23 FE, S24 FE, Note 8, Note 9, Note 10, Note 10+, Note 20, "
                "Note 20 Ultra, A10, A11, A12, A13, A14, A15, A16, A20, A21s, A22, A23, A24, A25, A26, A30, A31, "
                "A32, A33, A34, A35, A36, A50, A51, A52, A53, A54, A55, A56, A70, A71, A72, A73, M12, M31, M51, "
                "Z Flip3, Z Flip4, Z Flip5, Z Flip6, Z Fold3, Z Fold4, Z Fold5, Z Fold6")
    + modelleri("Xiaomi Redmi", "9, 9A, 9C, 10, 10C, 12, 12C, 13, 13C, 14C, Note 8, Note 8 Pro, Note 9, "
                "Note 9 Pro, Note 10, Note 10 Pro, Note 11, Note 11 Pro, Note 12, Note 12 Pro, Note 13, "
                "Note 13 Pro, Note 14, Note 14 Pro")
    + modelleri("Xiaomi", "11T, 12, 12T, 13, 13T, 14, 14T, 15, Poco X3, Poco X5, Poco X6, Poco F5, Poco F6")
    + modelleri("Huawei", "P20 Lite, P30, P30 Lite, P30 Pro, P40 Lite, P Smart 2019, P Smart 2021, Mate 20 Pro")
    + modelleri("Oppo", "A15, A16, A54, A57, A74, A78, Reno5 Lite, Reno6, Reno7, Reno8, Reno10")
    + modelleri("Honor", "8X, 50, 70, 90, X7, X8, X9, Magic5 Lite, Magic6 Lite")
)

MODEL_DOSYASI = os.path.join(AYAR_KLASORU, "modeller_tum.txt")

internet_modelleri = []

def internet_modelleri_yukle():
    try:
        if not os.path.exists(MODEL_DOSYASI) or time.time() - os.path.getmtime(MODEL_DOSYASI) > 7 * 86400:
            with urllib.request.urlopen("https://storage.googleapis.com/play_public/supported_devices.csv",
                                        timeout=60) as cevap:
                metin = cevap.read().decode("utf-16")
            adlar = {}
            for r in csv.reader(io.StringIO(metin)):
                if len(r) > 1 and r[0].strip() and r[1].strip() and r[0].strip() != "Retail Branding":
                    marka, ad = r[0].strip(), r[1].strip()
                    if not ad.casefold().startswith(marka.casefold()):
                        ad = f"{marka} {ad}"
                    adlar.setdefault(ad.casefold(), ad)
            if adlar:
                yaz_dosya(MODEL_DOSYASI, "\n".join(sorted(adlar.values())))
    except Exception:
        pass  # internet yoksa eldeki liste kullanılır
    internet_modelleri.extend((m.casefold().replace(" ", ""), m) for m in oku(MODEL_DOSYASI).splitlines())

def oneri_kapat(*_):
    oneri.place_forget()

def oneri_goster(e):
    global model_kutusu
    model_kutusu = e.widget
    if e.keysym in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab", "Shift_L", "Shift_R"):
        return
    parcalar = model_kutusu.get().casefold().split()
    if not parcalar:
        return oneri_kapat()
    eski = [r.get("model") for r in veri["onayli"] + veri["bekleyen"] if r.get("model")]
    bulunan = {}
    yerel = ((m.casefold().replace(" ", ""), m) for m in eski + HAZIR_MODELLER)
    for duz, m in (*yerel, *internet_modelleri):
        if all(p in duz for p in parcalar):
            bulunan.setdefault(duz, m)
            if len(bulunan) >= 100:
                break
    if not bulunan:
        return oneri_kapat()
    oneri.delete(0, "end")
    for m in list(bulunan.values()):
        oneri.insert("end", m)
    oneri.config(height=min(oneri.size(), 8))
    oneri.place(x=model_kutusu.winfo_rootx() - pencere.winfo_rootx(),
                y=model_kutusu.winfo_rooty() - pencere.winfo_rooty() + model_kutusu.winfo_height(),
                width=max(model_kutusu.winfo_width(), 280))
    oneri.lift()

def oneri_sec(*_):
    if oneri.curselection():
        model_kutusu.delete(0, "end")
        model_kutusu.insert(0, oneri.get(oneri.curselection()[0]))
        oneri_kapat()
        model_kutusu.focus_set()

def oneri_gez(adim):
    if oneri.winfo_ismapped():
        n = oneri.curselection()[0] + adim if oneri.curselection() else 0
        n = max(0, min(n, oneri.size() - 1))
        oneri.selection_clear(0, "end")
        oneri.selection_set(n)
        oneri.see(n)
    return "break"

def oneri_bagla(kutu_model, enter_islevi):
    def model_enter(e):
        if oneri.winfo_ismapped() and oneri.curselection():
            oneri_sec()
            return "break"
        oneri_kapat()
        return enter_islevi(e)

    kutu_model.bind("<KeyRelease>", oneri_goster)
    kutu_model.bind("<Down>", lambda e: oneri_gez(1))
    kutu_model.bind("<Up>", lambda e: oneri_gez(-1))
    kutu_model.bind("<Return>", model_enter)
    kutu_model.bind("<KP_Enter>", model_enter)
    kutu_model.bind("<Escape>", oneri_kapat)
    kutu_model.bind("<FocusOut>", lambda e: pencere.after(
        200, lambda: pencere.focus_get() is not oneri and oneri_kapat()))


baslik = tk.Frame(pencere, bg="white", padx=16, pady=8)
baslik.pack(fill="x")
tk.Frame(pencere, bg="#F07800", height=3).pack(fill="x")
tk.Label(baslik, image=logo_kucuk, bg="white").pack(side="left")
durum = tk.Label(baslik, text="", bg="white", fg="#475569")
defter = ttk.Notebook(pencere)
defter.pack(fill="both", expand=True, padx=10, pady=4)
s_yeni, s_liste, s_ayar = (ttk.Frame(defter, padding=(14, 6)) for _ in range(3))
for sayfa, ad in ((s_yeni, "Yeni Kayıt"), (s_liste, "Müşteri Kayıtları"), (s_ayar, "Ayarlar")):
    defter.add(sayfa, text=ad)

# Yeni kayıt
ust = tk.Frame(s_yeni, bg=ZEMIN)
ust.pack(fill="x")
sag, sol = tk.Frame(ust, bg=ZEMIN), tk.Frame(ust, bg=ZEMIN)
sag.pack(side="right", fill="y", padx=(12, 0))
sol.pack(side="left", fill="both", expand=True)
form = kart(sol, "👤  Yeni Müşteri Kaydı", "#2563EB")
form.columnconfigure(1, weight=1)
giris = {}
for n, (anahtar, metin) in enumerate((("personel", "Personel"), ("tarih", "Tarih"), ("ad", "Müşteri Adı"),
                                      ("tel", "Telefon Numarası"), ("model", "Cihaz Modeli"),
                                      ("ariza", "Cihaz Arızası"), ("malzeme", "Malzeme"),
                                      ("fiyat", "Müşteri Fiyatı (TL)"), ("sifre", "Cihaz Şifresi"))):
    tk.Label(form, text=metin, bg="white", font=("Segoe UI", 11, "bold")).grid(row=n, column=0, sticky="w", padx=8)
    e = tk.Entry(form, font=("Segoe UI", 13), relief="flat", bg="#F1F5F9", highlightthickness=2,
                 highlightbackground="#CBD5E1", highlightcolor=MAVI)
    e.grid(row=n, column=1, sticky="ew", padx=8, pady=2)
    giris[anahtar] = e
desen_kart = kart(sag, "🔑  Ekran Deseni", "#475569")
desen = DesenKutusu(desen_kart, 200)
desen.pack()
desen_bagla(giris["sifre"], desen)
ttk.Button(desen_kart, text="Deseni Temizle", command=lambda: desen_sil(giris["sifre"], desen)).pack(pady=4)
son_fis = None

def temizle():
    for anahtar, e in giris.items():
        if anahtar != "personel":
            e.delete(0, "end")
    desen.temizle()
    giris["tarih"].insert(0, bugun())
    giris["tel"].insert(0, TEL_ON)

def personel_sakla(*_):
    ayar_yaz(personel=giris["personel"].get().strip())

def fise_cevir(r, no):
    k = {a: r.get(a) or "" for a in ("ad", "tel", "model", "ariza", "malzeme", "sifre", "desen", "personel")}
    k.update(no=no, tarih=trt(r["tarih"]), ucret=tl(float(r["fiyat"])) if r.get("fiyat") else "")
    return k

def kaydet(*_):
    global son_fis
    v = {a: e.get().strip() for a, e in giris.items()}
    try:
        v["tarih"] = iso(v["tarih"])
    except ValueError:
        return messagebox.showerror("Hata", "Tarih GG.AA.YYYY şeklinde olmalı.")
    if not v["personel"] or not v["ad"]:
        return messagebox.showerror("Hata", "Personel ve müşteri adını girin.")
    if v["tel"] == TEL_ON:
        v["tel"] = ""
    elif v["tel"].startswith(TEL_ON) and len(v["tel"]) != 17:
        return messagebox.showerror("Hata", "Telefon numarası eksik: +90 5XX XXX XX XX")
    try:
        v["fiyat"] = sayi(v["fiyat"]) if v["fiyat"] else None
    except ValueError:
        return messagebox.showerror("Hata", "Müşteri fiyatını kontrol edin.")
    v["desen"] = desen.al()
    personel_sakla()
    no = "-"
    with kilit:
        try:
            baglan()
            no = gonder(v)
        except Exception:
            kuyruk.append(v)  # internet gelince gönderilir
            ayarlari_yaz("kuyruk.json", kuyruk)
    son_fis = fise_cevir(v, no)
    temizle()
    uyandir.set()
    giris["ad"].focus_set()
    if no == "-":
        messagebox.showwarning("Bağlantı yok", "Kayıt bu bilgisayarda saklandı, bağlantı gelince gönderilecek.")
    fis_yazdir(son_fis)

def tekrar_yazdir():
    if not son_fis:
        return messagebox.showinfo("Fiş", "Bu oturumda henüz kayıt yapılmadı.")
    fis_yazdir(son_fis)

ttk.Button(s_yeni, text="Kaydet, Onaya Gönder ve Fiş Yazdır", command=kaydet, style="Yesil.TButton",
           cursor="hand2").pack(fill="x", pady=(4, 0), ipady=3)
ttk.Button(s_yeni, text="Son Fişi Tekrar Yazdır", command=tekrar_yazdir).pack(anchor="e", pady=6)
for e in giris.values():
    e.bind("<Return>", kaydet)
    e.bind("<KP_Enter>", kaydet)
giris["personel"].bind("<FocusOut>", personel_sakla)

def tel_duzelt():
    e = giris["tel"]
    yeni = tel_yaz(e.get())
    if yeni != e.get():
        e.delete(0, "end")
        e.insert(0, yeni)
        e.icursor("end")

giris["tel"].bind("<KeyRelease>", lambda ev: ev.keysym not in (
    "Left", "Right", "Home", "End", "Tab", "Shift_L", "Shift_R", "Return", "KP_Enter") and tel_duzelt())
giris["tel"].bind("<<Paste>>", lambda ev: pencere.after_idle(tel_duzelt))

# Müşteri kayıtları
liste_icerik = ttk.Frame(s_liste)
arama_satiri = ttk.Frame(liste_icerik)
arama_satiri.pack(fill="x")
ttk.Label(arama_satiri, text="🔎  Müşteri ara (ad, telefon, model):").pack(side="left")
ara = ttk.Entry(arama_satiri, width=40, font=("Segoe UI", 12))
ara.pack(side="left", padx=8)
alt = ttk.Frame(liste_icerik)
alt.pack(side="bottom", fill="x", pady=4)
SUTUN = ("Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Müşteri Fiyatı", "Personel")
bek_cerceve = ttk.LabelFrame(liste_icerik, text="Onay Bekleyenler", padding=6)
bek_cerceve.pack(fill="x", pady=(6, 0))
t_bekleyen = tablo(bek_cerceve, SUTUN + ("Kapora", "Kalan"))
t_bekleyen.configure(height=4)
onay_cerceve = ttk.LabelFrame(liste_icerik, text="Onaylanan Müşteri Kayıtları", padding=6)
onay_cerceve.pack(fill="both", expand=True, pady=(6, 0))
odenmeyen = tk.BooleanVar()
ttk.Checkbutton(arama_satiri, text="Ödeme alınmayanları listele", variable=odenmeyen,
                command=lambda: listele()).pack(side="left", padx=10)
t_onayli = tablo(onay_cerceve, SUTUN + ("Kapora", "Kalan"))
t_onayli.configure(height=5)
gosterilen = {}

def sade(m):
    return str(m or "").replace("İ", "i").replace("I", "ı").lower()

def listele(*_):
    aranan = sade(ara.get()).split()
    rakam = re.sub(r"\D", "", ara.get())
    bekleyenler = kuyruk + veri["bekleyen"]
    for t, liste, cerceve, ad in ((t_bekleyen, bekleyenler, bek_cerceve, "Onay Bekleyenler"),
                                  (t_onayli, veri["onayli"], onay_cerceve, "Onaylanan Müşteri Kayıtları")):
        secili, satirlar, gosterilen[t] = t.selection(), [], {}
        for r in liste:
            if t is t_onayli and odenmeyen.get() and r.get("odendi"):
                continue
            metin = sade(f"{r.get('ad')} {r.get('tel')} {r.get('model')}")
            if aranan and not all(p in metin for p in aranan) and not (
                    len(rakam) >= 4 and rakam in re.sub(r"\D", "", r.get("tel") or "")):
                continue
            kimlik = str(r.get("id") or f"k{len(satirlar)}")
            gosterilen[t][kimlik] = r
            satirlar.append((kimlik, (trt(r["tarih"]), r.get("ad") or "", r.get("tel") or "", r.get("model") or "",
                                      r.get("ariza") or "", tl(float(r["fiyat"])) if r.get("fiyat") else "-",
                                      r.get("personel") or "",
                                      tl(float(r.get("kapora") or 0)) if r.get("fiyat") else "-",
                                      "Alındı ✓" if r.get("odendi") else
                                      tl(float(r["fiyat"]) - float(r.get("kapora") or 0)) if r.get("fiyat") else "-")))
        doldur(t, satirlar)
        for kimlik, r in gosterilen[t].items():
            if r.get("odendi"):
                t.item(kimlik, tags=("odendi",))
        t.selection_set([i for i in secili if t.exists(i)])
        cerceve.config(text=f"{ad} ({len(satirlar)})")

def secileni_yazdir():
    for t in (t_bekleyen, t_onayli):
        if t.selection():
            r = gosterilen[t][t.selection()[0]]
            return fis_yazdir(fise_cevir(r, r.get("id") or "-"))
    messagebox.showinfo("Yazdır", "Önce tablodan bir kayıt seçin.")

def tek_secim(t, diger):
    if t.selection() and diger.selection():
        diger.selection_remove(*diger.selection())

t_bekleyen.bind("<<TreeviewSelect>>", lambda e: tek_secim(t_bekleyen, t_onayli))
t_onayli.bind("<<TreeviewSelect>>", lambda e: tek_secim(t_onayli, t_bekleyen))
ara.bind("<KeyRelease>", listele)
ttk.Button(alt, text="🖨  Seçili Kaydı Yazdır", command=secileni_yazdir, style="Ana.TButton").pack(side="left")

# Ayarlar
ayar_kart = kart(s_ayar, "🖨  Fiş Yazıcısı", "#0F766E")
tk.Label(ayar_kart, text="Yazıcı (boş: Windows varsayılanı)", bg="white").pack(anchor="w")
p_yazici = ttk.Combobox(ayar_kart, width=40, state="readonly")
p_yazici.pack(anchor="w", pady=(2, 8))
tk.Label(ayar_kart, text="Kağıt / etiket boyutu (mm)", bg="white").pack(anchor="w")
p_kagit = ttk.Combobox(ayar_kart, values=("30x40", "40x30", "50x30", "58", "80"), width=10, state="readonly")
p_kagit.pack(anchor="w", pady=(2, 8))

def yazicilari_listele():
    try:
        adlar = ps_calistir("[System.Drawing.Printing.PrinterSettings]::InstalledPrinters").splitlines()
    except (OSError, subprocess.SubprocessError):
        adlar = []
    p_yazici.config(values=[""] + [a.strip() for a in adlar if a.strip()])

p_yazici.config(postcommand=yazicilari_listele)
for kutu_ayar in (p_yazici, p_kagit):
    kutu_ayar.bind("<<ComboboxSelected>>", lambda e: ayar_yaz(yazici=p_yazici.get(), kagit=p_kagit.get()))
ttk.Button(ayar_kart, text="Deneme Fişi Yazdır", command=lambda: fis_yazdir(fise_cevir(
    {"tarih": date.today().isoformat(), "ad": "Deneme Müşterisi", "model": "Deneme", "sifre": "1235",
     "desen": "1-2-3-5", "fiyat": 100}, 0))).pack(anchor="w")

# Güncelleme: ana programla aynı GitHub sürümünden
guncel_sonuc = queue.Queue()

def surum_bak():
    try:
        r = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                   headers={"User-Agent": "MusteriKayit"})
        with urllib.request.urlopen(r, timeout=20) as cevap:
            guncel_sonuc.put(json.load(cevap))
    except Exception as hata:
        guncel_sonuc.put(hata)

def guncelle(elle=True):
    if not REPO or not getattr(sys, "frozen", False):
        if elle:
            messagebox.showinfo("Güncelleme", "Güncelleme yalnızca GitHub'da üretilen exe ile çalışır.")
        return
    threading.Thread(target=surum_bak, daemon=True).start()
    guncelleme_bekle(elle)

def guncelleme_bekle(elle):
    if guncel_sonuc.empty():
        return pencere.after(500, guncelleme_bekle, elle)
    son = guncel_sonuc.get()
    try:
        if isinstance(son, Exception):
            raise son
        yeni = int(son["tag_name"].lstrip("v"))
        dosya = next((a for a in son["assets"] if a["name"] == "MusteriKayitClient.exe"), None)
        if yeni <= SURUM or not dosya:
            if elle:
                messagebox.showinfo("Güncelleme", f"Programınız güncel (sürüm {SURUM}).")
            return
        if not messagebox.askyesno("Güncelleme", f"Sürüm {yeni} hazır. Şimdi güncellensin mi?"):
            return
        exe = sys.executable
        urllib.request.urlretrieve(dosya["browser_download_url"], exe + ".yeni")
        if os.path.getsize(exe + ".yeni") != dosya["size"]:
            raise OSError("İndirme eksik kaldı, tekrar deneyin.")
        if os.path.exists(exe + ".eski"):
            os.remove(exe + ".eski")
        os.replace(exe, exe + ".eski")
        gizle(exe + ".eski")  # klasörde görünmesin
        try:
            os.replace(exe + ".yeni", exe)
        except OSError:
            os.replace(exe + ".eski", exe)
            raise
        subprocess.Popen([exe], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        pencere.destroy()
    except Exception as hata:
        if elle:
            messagebox.showerror("Güncellenemedi", str(hata))

surum_kart = kart(s_ayar, "⬇  Güncelleme", "#2563EB")
tk.Label(surum_kart, text=f"Sürüm: {SURUM or 'yerel'}", bg="white").pack(anchor="w", pady=(0, 6))
ttk.Button(surum_kart, text="Güncellemeyi Denetle", command=guncelle, style="Ana.TButton").pack(anchor="w")

# Müşteri Kayıtları her açılışta 4 haneli PIN ister
pin_hata = {"sayi": 0, "bitis": 0.0}

def pin_dogru(pin):
    """PIN'i Administrator belirler; burada yalnızca karşılaştırılır. Çok hatada bekletir."""
    if time.monotonic() < pin_hata["bitis"]:
        return False
    if hashlib.sha256(("doctor-mobile:" + pin).encode()).hexdigest() == veri.get("pin"):
        pin_hata["sayi"] = 0
        return True
    pin_hata["sayi"] += 1
    if pin_hata["sayi"] >= 5:
        pin_hata.update(sayi=0, bitis=time.monotonic() + 30)
    return False

def pin_hata_metni():
    return "Çok fazla hatalı deneme. 30 saniye bekleyin." if time.monotonic() < pin_hata["bitis"] else "PIN yanlış."

dort_rakam = (pencere.register(lambda yeni: len(yeni) <= 4 and (yeni == "" or yeni.isdigit())), "%P")

def pin_kutusu(ana):
    return tk.Entry(ana, width=8, show="●", justify="center", font=("Segoe UI", 22), relief="flat", bg="#F1F5F9",
                    highlightthickness=2, highlightbackground="#CBD5E1", highlightcolor=MAVI,
                    validate="key", validatecommand=dort_rakam)

kilit_ekrani = tk.Frame(s_liste, bg="white", padx=40, pady=30)
kilit_baslik = tk.Label(kilit_ekrani, bg="white", font=("Segoe UI", 14, "bold"))
kilit_baslik.pack(pady=(0, 10))
pin_giris = pin_kutusu(kilit_ekrani)
pin_giris.pack()
pin_uyari = tk.Label(kilit_ekrani, bg="white", fg="#DC2626")
pin_uyari.pack(pady=6)

def kilit_baslik_yaz():
    kilit_baslik.config(text="🔒  PIN girin" if veri.get("pin") else "PIN henüz belirlenmedi (Administrator belirler)")

def kilitle():
    liste_icerik.pack_forget()
    pin_giris.delete(0, "end")
    pin_uyari.config(text="")
    kilit_baslik_yaz()
    kilit_ekrani.pack(pady=50)

def pin_onayla(*_):
    pin = pin_giris.get()
    if len(pin) != 4:
        return pin_uyari.config(text="PIN 4 rakam olmalı.")
    if not veri.get("pin"):
        uyandir.set()
        return pin_uyari.config(text="Administrator PIN belirleyince burada açılır.")
    if not pin_dogru(pin):
        pin_giris.delete(0, "end")
        return pin_uyari.config(text=pin_hata_metni())
    kilit_ekrani.pack_forget()
    liste_icerik.pack(fill="both", expand=True)
    listele()
    ara.focus_set()

ttk.Button(kilit_ekrani, text="Aç", command=pin_onayla, style="Ana.TButton").pack(fill="x")
pin_giris.bind("<Return>", pin_onayla)
pin_giris.bind("<KP_Enter>", pin_onayla)

def sekme_degisti(_):
    kilitle()  # sekmeden her çıkışta ve girişte yeniden kilitlenir
    if defter.select() == str(s_liste):
        pin_giris.focus_set()

# ---------- SİPARİŞ FORMU ----------
sip_kuyruk = ayarlari_oku("siparis_kuyruk.json", [])
s_siparis = ttk.Frame(defter, padding=(14, 6))
defter.insert(s_ayar, s_siparis, text="Sipariş Formu")
sip_form = kart(s_siparis, "🛒  Sipariş Formu", "#EA580C")
sip_form.columnconfigure(1, weight=1)
sip = {}
for n, (a, metin) in enumerate((("tarih", "Tarih"), ("ad", "Müşteri Adı"), ("tel", "Telefon Numarası"),
        ("model", "Telefon Modeli"), ("urun", "Arızalı Ürün"), ("fiyat", "Müşteri Fiyatı (TL)"),
        ("kapora", "Kapora (TL)"))):
    tk.Label(sip_form, text=metin, bg="white", font=("Segoe UI", 11, "bold")).grid(row=n, column=0, sticky="w", padx=8)
    sip[a] = ttk.Entry(sip_form, font=("Segoe UI", 13))
    sip[a].grid(row=n, column=1, sticky="ew", padx=8, pady=3)
sip_kalan = tk.Label(sip_form, bg="white", fg="#DC2626", font=("Segoe UI", 16, "bold"))
sip_kalan.grid(row=7, column=0, columnspan=2, sticky="e", padx=8, pady=6)
sip_durum = tk.Label(s_siparis, bg=ZEMIN)

def sip_hesapla(*_):
    try:
        fiyat, kapora = sayi(sip["fiyat"].get() or "0"), sayi(sip["kapora"].get() or "0")
    except ValueError:
        sip_kalan.config(text="Tutarları kontrol edin")
        return None
    sip_kalan.config(text=f"Kalan Bakiye: {tl(fiyat - kapora)}")
    return fiyat, kapora

def sip_tel(*_):
    eski = sip["tel"].get()
    yeni = tel_yaz(eski)
    if yeni != eski:
        sip["tel"].delete(0, "end")
        sip["tel"].insert(0, yeni)
        sip["tel"].icursor("end")

def sip_temizle():
    for e in sip.values():
        e.delete(0, "end")
    sip["tarih"].insert(0, bugun())
    sip["tel"].insert(0, TEL_ON)
    sip_hesapla()

def sip_kaydet(*_):
    tutar = sip_hesapla()
    v = {a: e.get().strip() for a, e in sip.items()}
    try:
        v["tarih"] = iso(v["tarih"])
    except ValueError:
        return messagebox.showerror("Hata", "Tarih GG.AA.YYYY şeklinde olmalı.")
    if not v["ad"] or not tutar or not 0 <= tutar[1] <= tutar[0] or not tutar[0]:
        return messagebox.showerror("Hata", "Müşteri adı, fiyat ve kaporayı kontrol edin (kapora fiyatı aşamaz).")
    if v["tel"] == TEL_ON:
        v["tel"] = ""
    elif len(v["tel"]) != 17:
        return messagebox.showerror("Hata", "Telefon numarası eksik.")
    v["fiyat"], v["kapora"] = tutar
    with kilit:
        sip_kuyruk.append(v)
        ayarlari_yaz("siparis_kuyruk.json", sip_kuyruk)
    sip_temizle()
    uyandir.set()
    messagebox.showinfo("Sipariş", "Sipariş alındı, Administrator'a gönderiliyor.")

def sip_gonder():
    with kilit:
        while sip_kuyruk:
            istek("POST", "/rest/v1/siparis", sip_kuyruk[0], sure=8)
            sip_kuyruk.pop(0)
            ayarlari_yaz("siparis_kuyruk.json", sip_kuyruk)

def sip_izle():
    sip_durum.config(text=f"Gönderilmeyi bekleyen sipariş: {len(sip_kuyruk)}" if sip_kuyruk else "")
    pencere.after(1000, sip_izle)

sip["tel"].bind("<KeyRelease>", sip_tel)
for a in ("fiyat", "kapora"):
    sip[a].bind("<KeyRelease>", sip_hesapla)
ttk.Button(s_siparis, text="Siparişi Gönder", command=sip_kaydet, style="Yesil.TButton").pack(fill="x", ipady=3)
sip_durum.pack(pady=4)
sip_temizle()
sip_izle()

# ---------- ÖDEME ALINDI ----------
odeme_sonuc = queue.Queue()
for t_ in (t_bekleyen, t_onayli):
    t_.tag_configure("odendi", background="#BBF7D0")

def odeme_al():
    r = gosterilen[t_onayli].get(t_onayli.selection()[0]) if t_onayli.selection() else None
    if not r:
        return messagebox.showinfo("Ödeme", "Önce onaylanan kayıtlardan birini seçin.")
    if r.get("odendi") or not messagebox.askyesno("Ödeme", f"{r.get('ad')} için ödeme alındı mı?"):
        return

    def is_():
        try:
            baglan()
            istek("POST", "/rest/v1/rpc/odeme_alindi", {"no": r["id"]}, sure=8)
            odeme_sonuc.put((r, None))
        except Exception as hata:
            odeme_sonuc.put((r, str(hata)))
    threading.Thread(target=is_, daemon=True).start()

def odeme_izle():
    while not odeme_sonuc.empty():
        r, hata = odeme_sonuc.get()
        if hata:
            messagebox.showerror("Ödeme kaydedilemedi", hata[:300])
        else:
            r["odendi"] = 1
            listele()
            uyandir.set()
    pencere.after(400, odeme_izle)

ttk.Button(onay_cerceve, text="✔ Ödeme Alındı", style="Yesil.TButton", command=odeme_al).pack(
    anchor="e", pady=(0, 4), before=onay_cerceve.winfo_children()[0])
odeme_izle()

IADE_SUTUN = ("Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Fiyat", "Kapora", "İade Nedeni", "Reddeden")

def iade_satirlari(liste):
    return [(r["id"], (trt(r["tarih"]), r.get("ad") or "", r.get("tel") or "", r.get("model") or "",
                       r.get("ariza") or "", tl(float(r["fiyat"])) if r.get("fiyat") else "-",
                       tl(float(r.get("kapora") or 0)), r["neden"], r.get("reddeden") or "")) for r in liste]

def iade_nedeni(ad):
    neden = simpledialog.askstring("İade Nedeni", f"{ad} reddediliyor. İade nedenini yazın:", parent=pencere)
    if neden is not None and not neden.strip():
        messagebox.showerror("Hata", "İade nedeni boş olamaz.")
    return (neden or "").strip()

# ---------- İADE ----------
s_iade = ttk.Frame(defter, padding=(14, 6))
defter.insert(s_ayar, s_iade, text="İade")
iade_olay = queue.Queue()
ttk.Button(s_iade, text="Yenile", command=lambda: iade_arka()).pack(anchor="w")
iade_bilgi = ttk.Label(s_iade)
iade_bilgi.pack(anchor="w")
t_iade = tablo(s_iade, IADE_SUTUN)
t_iade.column("İade Nedeni", width=300)

def iade_arka(no=None, neden=None):
    def calis():
        try:
            baglan()
            if no is not None:
                if istek("POST", "/rest/v1/rpc/iade_et", {"no": no, "neden": neden}, sure=8):
                    iade_olay.put(("silindi", no))
                else:
                    iade_olay.put(("hata", "Bu kayıt reddedilemedi: işlenmiş ya da başka bir hesap girmiş."))
            iade_olay.put(("liste", istek("POST", "/rest/v1/rpc/iade_listesi", {}, sure=8)))
        except Exception as hata:
            iade_olay.put(("hata" if no is not None else "bilgi", f"İade işlemi yapılamadı: {hata}"))
    threading.Thread(target=calis, daemon=True).start()

def iade_reddet():
    r = gosterilen[t_bekleyen].get(t_bekleyen.selection()[0]) if t_bekleyen.selection() else None
    if not r:
        return messagebox.showinfo("Reddet", "Önce bekleyen bir kayıt seçin.")
    if not r.get("id"):
        return messagebox.showinfo("Reddet", "Kayıt henüz gönderilmedi, internet gelince tekrar deneyin.")
    neden = iade_nedeni(r.get("ad"))
    if neden:
        iade_arka(r["id"], neden)

iade_tum = []

def iade_listele(*_):
    """İndirilen iade listesini arama kutusuna göre gösterir (ad, telefon, model, neden)."""
    q = iade_ara.get()
    parcalar, rakam = q.casefold().split(), re.sub(r"\D", "", q)
    bulunan = [r for r in iade_tum
               if all(p in f"{r.get('ad')} {r.get('tel')} {r.get('model')} {r.get('neden')}".casefold() for p in parcalar)
               or (len(rakam) >= 4 and rakam in re.sub(r"\D", "", r.get("tel") or ""))]
    doldur(t_iade, iade_satirlari(bulunan))
    iade_bilgi.config(text=f"{len(bulunan)} iade kaydı")

iade_ust = ttk.Frame(s_iade)
iade_ust.pack(fill="x", before=t_iade.master)
ttk.Label(iade_ust, text="🔎  Ara (ad, telefon, model, neden):").pack(side="left")
iade_ara = ttk.Entry(iade_ust, width=35)
iade_ara.pack(side="left", padx=8)
iade_ara.bind("<KeyRelease>", iade_listele)

def iade_izle():
    while not iade_olay.empty():
        tur, gelen = iade_olay.get()
        if tur == "liste":
            iade_tum[:] = gelen
            iade_listele()
        elif tur == "silindi":
            veri["bekleyen"] = [r for r in veri["bekleyen"] if r.get("id") != gelen]
            listele()
            uyandir.set()
            defter.select(s_iade)
        elif tur == "bilgi":
            iade_bilgi.config(text=gelen[:150])
        else:
            messagebox.showerror("İade", gelen[:300])
    pencere.after(500, iade_izle)

def iade_dongu():
    if ayar.get("yenileme"):
        iade_arka()
    pencere.after(30000, iade_dongu)

iade_izle()
iade_dongu()

# Giriş
def windows_sifrele(veri, coz=False):
    """Windows'un kullanıcıya özel şifrelemesi (DPAPI): başka bilgisayarda veya kullanıcıda açılamaz."""
    import ctypes
    from ctypes import wintypes

    class Blok(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.c_void_p)]

    tampon = ctypes.create_string_buffer(veri, len(veri))
    girdi, cikti = Blok(len(veri), ctypes.cast(tampon, ctypes.c_void_p)), Blok()
    islev = ctypes.windll.crypt32.CryptUnprotectData if coz else ctypes.windll.crypt32.CryptProtectData
    if not islev(ctypes.byref(girdi), None, None, None, None, 1, ctypes.byref(cikti)):
        raise OSError("şifreleme başarısız")
    sonuc = ctypes.string_at(cikti.p, cikti.n)
    ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(cikti.p))
    return sonuc

def hatirlanan_sifre():
    try:
        return windows_sifrele(base64.b64decode(ayar["sifreli"]), coz=True).decode()
    except Exception:
        return ""

def giris_hatirla(isaretli, eposta, sifre):
    sifreli = ""
    if isaretli:
        try:
            sifreli = base64.b64encode(windows_sifrele(sifre.encode())).decode()
        except Exception:
            pass  # şifrelenemiyorsa şifre hiç saklanmaz
    ayar_yaz(hatirla=bool(isaretli), eposta=eposta if isaretli else "", sifreli=sifreli)

def giris_penceresi():
    d = tk.Toplevel(pencere, bg="white", padx=40, pady=24)
    d.title("Client Girişi")
    d.resizable(False, False)
    tk.Label(d, image=logo_giris, bg="white").pack(pady=(0, 14))
    kutular = []
    for metin, gizli in (("E-posta (Client hesabı)", ""), ("Şifre", "●")):
        tk.Label(d, text=metin, bg="white").pack(anchor="w")
        e = ttk.Entry(d, width=34, show=gizli)
        e.pack(pady=(2, 10))
        kutular.append(e)
    kutular[0].insert(0, ayar_oku("eposta"))
    kutular[1].insert(0, hatirlanan_sifre())
    hatirla = tk.BooleanVar(value=ayar_oku("hatirla", True))
    ttk.Checkbutton(d, text="Beni hatırla", variable=hatirla).pack(anchor="w", pady=(0, 8))
    hata_etiketi = tk.Label(d, bg="white", fg="#DC2626", wraplength=280)
    hata_etiketi.pack()
    sonuc = []

    def tamam(*_):
        try:
            oturum_al(istek("POST", "/auth/v1/token?grant_type=password",
                            {"email": kutular[0].get().strip(), "password": kutular[1].get()}, sure=10))
            if istek("POST", "/rest/v1/rpc/rolum", {}) not in ("client", "admin"):
                ayar_yaz(yenileme="")
                return hata_etiketi.config(text="Bu hesabın yetkisi yok.")
        except Exception as hata:
            return hata_etiketi.config(text=f"Giriş yapılamadı. {hata}")
        giris_hatirla(hatirla.get(), kutular[0].get().strip(), kutular[1].get())
        sonuc.append(True)
        d.destroy()

    ttk.Button(d, text="Giriş Yap", command=tamam, style="Ana.TButton").pack(fill="x")
    d.bind("<Return>", tamam)
    kutular[0].focus_force()
    d.grab_set()
    pencere.wait_window(d)
    return bool(sonuc)

def ac():
    pencere.withdraw()
    if not ayar.get("yenileme") and not giris_penceresi():
        return pencere.destroy()
    pencere.deiconify()
    try:
        pencere.state("zoomed")
    except tk.TclError:
        pass
    uyandir.set()
    giris["ad" if giris["personel"].get() else "personel"].focus_set()
    guncelle(elle=False)  # açılışta yeni sürüm var mı

def cikis():
    if messagebox.askyesno("Çıkış", "Hesaptan çıkılsın mı? Tekrar girmek için Giriş Yap'a basmak gerekir."):
        ayar_yaz(yenileme="")
        defter.select(s_yeni)
        kilitle()
        oturum.update(jeton=None, son=0)
        ac()

ttk.Button(baslik, text="⏻  Çıkış Yap", command=cikis).pack(side="right")
durum.pack(side="right", padx=12)

def sonuc_izle():
    if oturum.pop("bitti", False):
        messagebox.showinfo("Oturum", "Oturum süresi doldu. Client e-posta ve şifresiyle yeniden giriş yapın.")
        ac()
    degisti = False
    while not sonuclar.empty():
        yeni, metin = sonuclar.get()
        durum.config(text=metin[:90])
        if yeni:
            veri.update(yeni)
            kilit_baslik_yaz()
        degisti = True
    if degisti:
        listele()
    pencere.after(1000, sonuc_izle)

giris["personel"].insert(0, ayar_oku("personel"))
p_yazici.set(ayar_oku("yazici"))
p_kagit.set(ayar_oku("kagit", "30x40"))
temizle()
listele()
model_kutusu = giris["model"]
oneri = tk.Listbox(pencere, height=8, font=("Segoe UI", 12), relief="solid", bd=1, exportselection=False,
                   selectbackground=MAVI, selectforeground="white")
oneri_bagla(giris["model"], kaydet)
oneri.bind("<ButtonRelease-1>", oneri_sec)
defter.bind("<<NotebookTabChanged>>", oneri_kapat)
defter.bind("<<NotebookTabChanged>>", sekme_degisti, add="+")
kilitle()
threading.Thread(target=internet_modelleri_yukle, daemon=True).start()
threading.Thread(target=esit_dongusu, daemon=True).start()
sonuc_izle()
pencere.after(0, ac)
# ---------- GÜNCEL DOLAR KURU (doviz.com Harem; yedek: Merkez Bankası) ----------
harem_gelen = queue.Queue()
harem_kart = kart(sag, "💵  Güncel Dolar Kuru", "#047857")
harem_deger = tk.Label(harem_kart, text="Alınıyor...", bg="white", fg="#047857", font=("Segoe UI", 15, "bold"),
                       justify="left")
harem_deger.pack(anchor="w")
harem_saat = tk.Label(harem_kart, bg="white", fg="#64748B", font=("Segoe UI", 9))
harem_saat.pack(anchor="w")

def kur_indir(adres):
    istem = urllib.request.Request(adres, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"})
    with urllib.request.urlopen(istem, timeout=15) as c:
        return c.read()

def doviz_kur(sayfa):
    """doviz.com Harem sayfasındaki dolar satırından (alış, satış) döndürür."""
    satir = re.search(r'<tr[^>]*data-name="USD - [^"]*"[^>]*>(.*?)</tr>', sayfa, re.S)
    if not satir:
        raise ValueError("sayfada dolar bulunamadı")
    sayilar = re.findall(r'(?:rate-val|data-socket-attr="(?:bid|ask)")[^>]*>\s*([\d.]+,\d+)\s*<', satir.group(1))
    if len(sayilar) < 2:
        raise ValueError("sayfada dolar fiyatı okunamadı")
    return tuple(float(x.replace(".", "").replace(",", ".")) for x in sayilar[:2])

def tcmb_kur(xml):
    """TCMB today.xml içinden dolar (alış, satış, tarih) döndürür."""
    kok = ET.fromstring(xml)
    for para in kok.findall("Currency"):
        if para.attrib.get("Kod") == "USD":
            return float(para.findtext("ForexBuying")), float(para.findtext("ForexSelling")), kok.attrib.get("Tarih", "")
    raise ValueError("TCMB listesinde dolar yok")

def kur_al():
    """(alış, satış, kaynak açıklaması)"""
    try:
        alis, satis = doviz_kur(kur_indir("https://kur.doviz.com/harem").decode("utf-8", "replace"))
        return alis, satis, f"Kaynak: doviz.com (Harem) · {datetime.now():%H:%M}"
    except Exception as hata:
        neden = str(hata)[:50]
    try:
        alis, satis, tarih = tcmb_kur(kur_indir("https://www.tcmb.gov.tr/kurlar/today.xml"))
        return alis, satis, f"Kaynak: Merkez Bankası {tarih}\ndoviz.com alınamadı: {neden}"
    except Exception:
        raise RuntimeError(neden)

def harem_calis():
    while True:
        try:
            harem_gelen.put(kur_al())
        except Exception as hata:
            harem_gelen.put(str(hata))
        time.sleep(60)

def harem_izle():
    while not harem_gelen.empty():
        g = harem_gelen.get()
        if isinstance(g, tuple):
            harem_deger.config(text="Alış:  {:.4f} TL\nSatış: {:.4f} TL".format(*g[:2]).replace(".", ","))
            harem_saat.config(text=g[2], justify="left")
        else:  # eski kur varsa ekranda kalır
            if harem_deger.cget("text") == "Alınıyor...":
                harem_deger.config(text="Alınamadı")
            harem_saat.config(text=f"Kur alınamadı: {g}")
    pencere.after(1000, harem_izle)

threading.Thread(target=harem_calis, daemon=True).start()
harem_izle()

pencere.mainloop()
