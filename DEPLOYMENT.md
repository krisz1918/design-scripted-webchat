# DESIGN & SCRIPTED WEBCHAT ~A kisCIGGANY – élesítés

## Mi került bele
- Képüzenetek a közös és privát chatben (JPG, PNG, WEBP).
- 5 MB kliensoldali és 6 MB szerveroldali feltöltési korlát, képfájl-ellenőrzés és 20 MP képméretkorlát.
- Képekhez jogosultság-ellenőrzött megjelenítési útvonal.
- Új arculat a fejlécben, az oldal címében és a láblécben.
- Render Blueprint konfiguráció PostgreSQL-lel és tartós feltöltési lemezzel.

## Render telepítés
1. Töltsd fel ezt a projektet egy saját GitHub-repozitóriumba (a `.venv` mappát ne töltsd fel).
2. A Render felületén válaszd a **New → Blueprint** lehetőséget, és csatlakoztasd a repót.
3. A Render a `render.yaml` alapján létrehozza a webszolgáltatást, PostgreSQL-adatbázist és a képfeltöltések tartós lemezét. A konfiguráció Starter webszolgáltatást és Basic PostgreSQL-csomagot kér, amelyek fizetősek lehetnek; a létrehozás előtt ellenőrizd a Render aktuális árait.
4. A Render szolgáltatás Environment beállításainál add meg: `ADMIN_USERNAME` és `ADMIN_PASSWORD`. A jelszó legyen egyedi, legalább 16 karakteres.
5. Deploy után nyisd meg a szolgáltatás URL-jét, és jelentkezz be az adminfiókkal. Az adminfiók az első induláskor automatikusan létrejön.

## Fontos
- A jelenlegi csomaghoz nincs feltöltött felhasználói adatbázis; az éles PostgreSQL tiszta adatbázisként indul.
- A feltöltött képek a Render tartós lemezén maradnak újraindítások után is.
- Az alkalmazás egyetlen webpéldányra van konfigurálva, mert a privát üzenetek lejárati ütemezője a folyamaton belül fut.
- A jelenlegi alkalmazás régi POST űrlapjai nem kaptak teljes körű CSRF-védelmet. A nyilvános élesítés előtt ezt és a bejelentkezési sebességkorlátozást külön fejleszteni kell. A képfeltöltési végpont saját CSRF-token ellenőrzést használ.
- A chat Socket.IO-alapú, és a konfigurált Gunicorn gthread indítóparancsot használja.
