# Gy.v Bázis chat

## Local start (Windows CMD)

```cmd
cd %USERPROFILE%\Desktop\gyv-bazis-chat
.venv\Scripts\activate
pip install -r requirements.txt
set SECRET_KEY=replace-with-a-long-random-secret
python app.py
```

Open http://127.0.0.1:5000

The existing SQLite database file `ezonic.db` can be copied into this folder to retain users and messages. Back it up first. The app adds the `is_banned` column to an older SQLite user table automatically.

## Important production notes
- Set a new random `SECRET_KEY` and a unique admin password in the hosting environment; never reuse credentials shared in chat.
- Configure a persistent PostgreSQL database before deploying. The default SQLite file is for local testing only.
- The private-message expiry scheduler runs inside the web process. Deploy as a single web process/worker so it does not run multiple copies.
- The app uses the server's local timezone for the 23:55/23:59 schedule. Configure the host timezone to Europe/Budapest, or change the scheduler to an explicit ZoneInfo timezone before production.
- For production, add CSRF protection and rate limiting before exposing the service publicly.

Suggested Render start command for this threading Socket.IO setup:
`gunicorn --worker-class gthread --threads 100 --timeout 120 app:app`


## Internetes telepítés
Lásd a [DEPLOYMENT.md](DEPLOYMENT.md) útmutatót és a `render.yaml` konfigurációt.
