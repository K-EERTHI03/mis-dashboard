"""
Login for the dashboard.

Passwords are never stored. We store a *salted hash*:
    pbkdf2_sha256$<iterations>$<salt in hex>$<hash in hex>
- salt: 16 random bytes, different for every password, so two people with
  the same password get different hashes;
- PBKDF2 runs SHA-256 many times (ITERATIONS), which makes guessing slow.
To check a password we hash it again with the same salt and compare with
hmac.compare_digest (takes the same time whether the first or the last
character differs, so timing gives nothing away).

The account comes from two environment variables:
    MIS_DASHBOARD_USER, MIS_DASHBOARD_PASSWORD_HASH
If they are not set, one demo account is used (see the README).
Make a hash for a new password with:  python tools/make_password_hash.py
"""

import hashlib
import hmac
import os
import secrets
import time

import streamlit as st

import components          # the HTML pieces of the login page

ITERATIONS = 600_000          # OWASP's 2023 advice for PBKDF2-SHA256
MAX_ATTEMPTS = 5              # wrong tries before the user has to wait
LOCK_SECONDS = 30

# The demo account, so reviewers can log in straight away.
# User "reviewer", password "Zenalyst@2026" (only its hash is stored here).
DEMO_USER = "reviewer"
DEMO_PASSWORD_HASH = (
    "pbkdf2_sha256$600000$a08b02429b8671b8cf6af98b808e0ff7$"
    "58de77b26da5069bc322e40ee2734ec224a6b14ac38a24ba114f5404722d9111"
)


# ------------------------------------------------------------ hashing

def hash_password(password, salt=None, iterations=ITERATIONS):
    """Return 'pbkdf2_sha256$iterations$salt$hash' for this password."""
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt.hex(), digest.hex())


def verify_password(password, stored_hash):
    """True if the password gives the stored hash. False for a broken hash."""
    try:
        method, iterations, salt_hex, hash_hex = stored_hash.split("$")
        if method != "pbkdf2_sha256":
            return False
        again = hash_password(password, bytes.fromhex(salt_hex), int(iterations))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(again.split("$")[3], hash_hex)


def account():
    """(username, password hash, is_demo) from the environment, else the demo."""
    user = os.environ.get("MIS_DASHBOARD_USER")
    password_hash = os.environ.get("MIS_DASHBOARD_PASSWORD_HASH")
    if user and password_hash:
        return user, password_hash, False
    return DEMO_USER, DEMO_PASSWORD_HASH, True


def check_credentials(username, password):
    expected_user, expected_hash, _ = account()
    user_ok = hmac.compare_digest(username.encode("utf-8"), expected_user.encode("utf-8"))
    password_ok = verify_password(password, expected_hash)   # always checked, same timing
    return user_ok and password_ok


# ------------------------------------------------------------ login attempts

def try_login(state, username, password, now=None):
    """
    One sign-in attempt. `state` is st.session_state (any dict works, which
    makes it easy to test). Returns (success, message to show).
    After MAX_ATTEMPTS wrong tries the user must wait LOCK_SECONDS.
    """
    now = time.time() if now is None else now
    locked_until = state.get("locked_until", 0)
    if now < locked_until:
        return False, "Too many wrong attempts. Try again in %d seconds." % (int(locked_until - now) + 1)

    if check_credentials(username, password):
        state["user"] = username
        state["failed_attempts"] = 0
        return True, ""

    failed = state.get("failed_attempts", 0) + 1
    if failed >= MAX_ATTEMPTS:
        state["failed_attempts"] = 0
        state["locked_until"] = now + LOCK_SECONDS
        return False, "Too many wrong attempts. Please wait %d seconds." % LOCK_SECONDS
    state["failed_attempts"] = failed
    return False, "Wrong username or password. %d attempt(s) left." % (MAX_ATTEMPTS - failed)


def logged_in_user():
    return st.session_state.get("user")


def logout():
    st.session_state.pop("user", None)


# ------------------------------------------------------------ the login page

def show_login_page():
    """Split screen: the brand panel on the left, the sign-in card on the right."""
    hero, form_side = st.columns([55, 45])
    with hero, st.container(key="login_hero"):
        components.login_hero()
    with form_side, st.container(key="login_card"):
        components.login_heading()
        alert = st.empty()                # the error message goes here, above the fields
        with st.form("login", border=False):
            username = st.text_input("Username", placeholder="Enter your username")
            password = st.text_input("Password", type="password", placeholder="Enter your password")
            submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
        if submitted:
            success, message = try_login(st.session_state, username.strip(), password)
            if success:
                st.rerun()                # draw the dashboard
            with alert.container():
                components.error_alert(message)
        if account()[2]:
            components.demo_box()
