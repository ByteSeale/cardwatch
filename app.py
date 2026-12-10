import os
import secrets
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv
from flask import Flask, abort, redirect, request, session, url_for
from markupsafe import escape

load_dotenv()

DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET")
DISCORD_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI")
DISCORD_API = "https://discord.com/api"

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")


@app.route("/")
def home():
    user = session.get("user")
    if user:
        return f"Logged in as {escape(user['username'])}. <a href='/logout'>Log out</a>"
    return "<a href='/login'>Log in with Discord</a>"


@app.route("/login")
def login():
    state = secrets.token_urlsafe(16)
    session["oauth_state"] = state

    params = {
        "client_id": DISCORD_CLIENT_ID,
        "redirect_uri": DISCORD_REDIRECT_URI,
        "response_type": "code",
        "scope": "identify",
        "state": state,
    }
    return redirect(f"https://discord.com/oauth2/authorize?{urlencode(params)}")


@app.route("/callback")
def callback():
    if request.args.get("state") != session.pop("oauth_state", None):
        abort(400)

    code = request.args.get("code")
    if not code:
        return redirect(url_for("home"))

    token_response = requests.post(
        f"{DISCORD_API}/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": DISCORD_REDIRECT_URI,
        },
        auth=(DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET),
        timeout=10,
    )
    if token_response.status_code != 200:
        abort(400)
    access_token = token_response.json()["access_token"]

    user_response = requests.get(
        f"{DISCORD_API}/users/@me",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    if user_response.status_code != 200:
        abort(400)
    discord_user = user_response.json()

    session.clear()
    session["user"] = {
        "id": discord_user["id"],
        "username": discord_user.get("global_name") or discord_user["username"],
        "avatar": discord_user.get("avatar"),
    }
    return redirect(url_for("home"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(debug=True, port=8000)