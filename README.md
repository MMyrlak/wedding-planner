# Wedding Planner — System Organizacji Wesela

Kompleksowa aplikacja webowa typu **multi-tenant** do zarządzania organizacją wesela. Każda para młoda (wraz ze współorganizatorami) pracuje na własnym, odizolowanym koncie (`wedding_id`), z publicznym formularzem RSVP dla gości oraz generatorami wydruków PDF/XLSX.

---

## Stos technologiczny

* **Backend:** Python 3.12+, **FastAPI**, **Uvicorn**, **Pydantic v2**, **PyJWT**, **bcrypt**, **ReportLab**, **qrcode**, **Pillow**, **PyMuPDF**, **openpyxl**
* **Baza danych:** **Turso (libSQL / SQLite)** — połączenie przez `libsql-client` + automatyczne migracje schematu przy starcie (`init_db()` w `backend/database.py`)
* **Frontend:** **React 19**, **Vite**, **Tailwind CSS**, **React Router 7**, **Axios**, **@hello-pangea/dnd**, **Lucide React**
* **Hosting produkcyjny:** Frontend na **Vercel**, Backend na **Render**, Baza na **Turso**

---

## Struktura projektu

```text
wedding-planner/
├── backend/
│   ├── main.py                  # Główna aplikacja FastAPI, /health, /dashboard/stats, /invitations/*
│   ├── database.py              # Połączenie z Turso, DDL tabel oraz automatyczne migracje kolumn
│   ├── models.py                # Schematy Pydantic (walidacja żądań i odpowiedzi)
│   ├── auth.py                  # JWT (HS256), hashowanie haseł (bcrypt), get_current_user
│   ├── invitation_pdf.py        # Generator PDF zaproszeń A4 i bilecików z kodem QR
│   ├── requirements.txt         # Zależności Pythona
│   ├── Dockerfile               # Konteneryzacja backendu (np. pod Render / Docker)
│   └── routers/
│       ├── auth.py              # Rejestracja, logowanie, /auth/me, zmiana hasła
│       ├── admin.py             # Panel administratora, akceptacja kont, backup, metryki
│       ├── wedding_settings.py  # Ustawienia wesela, współorganizatorzy, backup JSON
│       ├── guests.py            # Goście, grupy/rodziny, +1, RSVP publiczne, import/eksport XLSX
│       ├── tables.py            # Stoły, konflikty, mapa 2D, eksport planu stołów do PDF
│       ├── budget.py            # Budżet, płatnicy, raty, kalkulator alkoholu i napojów
│       ├── checklist.py         # Checklista ślubna z etapami i domyślnym zestawem zadań
│       ├── timeline.py          # Harmonogram dnia ślubu
│       ├── vendors.py           # Usługodawcy, kandydaci w grupach, synchronizacja z budżetem
│       └── reports.py           # Raporty cateringu, hotelu, transportu, zaproszeń i winietek
├── frontend/
│   ├── src/
│   │   ├── api/client.js        # Klient Axios z obsługą JWT i przekierowań 401/403
│   │   ├── context/             # AuthContext, ThemeContext (7 motywów + Dark Mode)
│   │   ├── components/          # Layout, ProtectedRoute, InvitationPrintStudio, VendorCandidatesSection
│   │   └── pages/               # Dashboard, Guests, Tables, Reports, Budget, Checklist, Timeline, Vendors, WeddingSettings, PublicRsvp, AdminPanel, Login
│   ├── package.json
│   └── vercel.json
├── INSTRUKCJA_UZYTKOWNIKA.md   # Prosta instrukcja krok po kroku dla osób nietechnicznych
└── README.md                    # Niniejsza dokumentacja techniczna
```

---

## Kluczowe funkcje

1. **Pulpit Główny (`/`):**
   * Liczba gości **Pewnych** + **Rozważanych** (z paskiem limitu sali) oraz podział na strony (**Pani Młoda / Pan Młody / Wspólni**).
   * Przelicznik talerzyków według wag wiekowych (`adult`, `child`, `toddler`).
   * Szacowane koszty zmienne (catering, poprawiny, hotel), nadchodzące raty (z ostrzeżeniami o zaległościach), najbliższe punkty harmonogramu oraz alerty o konfliktach przy stołach.
2. **Lista Gości i RSVP (`/guests` oraz `/rsvp/:token`):**
   * Status listy (**Pewny** / **Rozważany**), strona gościa, **osoba towarzysząca (+1)** tworzona automatycznie i obsługiwana w publicznym RSVP.
   * Szybkie dodawanie całej rodziny / pary jednym formularzem (`POST /guests/group`).
   * Kopiowanie gotowej wiadomości zaproszenia z linkiem RSVP (WhatsApp/SMS).
   * Pole na alergie i notatki od gościa (`allergies_notes`), import i eksport `.xlsx`.
   * **Mini-strona weselna** w publicznym linku `/rsvp/:token` (data, godzina i miejsce ceremonii, sala z linkiem Google Maps, dress code, wiadomość powitalna).
3. **Plan Stołów (`/tables`):**
   * Tryb **Usadzanie (Drag & Drop)** oraz **Mapa Sali 2D** z możliwością przesuwania stołów oraz przesuwania i skalowania stref **Parkiet / Stół Prezydialny** i **DJ / Zespół**.
   * Wykrywanie i czyszczenie konfliktów (osoby z statusem *Odmowa* lub *Rozważany* przypisane do stołu).
   * Eksport planu stołów do **PDF** (`Plan_Stolow.pdf`).
4. **Budżet i Kalkulator Alkoholu (`/budget`):**
   * Koszty szacowane vs rzeczywiste, przypisanie płatnika (**Para Młoda / Rodzice Młodej / Rodzice Młodego / Inny**), harmonogram rat i zaliczek.
   * Wbudowany **Kalkulator Alkoholu i Napojów** wyliczający zapotrzebowanie na podstawie aktywnych pewnych gości, z opcją dodania wyniku 1 kliknięciem do budżetu.
5. **Usługodawcy (`/vendors`):**
   * Zakontraktowani usługodawcy + baza kandydatów (oceny, plusy/minusy, oferty) z awansowaniem do zakontraktowanych oraz automatyczną/ręczną **synchronizacją z budżetem** (`vendor_id`).
6. **Raporty i Studio Druku (`/reports`):**
   * Zestawienia dla cateringu, hotelu i transportu (z wykluczeniem gości rozważanych).
   * Studio druku A4 PDF dla personalizowanych zaproszeń (na bazie PNG/DOCX) i bilecików z kodem QR RSVP, paczka ZIP z kodami QR oraz winietki.

---

## Uruchomienie lokalne

### 1. Konfiguracja zmiennych środowiskowych (`backend/.env`)

Utwórz plik `backend/.env`:

```env
TURSO_DATABASE_URL=https://twoja-baza.turso.io
TURSO_AUTH_TOKEN=twoj-token-turso
JWT_SECRET=bardzo-dlugi-losowy-sekret-produkcyjny
```

*(Do testów lokalnych można też użyć lokalnego pliku SQLite: `TURSO_DATABASE_URL=file:local.db` bez tokena).*

### 2. Backend (FastAPI)

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

* API dostępne pod: `http://127.0.0.1:8000`
* Dokumentacja Swagger: `http://127.0.0.1:8000/docs`

### 3. Frontend (React + Vite)

Opcjonalnie utwórz `frontend/.env` (domyślnie wskazuje na `http://127.0.0.1:8000`):

```env
VITE_API_URL=http://127.0.0.1:8000
```

Uruchomienie:

```powershell
cd frontend
npm install
npm run dev
```

* Aplikacja dostępna pod: `http://127.0.0.1:5173`

---

## Wdrożenie produkcyjne (Turso + Render + Vercel)

1. **Turso:** Utwórz bazę w Turso i pobierz `TURSO_DATABASE_URL` (`https://...`) oraz `TURSO_AUTH_TOKEN`.
2. **Render (Backend):**
   * Root Directory: `backend`
   * Build Command: `pip install -r requirements.txt`
   * Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   * Zmienne środowiskowe: `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `JWT_SECRET`.
3. **Vercel (Frontend):**
   * Root Directory: `frontend`
   * Build Command: `npm run build`, Output Directory: `dist`
   * Zmienna środowiskowa: `VITE_API_URL=https://twoj-backend.onrender.com`

---

## Pierwsze konto i panel administratora

* **Pierwszy zarejestrowany użytkownik** w pustej bazie automatycznie otrzymuje uprawnienia administratora (`is_admin = 1`) oraz zatwierdzenie (`is_approved = 1`).
* Kolejni rejestrujący się użytkownicy otrzymują własne `wedding_id`, ale domyślnie mają `is_approved = 0` i wymagają zatwierdzenia przez administratora w zakładce **Panel Administratora** (`/admin`).
