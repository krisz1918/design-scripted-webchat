import os
import threading
import time
from datetime import datetime, timezone, timedelta, date
import secrets
from pathlib import Path
from PIL import Image, UnidentifiedImageError
from functools import wraps

from flask import Flask, render_template, redirect, url_for, flash, request, jsonify, abort, send_from_directory, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "local-development-only-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///ezonic.db").replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
UPLOAD_FOLDER = Path(os.environ.get("UPLOAD_FOLDER", str(Path(app.instance_path) / "uploads")))
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "A folytatáshoz jelentkezz be."
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins=[])

# Socket session tracking: sid -> user id / room; user id -> connected sids
socket_users = {}
socket_rooms = {}
socket_lock = threading.RLock()


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    is_banned = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_type = db.Column(db.String(10), nullable=False)
    room_key = db.Column(db.String(80), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    content = db.Column(db.String(2000), nullable=False, default="")
    image_path = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    author = db.relationship("User")


class UploadedImage(db.Model):
    id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class GlobalHidden(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    message_id = db.Column(db.Integer, db.ForeignKey("message.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("user_id", "message_id"),)


class DMView(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    room_key = db.Column(db.String(80), nullable=False, index=True)
    cleared_at = db.Column(db.DateTime, nullable=False)
    __table_args__ = (db.UniqueConstraint("user_id", "room_key"),)


class DMExpiry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_key = db.Column(db.String(80), unique=True, nullable=False, index=True)
    delete_after = db.Column(db.Date, nullable=True)


@login_manager.user_loader
def load_user(user_id):
    try:
        user = db.session.get(User, int(user_id))
        return user if user and not user.is_banned else None
    except (TypeError, ValueError):
        return None


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            flash("Ehhez adminisztrátori jogosultság szükséges.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


def dm_key(user_a, user_b):
    a, b = sorted((int(user_a), int(user_b)))
    return f"{a}:{b}"


def dm_participants(key):
    try:
        a, b = key.split(":", 1)
        return {int(a), int(b)}
    except (ValueError, AttributeError):
        return set()


def active_in_dm(key):
    room = f"dm:{key}"
    with socket_lock:
        return any(r == room for r in socket_rooms.values())


def active_participant_ids(key):
    room = f"dm:{key}"
    with socket_lock:
        return {socket_users[sid] for sid, r in socket_rooms.items()
                if r == room and sid in socket_users}


def check_expiry(now=None):
    now = now or datetime.now()
    today = now.date()
    with app.app_context():
        # At/after 23:59, either delete now or defer until tomorrow.
        if now.hour == 23 and now.minute >= 59:
            keys = db.session.query(Message.room_key).filter_by(room_type="dm").distinct().all()
            for (key,) in keys:
                state = DMExpiry.query.filter_by(room_key=key).first()
                if state and state.delete_after and state.delete_after <= today:
                    continue
                participants = dm_participants(key)
                active = active_participant_ids(key)
                if participants and not (participants & active):
                    Message.query.filter_by(room_type="dm", room_key=key).delete(synchronize_session=False)
                    if state:
                        db.session.delete(state)
                else:
                    if not state:
                        state = DMExpiry(room_key=key)
                        db.session.add(state)
                    state.delete_after = today + timedelta(days=1)
            db.session.commit()

        # Deferred conversations are removed on the following day once both partners leave.
        due = DMExpiry.query.filter(DMExpiry.delete_after.isnot(None), DMExpiry.delete_after <= today).all()
        for state in due:
            participants = dm_participants(state.room_key)
            active = active_participant_ids(state.room_key)
            if participants and not (participants & active):
                Message.query.filter_by(room_type="dm", room_key=state.room_key).delete(synchronize_session=False)
                db.session.delete(state)
        db.session.commit()


def expiry_worker():
    last_minute = None
    while True:
        now = datetime.now()
        marker = now.strftime("%Y-%m-%d %H:%M")
        if marker != last_minute:
            try:
                check_expiry(now)
            except Exception:
                app.logger.exception("Privát üzenetek törlésének ellenőrzése sikertelen")
            last_minute = marker
        socketio.sleep(15)


@app.context_processor
def inject_csrf_token():
    if "upload_csrf" not in session:
        session["upload_csrf"] = secrets.token_urlsafe(32)
    return {"upload_csrf_token": session["upload_csrf"]}


@app.before_request
def reject_banned_session():
    if current_user.is_authenticated and current_user.is_banned:
        logout_user()
        if request.path.startswith("/socket.io"):
            abort(401)
        flash("A fiókodat az adminisztrátor letiltotta.", "error")
        return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    users = User.query.filter(User.id != current_user.id, User.is_banned.is_(False)).order_by(User.username).all()
    return render_template("chat.html", users=users)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and user.is_banned:
            flash("Ez a fiók le van tiltva.", "error")
        elif user and user.check_password(password):
            login_user(user)
            return redirect(url_for("index"))
        else:
            flash("Hibás felhasználónév vagy jelszó.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/admin/users", methods=["GET", "POST"])
@admin_required
def admin_users():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or len(username) > 40:
            flash("A felhasználónév 1–40 karakter lehet.", "error")
        elif len(password) < 12:
            flash("A jelszó legalább 12 karakter legyen.", "error")
        elif User.query.filter_by(username=username).first():
            flash("Ez a felhasználónév már foglalt.", "error")
        else:
            user = User(username=username, is_admin=False)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash(f"Elkészült a(z) {username} felhasználó.", "success")
        return redirect(url_for("admin_users"))
    users = User.query.order_by(User.username).all()
    return render_template("admin.html", users=users)


@app.post("/admin/user/<int:user_id>/toggle-ban")
@admin_required
def toggle_ban(user_id):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    if user.id == current_user.id:
        flash("Saját magadat nem tilthatod le.", "error")
    else:
        user.is_banned = not user.is_banned
        db.session.commit()
        if user.is_banned:
            with socket_lock:
                sids = [sid for sid, uid in socket_users.items() if uid == user.id]
            for sid in sids:
                socketio.emit("force_logout", {"message": "Az adminisztrátor letiltotta a fiókodat."}, to=sid)
            flash(f"{user.username} letiltva.", "success")
        else:
            flash(f"{user.username} tiltása feloldva.", "success")
    return redirect(url_for("admin_users"))


@app.post("/admin/user/<int:user_id>/toggle-admin")
@admin_required
def toggle_admin(user_id):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    if user.id == current_user.id:
        flash("Saját adminjogodat ezen a felületen nem módosíthatod.", "error")
    elif user.is_admin and User.query.filter_by(is_admin=True, is_banned=False).count() <= 1:
        flash("Az utolsó aktív adminjog nem vonható vissza.", "error")
    else:
        user.is_admin = not user.is_admin
        db.session.commit()
        flash(f"{user.username}: adminjog {'megadva' if user.is_admin else 'visszavonva'}.", "success")
    return redirect(url_for("admin_users"))


@app.post("/admin/clear-global")
@admin_required
def clear_global():
    Message.query.filter_by(room_type="global").delete(synchronize_session=False)
    GlobalHidden.query.delete(synchronize_session=False)
    db.session.commit()
    socketio.emit("global_cleared", {}, to="global")
    flash("A teljes közös chat előzménye törölve mindenkinél.", "success")
    return redirect(url_for("admin_users"))


@app.post("/chat/clear-global")
@login_required
def clear_global_for_me():
    hidden_ids = db.session.query(GlobalHidden.message_id).filter_by(user_id=current_user.id)
    rows = Message.query.filter_by(room_type="global").filter(~Message.id.in_(hidden_ids)).all()
    for message in rows:
        db.session.add(GlobalHidden(user_id=current_user.id, message_id=message.id))
    db.session.commit()
    flash("A közös chat előzménye csak nálad ürült ki.", "success")
    return redirect(url_for("index"))


@app.post("/chat/clear-dm/<int:other_id>")
@login_required
def clear_dm_for_me(other_id):
    other = db.session.get(User, other_id)
    if not other or other.id == current_user.id:
        abort(404)
    key = dm_key(current_user.id, other.id)
    state = DMView.query.filter_by(user_id=current_user.id, room_key=key).first()
    now = datetime.now(timezone.utc)
    if state:
        state.cleared_at = now
    else:
        db.session.add(DMView(user_id=current_user.id, room_key=key, cleared_at=now))
    db.session.commit()
    flash("A privát előzmény csak nálad ürült ki.", "success")
    return redirect(url_for("index"))


@app.post("/upload-image")
@login_required
def upload_image():
    if request.headers.get("X-CSRF-Token") != session.get("upload_csrf"):
        abort(400, description="Érvénytelen biztonsági token.")
    upload = request.files.get("image")
    if not upload or not upload.filename:
        return jsonify(error="Válassz ki egy képet."), 400
    try:
        image = Image.open(upload.stream)
        image.verify()
        upload.stream.seek(0)
        image = Image.open(upload.stream)
        if image.format not in {"JPEG", "PNG", "WEBP"}:
            return jsonify(error="Csak JPG, PNG vagy WEBP kép tölthető fel."), 400
        if image.width > 5000 or image.height > 5000 or image.width * image.height > 20_000_000:
            return jsonify(error="A kép mérete legfeljebb 20 megapixel lehet."), 400
        image.load()
        image_format = image.format
        if image_format == "JPEG" and image.mode != "RGB":
            image = image.convert("RGB")
        elif image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
        image_id = secrets.token_hex(16)
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
        filename = f"{image_id}.{extension}"
        image.save(UPLOAD_FOLDER / filename, format=image_format, quality=88, optimize=True)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return jsonify(error="A feltöltött fájl nem érvényes kép."), 400
    record = UploadedImage(id=image_id, user_id=current_user.id, filename=filename)
    db.session.add(record)
    db.session.commit()
    return jsonify(image_id=image_id), 201


@app.get("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    record = UploadedImage.query.filter_by(filename=filename).first_or_404()
    # Only users who can access a conversation containing the image may view it.
    message = Message.query.filter_by(image_path=filename).first()
    if not message:
        abort(404)
    if message.room_type == "dm":
        if current_user.id not in dm_participants(message.room_key):
            abort(403)
        view = DMView.query.filter_by(user_id=current_user.id, room_key=message.room_key).first()
        if view and message.created_at <= view.cleared_at:
            abort(404)
    elif GlobalHidden.query.filter_by(user_id=current_user.id, message_id=message.id).first():
        abort(404)
    response = send_from_directory(UPLOAD_FOLDER, filename, max_age=3600)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.route("/health")
def health():
    return jsonify(status="ok")


def socket_user():
    if not current_user.is_authenticated:
        return None
    user = db.session.get(User, current_user.id)
    return user if user and not user.is_banned else None


@socketio.on("connect")
def socket_connect(auth=None):
    user = socket_user()
    if not user:
        return False
    with socket_lock:
        socket_users[request.sid] = user.id


@socketio.on("join_chat")
def join_chat(data):
    user = socket_user()
    if not user:
        emit("force_logout", {"message": "Jelentkezz be újra."}, to=request.sid)
        return
    data = data or {}
    room_type = data.get("room_type")
    if room_type == "global":
        key, room = "global", "global"
    elif room_type == "dm":
        try:
            other_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            return
        other = db.session.get(User, other_id)
        if not other or other.is_banned or other.id == user.id:
            return
        key = dm_key(user.id, other.id)
        room = f"dm:{key}"
    else:
        return

    with socket_lock:
        previous = socket_rooms.get(request.sid)
        if previous and previous != room:
            leave_room(previous)
        socket_rooms[request.sid] = room
    join_room(room)

    query = Message.query.filter_by(room_type=room_type, room_key=key)
    if room_type == "global":
        hidden = db.session.query(GlobalHidden.message_id).filter_by(user_id=user.id)
        query = query.filter(~Message.id.in_(hidden))
    else:
        view = DMView.query.filter_by(user_id=user.id, room_key=key).first()
        if view:
            cutoff = view.cleared_at.replace(tzinfo=None) if view.cleared_at.tzinfo else view.cleared_at
            query = query.filter(Message.created_at > cutoff)
    messages = query.order_by(Message.id.desc()).limit(100).all()
    history = [{"id": m.id, "username": m.author.username, "user_id": m.user_id,
                "content": m.content, "image_url": url_for("uploaded_file", filename=m.image_path) if m.image_path else None, "created_at": m.created_at.isoformat()} for m in reversed(messages)]
    emit("chat_history", {"room_type": room_type, "user_id": data.get("user_id"), "messages": history}, to=request.sid)


@socketio.on("disconnect")
def socket_disconnect():
    with socket_lock:
        socket_users.pop(request.sid, None)
        socket_rooms.pop(request.sid, None)


@socketio.on("send_message")
def send_message(data):
    user = socket_user()
    if not user:
        emit("force_logout", {"message": "A fiók nem aktív."}, to=request.sid)
        return
    data = data or {}
    content = (data.get("content") or "").strip()
    if not content or len(content) > 2000:
        emit("chat_error", {"message": "Az üzenet 1–2000 karakter lehet."}, to=request.sid)
        return
    room_type = data.get("room_type")
    if room_type == "global":
        key, room = "global", "global"
    elif room_type == "dm":
        try:
            other_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            return
        other = db.session.get(User, other_id)
        if not other or other.is_banned or other.id == user.id:
            return
        key, room = dm_key(user.id, other.id), f"dm:{dm_key(user.id, other.id)}"
    else:
        return
    message = Message(room_type=room_type, room_key=key, user_id=user.id, content=content)
    db.session.add(message)
    db.session.commit()
    payload = {"id": message.id, "username": user.username, "user_id": user.id,
               "content": message.content, "image_url": None, "created_at": message.created_at.isoformat()}
    emit("new_message", payload, to=room)


@socketio.on("send_image")
def send_image(data):
    user = socket_user()
    if not user:
        emit("force_logout", {"message": "A fiók nem aktív."}, to=request.sid)
        return
    data = data or {}
    image_id = str(data.get("image_id", ""))
    uploaded = UploadedImage.query.filter_by(id=image_id, user_id=user.id).first()
    if not uploaded:
        emit("chat_error", {"message": "A kép nem található vagy nem a te feltöltésed."})
        return
    room_type = data.get("room_type")
    if room_type == "global":
        key, room = "global", "global"
    elif room_type == "dm":
        try:
            other_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            return
        other = db.session.get(User, other_id)
        if not other or other.is_banned or other.id == user.id:
            return
        key, room = dm_key(user.id, other.id), f"dm:{dm_key(user.id, other.id)}"
    else:
        return
    message = Message(room_type=room_type, room_key=key, user_id=user.id,
                      content="", image_path=uploaded.filename)
    db.session.add(message)
    db.session.commit()
    payload = {"id": message.id, "username": user.username, "user_id": user.id,
               "content": "", "image_url": url_for("uploaded_file", filename=uploaded.filename),
               "created_at": message.created_at.isoformat()}
    emit("new_message", payload, to=room)


@socketio.on("session_check")
def session_check():
    if not socket_user():
        emit("force_logout", {"message": "A fiókodat letiltották vagy a munkameneted lejárt."}, to=request.sid)


@socketio.on("disconnect")
def cleanup_socket():
    with socket_lock:
        socket_users.pop(request.sid, None)
        socket_rooms.pop(request.sid, None)



with app.app_context():
    db.create_all()
    # Additive SQLite-compatible migration for existing user tables.
    inspector = db.inspect(db.engine)
    columns = {c["name"] for c in inspector.get_columns("user")}
    if "is_banned" not in columns:
        with db.engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE user ADD COLUMN is_banned BOOLEAN NOT NULL DEFAULT 0")
    message_columns = {c["name"] for c in inspector.get_columns("message")}
    if "image_path" not in message_columns:
        with db.engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE message ADD COLUMN image_path VARCHAR(255)")
    admin_name = os.environ.get("ADMIN_USERNAME", "").strip()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if admin_name and admin_password and not User.query.filter_by(username=admin_name).first():
        admin = User(username=admin_name, is_admin=True)
        admin.set_password(admin_password)
        db.session.add(admin)
        db.session.commit()
    # Convenience account requested for initial access; change its password after login.
    if not User.query.filter_by(username="admin").first():
        default_admin = User(username="admin", is_admin=True)
        default_admin.set_password("admin")
        db.session.add(default_admin)
        db.session.commit()

socketio.start_background_task(expiry_worker)

if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
