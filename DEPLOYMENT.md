# Telepítési jegyzetek – Gy.v Bázis chat

## Mit tartalmaz a projekt?
- Flask + Flask-SocketIO alkalmazás
- közös és privát chat
- adminisztráció és kitiltás
- képfeltöltés és képmegjelenítés
- Render Blueprint konfiguráció PostgreSQL-lel és tartós feltöltési lemezzel

## Mielőtt telepítenéd
1. Készíts külön mentést a jelenlegi működő adatbázisról.
2. Ellenőrizd a Render aktuális árait: a jelenlegi `render.yaml` Starter webszolgáltatást és Basic PostgreSQL-adatbázist állít be, ezek fizetősek lehetnek.
3. Ne indítsd el az éles telepítést, amíg a régi SQLite adatbázis PostgreSQL-be történő átvitelét nem terveztük meg és nem ellenőriztük.
4. A privát beszélgetések lejárata a szerver helyi idejét használja; a 23:59-es szabály magyar időzónáját külön ellenőrizni kell.
5. Nyilvános élesítés előtt teljes körű CSRF-védelem és bejelentkezési sebességkorlátozás szükséges.

## GitHub
A ZIP kibontása után a projektmappa tartalmát töltsd fel a repository gyökerébe. A `.env`, `.venv`, `instance` és adatbázisfájlok maradjanak helyben.

## Render Blueprint
A `render.yaml` beállítja a webszolgáltatást, PostgreSQL-adatbázist és a képfeltöltések tartós lemezét. A Render felületén add meg az `ADMIN_USERNAME` és `ADMIN_PASSWORD` titkos értékeket.

**Adatátvitel:** a jelenlegi csomag nem tartalmazza a felhasználói adatbázist. A Render PostgreSQL adatbázisa üresen indul, amíg a régi SQLite adatbázist külön át nem visszük. A régi példányt és mentéseit addig őrizd meg.
