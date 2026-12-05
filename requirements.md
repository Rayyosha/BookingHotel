# requirements.md — P01–P12 amaliyotlari bo'yicha talablar

**Kurs:** Advanced Software Design and Architecture (Pearson BTEC L6)
**Loyiha:** `hotel-booking` — o'ylab topilgan mehmonxona bron qilish ilovasi (xonalar R7 Standard, R8 Deluxe; mehmonlar Maya, Omar, Nora, Ali)
**Muhit:** macOS + PyCharm terminali, Python 3.10+ (kurs 6 tilni qo'llaydi, bu hujjat Python yo'lini oladi)

Bu hujjat har bir amaliyot (P) uchun **nima qilinishi kerakligini** yozadi: maqsad, natija (deliverable), texnik talablar, tekshiruvlar va oldingi amaliyot bilan bog'liqligi. Manba: kurs materiallari matni (P01, P02, P03, P04, P05 qisqa; P06, P07, P09, P10, P11, P12 batafsil).

> ⚠️ **Manba bo'yicha ogohlantirishlar (oldin o'qing)**
> - **P03 va P04** faylda faqat qisqa "reja" ko'rinishida bor. P04 kodining aniq tarkibi (8 ta test, R1–R6 qoidalarining to'liq matni) faylda **berilmagan** — ular faqat P05/P06 matnidan qayta tiklangan. R1–R6 dan faqat **R6** matni aniq ("xabar yuborilmasa ham, bron saqlanib qoladi").
> - **P08 (Redis kesh)** uchun alohida dars matni faylda **yo'q**. P08 talablari P07 oxiri, P09 boshi, P11/P12 ichidagi eslatmalardan yig'ilgan; aniq qadamlar va testlar nomi noma'lum.
> - Faylning boshidagi P01 "kurs xaritasi" boshqa raqamlashdan foydalanadi (u yerda P11 = "Protect the last seat", P13 = "safe retry" va h.k.). Bu hujjat esa **faylning o'zidagi haqiqiy dars sarlavhalariga** tayangan (P09 = double booking, P10 = queue, P11 = retry, P12 = replica).
> - Kurs matnida Windows buyruqlari (`curl.exe`, PowerShell `$env:`) ko'p. Mac uchun: `curl`, `export VAR=...` ishlating.

---

## 0. Umumiy talablar (barcha amaliyotlar uchun)

| Talab | Tafsilot |
|---|---|
| Papka | Bitta `hotel-booking/` papkasi P04 dan P12 gacha o'sib boradi. Har amaliyot oldingisi tugagan joydan boshlanadi. |
| Hujjatlar | `docs/` ichida: `requirements.md` (R1–R6), `design-notes.md` (har P uchun `# Pxx design notes` bo'limi), ADR fayllari, `diagrams.drawio`. |
| Xavfsizlik to'ri | Har refaktoringda: testlar + `python main.py --demo` (to'qqiz qator) + `python main.py --race` natijasi o'zgarmasligi kerak (ataylab o'zgartirilgan joydan tashqari). |
| Arxitektura tekshiruvi | P06 dan boshlab `lint-imports` → `Contracts: 3 kept, 0 broken.` |
| Commit | P09 dan boshlab har amaliyot oxirida aniq xabar bilan commit (pastda ko'rsatilgan). |
| Docker | P07 dan boshlab Docker Desktop (Mac) ishlashi shart: PostgreSQL 18, P08 dan Redis 8, P12 dan replica. |

### Tekshiruvlar soni (Python) — har P oxirida

| Amaliyot | `python -m unittest` | `lint-imports` | Jami "checks" |
|---|---|---|---|
| P04 / P05 | 8 | — | 8 |
| P06 | 8 | 3 | 11 |
| P07 | 12 | 3 | 15 |
| P08 | 14 | 3 | 17 |
| P09 | 16 | 3 | 19 |
| P10 | 19 | 3 | 22 |
| P11 | 23 | 3 | 26 |
| P12 | 27 | 3 | 30 |

---

## P01 — Kurs bilan tanishish va loyiha bazasi (baseline)

**Maqsad:** Kod yozmasdan, bron muammosini aniq loyiha bazasiga aylantirish. Misol: kontsert chiptalari (Claire, Alex, Emma; 20 ta raqamsiz chipta, bir mijozga bitta, to'lovsiz).

**Natija (deliverable):**
- Juftlikda: odamlar va scope; **3 ta mijoz harakati**; **2 ta bron qoidasi**; **3 ta sifat muammosi**; kontekst eskizi; **5 ta biznes atama**; ochiq savollar va rollar.
- Boshqa juftlikdan bitta talabga peer-review va tuzatilgan jumla.
- Shaxsiy refleksiya.
- (Ixtiyoriy) "project baseline ZIP": `Scope.md`, `Requirements.md`, `Worked-example.md`.

**Asosiy g'oyalar:**
- Ekranda ko'ringan narsa ≠ saqlangan yozuv. "Confirmed" yozuvi emas, saqlangan bron natija hisoblanadi.
- Booking (qaror), Storage (saqlash), Email (xabar) — har biri alohida vazifa.
- Klassik xatolar: oxirgi chiptani ikki kishi oladi; ikki marta bosish ikki bron qiladi; ekranda xato, lekin bron mavjud. (Bular keyinroq P09, P11 da kodda hal qilinadi.)

**Keyingisiga bog'liqlik:** P02 uchun bitta savol olib kelish ("ishlayotgan dastur vaqtinchalik ma'lumotni saqlashdan oldin qayerda tutadi?").

---

## P02 — OS, yadro (kernel) va jarayon hayot sikli

**Maqsad:** Bitta kichik Python jarayonini OS ostida kuzatish.

**Natija:** To'ldirilgan **P02 worksheet**: muhit, fayl so'rovi yo'li, jarayon kuzatuvlari, parent/child vaqt chizig'i, Windows/POSIX taqqoslash, o'zgartirilgan kod natijasi, runtime qarori, refleksiya. `output/child-result.txt` kompyuterda saqlanadi.

**Talablar:**
1. Lab ZIP (`p02-lab`) ni yuklab, ochish; Python 3.10+ tekshirish.
2. Mac Terminalda: `python3 -u ./starter/parent.py`
3. Child jarayon Enter kutayotganda ikkinchi terminalda uning **PID** va **PPID** sini topish (`ps`, Activity Monitor) va yozib olish.
4. Enter bosish, `output/child-result.txt` ni ochish, voqealar tartibini yozish.
5. `fork`/`exec`/`wait` (POSIX) va Windows jarayon yaratishni taqqoslash.
6. `EXIT_CODE` ni 7 dan 0 ga o'zgartirishdan **oldin** natijani bashorat qilish, keyin ishga tushirib haqiqiy natijani yozish.
7. Barcha o'lchovlarga birlik qo'yish; simulyatsiya/berilgan namunalarni shunday deb belgilash.

**Bog'liqlik:** Mehmonxona loyihasiga to'g'ridan-to'g'ri kod bermaydi; process/thread, vaqtinchalik va saqlangan ma'lumot farqi P09–P10 uchun asos.

---

## P03 — Mehmonxona domeni va UML workshop  ⚠️ (manbada qisqa)

**Maqsad:** Kichik mehmonxona ish oqimini klasslar va sequence diagram bilan modellashtirish. Kod yo'q.

**Natija:** Kichik **class diagram**, **booking sequence diagram** va **invariant**.

**Talablar (faylda berilgani):**
- `Room`, `DateRange`, `Reservation`, `Notification` ga mas'uliyatlarni taqsimlash; multiplicity chizish; composition vs inheritance ni asoslash.
- Muvaffaqiyatli yo'l va "bo'sh xona yo'q" yo'lini kuzatish; har bog'lanishni talabga moslashtirish.
- Namuna: R7 12–14 noyabr bo'sh; sana **yarim ochiq oraliq** `[check_in, check_out)`. Birinchi so'rov tasdiqlanadi, ustma-ust tushgan ikkinchisi rad etiladi.
- Natija `docs/design-notes.md` ga "P03 notes" sifatida kiradi (P05 papka tuzilmasida ko'rsatilgan).

**Bo'shliq:** P03 ning to'liq hotel matni va `docs/requirements.md` (R1–R6) ning aniq matni faylda yo'q. Faylda P03 ostida eski sillabusdan qolgan "locked data structures" mavzusi bor — u joriy topshiriq emas.

---

## P04 — Bron dizaynini refaktoring qilish  ⚠️ (manbada qisqa)

**Maqsad:** Xulq-atvorni saqlagan holda bitta mas'uliyat yoki bog'liqlikni yaxshilash (SOLID).

**Natija:** Before/after dependency eskizi va xulq tekshiruvlari; ishlaydigan Python kodi.

**Talablar (P04 matni + P05/P06 dan tiklangan):**
- Boshlang'ich holat: booking siyosati, SQL va email aralashgan kod.
- `BookingService` **ikkita interfeysga** bog'liq bo'lishi kerak: reservation store va notification sender (`NotificationPort` → adapter). Email ↔ SMS almashtirilganda `BookingService` o'zgarmaydi (S5).
- **8 ta test** (`test_booking_service.py`), `python -m unittest -v` → 8 OK.
- **R6 testi:** xabar yuborilmasa ham bron saqlanadi va yashirilmaydi.
- `python main.py --demo` aynan shu **to'qqiz qatorni** chiqaradi:
  ```
  Free rooms 12-14 Nov: R7, R8
  Maya books R7 12-14 Nov: Accepted R101
  Omar books R7 13-15 Nov: Unavailable
  Nora books R7 14-16 Nov: Accepted R102
  Omar books R8 15-15 Nov: InvalidDates
  Free rooms 12-14 Nov: R8
  Maya cancels R101: True
  Free rooms 12-14 Nov: R7, R8
  Confirmation emails sent: 2
  ```
- `python main.py --race` (ikki thread, 0.5 s "slow step") — hozircha **double booking** ni ko'rsatadi:
  ```
  Maya: Accepted R101
  Omar: Accepted R102
  Confirmed reservations for R7 on 12-14 Nov: 2
  Double booking! Both requests checked before either one saved.
  ```

**Bo'shliq:** 8 ta testning nomlari, R1–R5 ning matni va P04 starter kodi faylda yo'q — P04 dars sahifasidagi "Runnable code" ZIP dan olish kerak.

---

## P05 — Mehmonxona domeni va kontekst chegaralari (DDD)

**Maqsad:** Kodga tegmasdan, mehmonxonaning 4 ta biznes sohasini (bounded context) yozib chiqish, toki P06 da har biri modulga aylansin.

**Natija (papka):**
```
docs/quality-scenarios.md   YANGI: stakeholderlar + S1–S6
docs/contexts.md            YANGI: Words, 4 kontekst, Same word..., Rule owners, Between contexts
docs/diagrams.drawio        YANGI sahifa: "Context map"
kod                         O'ZGARMAYDI: 8 test yashil
```

**1. `docs/quality-scenarios.md`** — Stakeholders jadvali (Guest, Receptionist, Hotel manager, Dev team, Email/SMS va to'lov provayderlari) va har biri o'lchovli 6 ssenariy:

| # | Sifat | Vaziyat | O'lchov | Qayerda tekshiriladi |
|---|---|---|---|---|
| S1 | Performance | 200 mehmon 1 daqiqada 12–14 noyabrga qidiradi | to'g'ri natija; **p95 ≤ 1 s** | P08, P23 |
| S2 | Data integrity | 100 juft mehmon bir xona/kechani bir vaqtda bron qiladi | **0 double booking** | P09 |
| S3 | Availability | Email provayder 10 daqiqa ishlamaydi | har to'g'ri bron saqlanadi; xatolar hisoblanadi | P04 (R6), P10 |
| S4 | Security | Mehmon 100 marta boshqaning bronini o'qishga urinadi | 0 ta begona bron ko'rsatiladi | P21 |
| S5 | Modifiability | SMS tasdiqlash qo'shiladi | `BookingService` tahrirlanmaydi; ≤ 2 fayl | P04 |
| S6 | Sustainability | 1000 ta qidiruv, o'zgarishdan oldin/keyin | 1000 qidiruvga ≥ 20% kam Wh | P08, P24 |

Har ssenariy 7 qatordan iborat; har "Measure" da raqam bo'lishi shart.

**2. `docs/contexts.md`:**
- **Words:** 18 ta so'z, ma'nosi va koddagi nomi (yoki "not in code yet").
- **4 kontekst** — har biri uchun: Job, Words, Rules this context owns, Needs from other contexts, Tells other contexts:
  - **Rooms (Inventory)** — xonalar, turi, narxi, xizmatdan tashqari.
  - **Reservations** — mehmon yashashlari; "bitta xonada bir kechani ikki Confirmed bron bo'lishmaydi".
  - **Payments** — depozitlar.
  - **Notifications** — xabarlar, kanal (email/SMS), status Sent/Failed.
- **Same word, different meaning:** Room, Status (Confirmed/Paid/Sent), Cancel.
- **Rule owners** — 8 karta, har biriga bitta egasi va sababi:

| # | Qoida | Egasi |
|---|---|---|
| 1 | Xonada kechani bo'lishgan ikki Confirmed bron bo'lmaydi | Reservations |
| 2 | Check-out check-in dan keyin | Reservations |
| 3 | Bekor qilish kechalarni bo'shatadi | Reservations |
| 4 | Xizmatdan tashqari xona taklif qilinmaydi | Rooms |
| 5 | Kecha narxi xona turiga bog'liq | Rooms |
| 6 | Depozit = yashash narxining 30% | Payments |
| 7 | Faqat Paid depozit qaytariladi | Payments |
| 8 | Muvaffaqiyatsiz xabar Failed deb yoziladi va bronni o'zgartirmaydi (R6) | Notifications |

- **Between contexts** — 3 chegara:
  - Reservations → Rooms (savol): "Qaysi xonalar bor?"
  - Reservations → Payments (savol, **P17 dan**): reservation id + summa → Paid | Declined
  - Reservations → Notifications (**event** `ReservationConfirmed`, kutmaydi), aynan 5 maydon: `reservationId, guestEmail, roomNumber, checkIn, checkOut`. "Never crosses": Reservations ning bronlar ro'yxati.

**3. draw.io "Context map":** 4 quti (Reservations yashil), 3 ta belgili strelka, hammasi Reservations dan chiqadi (2 solid "Asks", 1 yashil nuqtali "Announces").

**Tekshiruv:** `python -m unittest -v` → hali ham 8 OK (kod o'zgarmagan).

---

## P06 — To'rtta kontekstni chegarasi tekshiriladigan modullarga aylantirish (Modular monolith)

**Maqsad:** P05 dizaynini kodda real qilish; bir modul boshqasining ichki kodiga kirsa test yiqilishi.

**Natija (Python):**
```
hotel_booking/
├── notifications/  __init__.py (Confirmation, NotificationSender), internal.py (Email/SMS sender)
├── payments/       __init__.py (contract), internal.py (simulated payment)
├── reservations/   __init__.py, booking.py, domain.py, internal.py (InMemoryReservationStore)
├── rooms/          __init__.py, catalog.py, internal.py
└── __init__.py     faqat docstring (endi hamma klassni re-export qilmaydi)
main.py             wiring: ichki kodni nomlaydigan YAGONA ilova fayli
pyproject.toml      YANGI: import-linter, 3 ta contract
test_booking_service.py   P04 dagi 8 test (faqat importlar va fake sender o'zgaradi)
docs/adr-001-modular-monolith.md   YANGI
docs/diagrams.drawio   YANGI sahifa "Modules"
```

**Qadamlar va talablar:**
1. **Lock the behaviour:** 8 test, demo, race natijasini `design-notes.md` ga `## Before` sifatida yozish.
2. To'rt modul papkasi (public contract + `internal`).
3. Rooms va Notifications ni ko'chirish. Notifications o'zining **`Confirmation`** tipini oladi (P05 dagi 5 maydon). `send_confirmation(confirmation: Confirmation)` — endi `Reservation` emas.
4. Reservations (`BookingService` + store) ni ko'chirish; **Payments** contract + simulated implementatsiya (summa sentlarda; hali chaqirilmaydi — P17 saga).
5. **Wiring:** `main.py` ichki klasslarni nomlaydigan yagona ilova fayli. `BookingService` konstruktori P04 dagidek: (xonalar ro'yxati, store, sender).
6. **Arxitektura testlari** (`pyproject.toml`, `pip install import-linter`, `lint-imports`):
   - Rule 1: `hotel_booking.reservations` → `rooms.internal`, `payments.internal`, `notifications.internal` ni import qila olmaydi.
   - Rule 2: `hotel_booking.rooms` boshqa hech bir modulga bog'liq emas.
   - Rule 3: `payments` va `notifications` → `reservations` ga bog'liq emas.
7. **Ataylab buzish:** Reservations da `EmailNotificationSender` ni to'g'ridan-to'g'ri ishlatish → contract qizil → qaytarish; `design-notes.md` ga yozish.
8. **Isbot:** 11 yashil (8 test + 3 contract), **xuddi o'sha to'qqiz demo qatori**, race hali ham double-book qiladi (P09 tuzatadi). `## After` = `## Before`. ADR-001 yozish; "Modules" diagrammasi (5 quti, 3 "Uses", 1 "Implements", qizil "Forbidden").

**design-notes.md P06 bo'limlari:** Before, Modules, Architecture rules, Broken on purpose, After.

---

## P07 — Sig'im hisobi (capacity estimate) va PostgreSQL bilan HTTP API

**Maqsad:** Konsol ilova `http://localhost:5080` dagi veb-ilovaga aylanadi, bronlar PostgreSQL ga ko'chadi va qayta ishga tushirishdan keyin ham saqlanadi.

**Paketlar (`requirements.txt`):**
```
fastapi==0.162.0
uvicorn==0.54.0
sqlalchemy==2.1.6
psycopg[binary]==3.3.6
httpx==0.28.1
```
(+ P06 dagi import-linter). O'rnatish: `python -m pip install -r requirements.txt` (PyCharm venv ichida).

**1. `docs/capacity.md`** (taxmin, o'lchov emas):

| Taxmin | Qiymat |
|---|---|
| Kunlik tashrif | 1 440 |
| Tashrifga qidiruv | 20 |
| Kunlik bron | 20 |
| Peak koeffitsient | 10 |
| Qidiruvga so'rov | 40 (har xonaga bitta) |

Natijalar: o'rtacha 0.33 qidiruv/s; peak **3.33/s = 200/daqiqa (S1)**; peak DB so'rovlari **133/s**; saqlash 20×365×600 B = **4.38 MB/yil**; bandwidth peak: qidiruv 6.67 KB/s, rasmlar 333 KB/s. "To measure later": 1000 qidiruvning p95 (≤ 1 s) va qidiruvga DB so'rovlari (`GET /stats`) — P08.

**2. Docker:** `docker-compose.yml` — `postgres:18`, DB/user/parol `hotel`, port `5432:5432`, `./db/init.sql` → `/docker-entrypoint-initdb.d/`, volume `hotel-data`. Port band bo'lsa: `15432:5432` va `export HOTEL_DB_PORT=15432`.

**`db/init.sql`:**
```sql
CREATE TABLE rooms (
    number text PRIMARY KEY,
    type   text NOT NULL
);
CREATE TABLE reservations (
    id          text PRIMARY KEY,
    guest_name  text NOT NULL,
    guest_email text NOT NULL,
    room        text NOT NULL,
    check_in    date NOT NULL,
    check_out   date NOT NULL,
    status      text NOT NULL CHECK (status IN ('Confirmed', 'Cancelled')),
    CHECK (check_out > check_in)
);
INSERT INTO rooms (number, type) VALUES ('R7', 'Standard'), ('R8', 'Deluxe');
```
Jadvallar orasida **foreign key yo'q** (har modul o'z ma'lumotiga ega). Tekshirish: `docker compose exec db psql -U hotel -d hotel -c "SELECT * FROM rooms;"`.

**3. `docs/openapi.yaml`** (API contract, kod emas, shu fayl manba; Swagger Editor da xatosiz):

| Operatsiya | Chaqiradi | Muvaffaqiyat | Xatolar |
|---|---|---|---|
| `GET /rooms/availability?checkIn=&checkOut=&limit=&after=` | FindFreeRooms | **200** `{checkIn, checkOut, rooms:[{number,type}], next}` | 400 InvalidDates, 400 InvalidRequest |
| `POST /reservations` body: `guestName, guestEmail, room, checkIn, checkOut` | Reserve | **201** `{"id":"R101","status":"Confirmed","notificationFailed":false}` | 409 Unavailable, 400 InvalidDates, 400 UnknownRoom, 400 InvalidRequest |
| `DELETE /reservations/{id}` | Cancel | **204**, body yo'q | 404 NotFound |

- Hamma xato — **RFC 9457 problem details**, `Content-Type: application/problem+json`, aynan 3 kalit: `{title, status, detail}`. Mijoz `title` ni solishtiradi.
- `limit`: 1–100 butun son (standart 20); `after`: cursor pagination, xona raqami **matn tartibida** (R10 < R7).
- Xona turi qat'iy ro'yxat emas, `rooms` jadvalidan keladi.
- FastAPI o'z OpenAPI sini chiqarmasligi kerak: `FastAPI(openapi_url=None, docs_url=None, redoc_url=None)`; ilova `GET /openapi.yaml` orqali `docs/openapi.yaml` ni beradi.

**4–5. Veb-ilova va endpointlar:** `hotel_booking/api.py` (4 modul **tashqarisida**), `create_app(rooms, unit_of_work)`. `python main.py` → API; `--demo` va `--race` hali ham P06 qatorlarini chiqaradi. So'rov jismlari: `docs/requests/maya-r7.json`, `omar-r7.json`, `omar-r8.json`.

**6. 4 ta API testi** (`TestClient`, tarmoqsiz va DB siz): qidiruv 200; bron 201 keyin 409; noto'g'ri sanalar 400; bekor qilish 204 keyin 404. → Python: 12 test + 3 contract = **15**.

**7. PostgreSQL store'lar:** `PostgresReservationStore` va `PostgresRoomCatalog` — Reservations/Rooms ning `internal` kodida; faqat wiring nomlaydi. `BookingService` qoidasi o'zgarmaydi. Har so'rov — bitta unit of work (Session).

**8. `docs/api-check.md`** — `docker compose down -v && docker compose up -d`, so'ng 7 so'rov (har biriga ✓):
1. GET 12–14 → 200, R7 va R8
2. POST Maya R7 12–14 → 201 R101
3. POST Omar R7 13–15 → 409 Unavailable
4. POST Omar R8 15–15 → 400 InvalidDates
5. GET 12–14 → 200, faqat R8
6. DELETE R101 → 204
7. DELETE R101 → 404 NotFound

**Restart tekshiruvi:** Maya qayta → 201 R102; ilovani Ctrl+C bilan to'xtatib qayta yoqish; qidiruv → faqat R8. psql: R101 Cancelled, R102 Confirmed.

**design-notes.md P07:** API decisions, API tests, After. Oxirida `docker compose down` (**`-v` siz** — P08 shu ma'lumotdan boshlanadi).

---

## P08 — Bo'sh xona qidiruvi uchun Redis kesh  ⚠️ (manbada alohida dars matni yo'q)

**Maqsad:** Qidiruv peak da 133 DB so'rov/s beradi (har xonaga bitta). Qidiruvni o'lchash → Redis kesh qo'shish → qayta o'lchash → eskirgan (stale) kesh xavfini ko'rish. S1 va S6 ga nisbatan baholash.

**Boshqa P lardan ma'lum bo'lgan talablar:**
- `docker-compose.yml` ga **Redis 8** servisi; port 6379, band bo'lsa `HOTEL_REDIS_PORT`.
- Python paketi `redis` (`from redis import Redis`); wiring ishga tushishda `redis.ping()` — Redis ishlamasa to'xtaydi.
- `hotel_booking/api_cache.py`: `AvailabilityCache` va `RedisKeyValueStore`; `create_app(rooms, unit_of_work, stats, cache)`.
- Qidiruv javoblari Redis da **30 soniya** saqlanadi (P12 legendasi).
- Muvaffaqiyatli bron (201) dan keyin, unit of work tugagach, `cache.invalidate()` chaqiriladi (P11 kodi).
- **`GET /stats`** endpointi: DB so'rovlari soni (`CountingReservationStore` + `Stats`) va **to'rtta kesh hisoblagichi**.
- O'lchash skripti `tools/measure.py`: 1000 qidiruv, p95 ni kesh bilan va keshsiz.
- Hujjatlar: `docs/cache-experiment.md` (oldin/keyin o'lchovlar, stale-cache xavfi) va `docs/adr-002-cache-availability.md`.
- Natija: **17 yashil** (Python: 14 test + 3 contract).

**Bo'shliq:** P08 qadamlar jadvali, 2 ta yangi testning mazmuni, kesh hisoblagichlarining aniq nomlari, `openapi.yaml` versiyasi va ADR-002 matni faylda yo'q. P08 dars sahifasidan yoki "Runnable code" dan oling.

---

## P09 — Oxirgi joyni himoya qilish: double booking ni to'rt usulda tuzatish

**Maqsad:** P08 tez, lekin noto'g'ri: ikki bir vaqtdagi bron bitta xonani ikki marta sotadi. Buni ataylab takrorlash, 4 usulda tuzatish va "unutib bo'lmaydigan" tuzatishni (DB constraint) saqlash. S2 ni yopadi.

**Qadamlar:**

| # | Ish | Natija |
|---|---|---|
| 1 | Reproduce: `tools/race_http.py` ikki POST ni (Maya, 500 ms dan keyin Omar, oldin 1 ta warm-up `GET /stats`) yuboradi; `HOTEL_SLOW_STEP` check va save orasidagi bo'shliqni kengaytiradi | 2 ta Confirmed qator; `db/init.sql` ga `reservation_ids` sequence |
| 2 | Interleaving: ikki so'rovning SQL lari vaqt tartibida, 8 qatorli trace, anomaliya nomi | `docs/interleaving.md` |
| 3 | Ilova ichidagi lock (list store'da) | `--race` → "Only one guest has R7." |
| 4 | Ikkinchi instance: `HOTEL_PORT=5081 python main.py`; `python tools/race_http.py http://localhost:5081` | double booking qaytadi → in-process lock 2 jarayonda ishlamaydi |
| 5 | `SELECT … FOR UPDATE` guard qatorida (2 ta psql terminal) | yutqazgan ~0.91 s kutdi |
| 6 | Optimistic version: `UPDATE … SET version = version + 1 WHERE room='R7' AND version = 0` → 0 qator bo'lsa ROLLBACK va **hammasini qaytadan** (cheklangan retry) | hech kim kutmaydi, yutqazgan ishni 2 marta qiladi |
| 7 | **Exclusion constraint** — tanlangan yechim | DB o'zi qoidani saqlaydi; ilova 409 ga xaritalaydi |
| 8 | ADR-003 | `docs/adr-003-booking-concurrency.md` |

**Guard jadvali (5–6 qadamlar uchun, Reservations egalik qiladi):**
```sql
CREATE TABLE room_booking_guard (
    room    text PRIMARY KEY,
    version integer NOT NULL DEFAULT 0
);
INSERT INTO room_booking_guard (room) VALUES ('R7'), ('R8');
```

**Yakuniy `db/init.sql` o'zgarishlari:**
```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;
-- reservations jadvali ichida:
    CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
        room WITH =,
        daterange(check_in, check_out, '[)') WITH &&
    ) WHERE (status = 'Confirmed')
-- id lar sanashdan emas, sequence dan:
CREATE SEQUENCE reservation_ids START 101;
```

**Store talablari:**
- Store **faqat** SQLSTATE `23P01` **va** constraint nomi `reservations_no_overlap` bo'lganda `OverlapRejected` ko'taradi → `BookingService` → `Unavailable` → HTTP **409**. Boshqa xatolar (masalan `23505` dublikat id) yashirilmaydi.
- Pre-check (`has_overlap`) qoldiriladi (qulaylik), lekin va'da — constraint.
- `InMemoryReservationStore.save` ham ustma-ust bronni rad etishi kerak.

**2 ta yangi test (16 test + 3 = 19):**
- `test_two_bookings_at_the_same_moment_give_the_room_one_reservation` — slow_step=0.3, ikki thread → `[201, 409]`, 1 ta Confirmed.
- `test_the_store_refuses_an_overlapping_save_even_without_the_pre_check` — `save` to'g'ridan-to'g'ri `OverlapRejected`.

**Yakuniy tekshiruv:** 19 yashil; `--race` → "Only one guest has R7."; race tool bitta va ikkita instance bilan → bitta 201, bitta 409; psql da to'g'ridan INSERT → `conflicting key value violates exclusion constraint "reservations_no_overlap"`.

**ADR-003:** qaror, 3 rad etilgan alternativa (in-process lock, FOR UPDATE, optimistic version) va ularning narxi, consequences, qachon qayta ko'rib chiqish.

**Commit:** `P09: protect the booking rule in the database`

> **P17 eslatmasi:** In-memory navbat (P10) jarayon o'lsa ishlarni yo'qotadi; mustahkam yechim — **transactional outbox** (ishni bron bilan bir tranzaksiyada DB ga yozish). Bu P17 da qilinadi, P01–P12 doirasida emas.

---

## P10 — Bounded async processing: email ni so'rov yo'lidan olib chiqish

**Maqsad:** Bron ~3 ms, lekin so'rov 1 s davom etadi, chunki email so'rov ichida yuboriladi. Email ni fon worker ga berish, navbatni **chegaralash**, rad etishlarni hisoblash. S3 ni qo'llab-quvvatlaydi.

**Muhit o'zgaruvchilari:** `HOTEL_EMAIL_SECONDS` (sekin sender, masalan 1), `HOTEL_QUEUE_CAPACITY` (standart **10**), `HOTEL_WORKERS` (standart 1).

**Qadamlar va talablar:**
1. **O'lchash:** `HOTEL_EMAIL_SECONDS=1` bilan bron ~1.02 s → `docs/queue-trace.md` birinchi qatori.
2. **Navbatga qo'yish:** `QueuedNotificationSender` (Notifications `internal.py` da) `NotificationSender` contractini o'raydi; so'rov millisekundlarda javob beradi; 19 yashil saqlanadi.
3. **Burst:** `tools/burst.py` 30 ta bronni ketma-ket yuboradi. `HOTEL_QUEUE_CAPACITY=10000` bilan: 30 qabul, 0 rad, 29 xotirada → unbounded natija yoziladi.
4. **Chegara:** navbat sig'imi; `GET /stats` ga 4 hisoblagich (kesh hisoblagichlari yonida):
   `notificationsAccepted`, `notificationsRejected`, `notificationsCompleted`, `notificationsQueued`. `NotificationCounts` Notifications contractiga qo'shiladi.
5. **Backpressure:** capacity=10 bilan burst → masalan `{"accepted":11,"rejected":19,"completed":0,"queued":10}`; ~11 s dan keyin `accepted = completed`, `queued = 0`. **Hamma 30 bron baribir 201** — faqat tasdiqlash xati rad etiladi.
   Invariantlar: `accepted + rejected = 30`; `queued ≤ capacity`; `accepted − completed − queued` ∈ [0, worker soni].
6. **Shutdown:** drain (navbatni bo'shatish) + `main.py` da shutdown hook; Ctrl+C drain qilib, buni aytadi. Drain `kill -9` dan himoya qilmaydi — buni halol yozish.
7. **Concurrency modelini tanlash:** 6 shakl — bounded queue + worker (**tanlangan**), actor, reactive pipeline, fork–join, structured concurrency, STM. `design-notes.md` ga 5 ta rad etish (sabab ishning xususiyati bo'lsin, kutubxona emas), tanlov va uning chegarasi.
8. **ADR-004:** `docs/adr-004-notification-concurrency.md` — model, 5 rad etilgan, ikki halol oqibat (masalan, o'ldirilgan jarayon navbatdagi xatlarni izsiz yo'qotadi), qachon qayta ko'rib chiqish.

**3 ta yangi test (19 + 3 = 22):**
- `test_a_booking_does_not_wait_for_a_slow_confirmation`
- `test_a_burst_larger_than_the_bound_is_refused_and_counted`
- `test_a_drained_shutdown_finishes_everything_it_accepted`

**`docs/queue-trace.md` bo'limlari:** Before, unbounded, bounded, shutdown, nima hali ham yo'qoladi.

**Commit:** `P10: send confirmations from a bounded queue`

---

## P11 — So'rov xatosi va xavfsiz qayta urinish (retry / idempotency)

**Maqsad:** Maya javobni olmadi va qayta bosdi → P09 qoidasi uni o'z xonasi uchun **409** bilan rad etadi. Retry ni xavfsiz qilish: bir xil kalit bilan qayta so'rov birinchi javobni olsin.

**Qadamlar:**

| # | Ish | Natija |
|---|---|---|
| 1 | Javobni tashlab, qayta yuboradigan test → retry 409 oladi (**yiqilishi kerak**) | test faylida yiqiluvchi test; design-notes da 1 qator |
| 2 | `idempotency_keys` jadvali | `db/init.sql` (+ `docker compose down -v && up -d`) |
| 3 | Kalitni bron bilan **bitta tranzaksiyada** claim qilish | key store, o'zgargan unit of work |
| 4 | Duplicate-key xatosi = retry signali → birinchi javobni qaytarish | retry o'sha bronni oladi |
| 5 | Saqlangan `request_hash` boshqacha → **422 IdempotencyKeyReused** | test + openapi |
| 6 | Retry helper: exponential backoff + full jitter + deadline | `api_retry.py` va u to'xtashini tekshiruvchi test |
| 7 | ADR-005 | `docs/adr-005-idempotent-booking.md` |

**Jadval:**
```sql
CREATE TABLE idempotency_keys (
    key            text PRIMARY KEY,
    request_hash   text NOT NULL,
    reservation_id text,
    created_at     timestamptz NOT NULL DEFAULT now()
);
```
Kalitlar **24 soat** saqlanadi.

**`POST /reservations` algoritmi:**
- `Idempotency-Key` header **ixtiyoriy**. Yo'q bo'lsa — aynan P10 xulqi.
- Bor bo'lsa, bitta tranzaksiyada:
  1. `INSERT INTO idempotency_keys (key, request_hash)` — PK kim birinchi ekanini hal qiladi (bir vaqtdagi ikkinchisi kutadi).
  2. Odatdagi bron.
  3. Qabul qilinsa `UPDATE … SET reservation_id`; rad etilsa kalit bo'shatiladi (keyingi urinish qayta sinashi uchun).
- Duplicate key bo'lsa: hash bir xil → **201** saqlangan `reservation_id` bilan; hash boshqa → **422** `{"title":"IdempotencyKeyReused",...}`.
- `request_hash` = guestName|guestEmail|room|checkIn|checkOut ning hashi.
- 201 dan keyin `cache.invalidate()`.
- `docs/openapi.yaml`: header va 422 qo'shiladi, versiya **1.3.0**.

**Retry helper (`with_backoff(operation, deadline_ms, ...)`):** ceiling 100 ms dan boshlanib ikki barobar: 200, 400, 800 … **3200 ms** gacha; har kutish = `random(0, ceiling)` (full jitter); keyingi kutish deadline dan oshsa to'xtaydi (urinishlar soni bilan emas). Testda `wait`, `sleep`, `now` injeksiya qilinadi.

**Yakun:** **26 yashil** (Python: 23 test + 3). ADR-005 da Context, Decision, Consequences, Rejected (kamida "shunchaki bron bormi deb tekshirish" varianti va nega ishlamasligi).

**Commit:** `P11: idempotent booking and safe retry`

---

## P12 — Read replica va read-your-writes

**Maqsad:** Ikkinchi PostgreSQL (replica) qo'shish, lag ni o'lchash, o'qishlarni unga ko'chirish va mehmon **har doim o'z bronini ko'rishini** kafolatlash.

**Qadamlar:**

| # | Ish | Natija |
|---|---|---|
| 1 | Replica qo'shish | `docker-compose.yml` (`replica` servisi, port **5433**), `db/pg_hba.conf` (replication qatori), `db/init.sql` ga `SELECT pg_create_physical_replication_slot('replica');` |
| 2 | Lag ni o'lchash | `docs/replica-lag.md` |
| 3 | Replica dan o'qish | `GET /reservations/{id}`, ikkinchi DB ulanishi, 1 yiqiluvchi test |
| 4 | O'z o'qishlari primary ga | `ReadYourWrites` router, cookie, +3 test → **30 yashil**, contract **1.4.0** |
| 5 | Mashina to'xtaganda | `replica-lag.md` ga 2 qator |
| 6 | ADR-006 | `docs/adr-006-read-replica.md` |

**1. Replica:** o'sha `postgres:18` image; birinchi startda `pg_basebackup -h db -U hotel -D "$PGDATA" -R -X stream -S replica --checkpoint=fast`; keyin streaming. Primary ga: o'z `pg_hba.conf` ini o'qish va to'xtagan replica uchun ≤ 1 GB WAL saqlash. **`docker compose down -v` majburiy**, aks holda init.sql ishlamaydi va slot yaratilmaydi.
Tekshiruvlar: `pg_stat_replication` → `streaming | async`; replica da `pg_is_in_recovery()` → `t`; replica ga INSERT → `cannot execute INSERT in a read-only transaction`; `docker compose logs replica` da `started streaming WAL from primary`. Hali 26 yashil.

**2. Lag:** primary da psql:
```sql
SELECT replay_lag, pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS bytes_behind FROM pg_stat_replication;
CREATE TABLE lag_test (id int, note text);
INSERT INTO lag_test SELECT g, repeat('x', 100) FROM generate_series(1, 200000) g;
-- darhol, keyin pg_sleep(1) dan so'ng yana o'lchash
DROP TABLE lag_test;
```
Tinch holat, burst dan darhol keyin, 1 s keyin — 3 o'lchov + 3 burst vaqti. Xulosa: `bytes_behind` ishonchli, `replay_lag` burst dan keyin yolg'on gapiradi.

**3. Replica dan o'qish:**
- `GET /reservations/{id}` — bronni JSON da yoki 404 NotFound ("There is no reservation R101."); store dagi find-by-id dan foydalanadi.
- Replica ga ikkinchi engine: `HOTEL_REPLICA_PORT` (standart 5433).
- Javob header i `Hotel-Read-From: replica|primary` (Redis javob bergan qidiruvda yo'q).
- Kesh miss bo'lgan qidiruv va bron sahifasi replica dan o'qiladi; **hamma yozuvlar primary ga**.
- Bugni jonli ko'rsatish: replica da `SELECT pg_wal_replay_pause();` → bron (201) → `GET /reservations/R101` → **404**, `Hotel-Read-From: replica`. Keyin `pg_wal_replay_resume()`.
- Test: "a guest sees her own booking while the replica is behind" — bu qadamda yiqiladi.

**4. Read-your-writes:**
- Har yozuvdan keyin cookie: `Set-Cookie: hotel-wrote-at=<ms>; max-age=5; path=/; samesite=lax; httponly`.
- Router (`ReadYourWrites`): cookie 5 s ichida bo'lsa → o'qish **primary** dan; aks holda replica.
- Replica to'xtasa o'qishlar primary ga **fallback** qiladi.
- +3 test → 30 yashil (Python 27 + 3); `openapi.yaml` 1.4.0.

**5. Ikki tajriba:**
- Tajriba 1: `docker compose stop replica` → o'qishlar primary ga o'tadi, bronlar replica ga muhtoj emas.
- Tajriba 2: primary da `synchronous_commit = remote_apply`, so'ng replica ni to'xtatish → COMMIT `SyncRep` da osilib qoladi, `curl --max-time 10` javobsiz qoladi, bron esa saqlanadi (P11 dagi yo'qolgan javob holati; uni P11 kaliti hal qiladi). Commit narxini yozish (masalan async 1.5–2.8 ms vs remote_apply 3.0–3.7 ms). **Oxirida primary ni yana async ga qaytarish.**

**6. ADR-006:** qaysi o'qishlar biroz eskirgan bo'lishi mumkin, qaysilari mumkin emas, 5 soniyalik oyna narxi; Context, Decision, Consequences, Rejected.

**Yakun:** 30 yashil, `docker compose ps` da replica ishlayapti, primary async.
**Commit:** `P12: read replica and read-your-writes`

---

## Amaliyotlar zanjiri (qisqacha)

```
P01 baseline (talab, qoida)  →  P02 OS/jarayon  →  P03 UML + invariant
   →  P04 refaktoring (2 interfeys, 8 test, demo, race)
   →  P05 4 kontekst (qog'ozda)  →  P06 4 modul + 3 arxitektura qoidasi
   →  P07 HTTP API + PostgreSQL  →  P08 Redis kesh + /stats
   →  P09 exclusion constraint (double booking yo'q)
   →  P10 bounded queue (email fonda)  →  P11 Idempotency-Key + backoff/jitter
   →  P12 replica + read-your-writes
   (keyin: P12b ikki DB tranzaksiyasi, P15 RabbitMQ, P17 saga + transactional outbox)
```

## ADR lar ro'yxati (P12 oxirida `docs/` da 6 ta)

| ADR | Amaliyot | Mavzu |
|---|---|---|
| adr-001-modular-monolith.md | P06 | 4 modulli monolit |
| adr-002-cache-availability.md | P08 | qidiruv keshi |
| adr-003-booking-concurrency.md | P09 | exclusion constraint |
| adr-004-notification-concurrency.md | P10 | bounded queue + worker |
| adr-005-idempotent-booking.md | P11 | idempotency key |
| adr-006-read-replica.md | P12 | replica + read-your-writes |

## Mac / PyCharm uchun buyruqlar

```bash
# venv (PyCharm terminalida)
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt import-linter redis

# Docker
docker compose up -d            # ishga tushirish
docker compose down             # to'xtatish, ma'lumot saqlanadi
docker compose down -v          # ma'lumotni ham o'chirish (init.sql qayta ishlaydi)

# Tekshiruvlar
python -m unittest -v
lint-imports
python main.py --demo
python main.py --race
python main.py                  # API: http://localhost:5080

# Muhit o'zgaruvchilari (PowerShell $env: o'rniga)
export HOTEL_EMAIL_SECONDS=1
export HOTEL_QUEUE_CAPACITY=10

# curl (curl.exe o'rniga)
curl -s -w "\n%{http_code}\n" -X POST -H "Content-Type: application/json" \
     --data "@docs/requests/maya-r7.json" http://localhost:5080/reservations
```

> Eslatma: loyihada allaqachon `docs/requirements.md` (R1–R6) bor. Bu fayl uni almashtirmaydi; uni repo ildizida (`hotel-booking/requirements.md`) saqlang.
