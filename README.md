# Gy.v Bázis chat

Meghívásos közösségi chat Flask és Flask-SocketIO alapon. A projekt tartalmaz közös chatszobát, privát beszélgetéseket, adminfelületet, kitiltást, előzménykezelést és képüzenetek kezelését.

## Fontos az internetes telepítés előtt

- Ez a csomag a működő alkalmazáskódot és a Render/GitHub beállításokat tartalmazza.
- **A felhasználói adatbázis és a korábbi üzenetek nincsenek ebben a ZIP-ben.** Azokat külön kell biztonságosan átköltöztetni. Ne töröld a régi gépen lévő adatbázist és a biztonsági mentéseket.
- A `render.yaml` fizetős Render csomagot és fizetős PostgreSQL adatbázist kérhet. A létrehozás előtt ellenőrizd a Render aktuális árait. Ne indítsd el a Blueprint telepítést addig, amíg az adatbázis átvitelének módját nem egyeztettük.
- A privát üzenetek lejárati ütemezője a szerver helyi időzónáját használja. Az élesítés előtt ellenőrizni kell, hogy a 23:59-es törlési szabály magyar idő szerint működjön.
- A jelenlegi kód minden hagyományos POST űrlapjára nem biztosít teljes körű CSRF-védelmet és nincs bejelentkezési sebességkorlátozás. Nyilvános élesítés előtt ezeket érdemes hozzáadni.

## GitHubra feltöltés

1. Csomagold ki ezt a ZIP-et.
2. A GitHub-repozitórium gyökerébe töltsd fel az `ezonic` mappa **tartalmát** (ne egy ZIP-fájlt tölts fel).
3. A `.venv`, `.env`, `instance` és adatbázisfájlok ne kerüljenek fel.
4. Ellenőrizd, hogy a GitHubon a gyökérben látszik az `app.py`, `requirements.txt`, `render.yaml`, valamint a `templates` és `static` mappa.

## Helyi indítás Windows alatt

```cmd
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

Másold le az `.env.example` fájlt `.env` néven, és állíts be egyedi, erős `SECRET_KEY`, `ADMIN_USERNAME` és `ADMIN_PASSWORD` értékeket. A `.env` fájlt soha ne töltsd fel GitHubra.

```cmd
python app.py
```

Nyisd meg: http://127.0.0.1:5000

## Render

A `render.yaml` Render Blueprintként használható. A telepítés szolgáltatást, PostgreSQL-adatbázist és tartós feltöltési lemezt kér. A `ADMIN_USERNAME` és `ADMIN_PASSWORD` értékeket a Render felületén kell megadni. A meglévő felhasználók és üzenetek átvitele külön feladat; egy frissen létrehozott PostgreSQL-adatbázis üresen indul.
