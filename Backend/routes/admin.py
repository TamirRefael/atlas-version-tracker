from __future__ import annotations

import hmac

from flask import current_app, jsonify, request, session

from Backend.routes.blueprint import api_bp


@api_bp.post("/admin/login")
def admin_login():
    admin_password = current_app.config["ADMIN_PASSWORD"]
    if not admin_password:
        return jsonify({
            "error": "כניסת מנהל אינה זמינה: יש להגדיר ATLAS_ADMIN_PASSWORD ולהפעיל מחדש"
        }), 503
    limiter = current_app.extensions["admin_login_limiter"]
    client_key = request.remote_addr or "unknown"
    blocked_seconds = limiter.blocked_seconds(client_key)
    if blocked_seconds:
        minutes = max(1, (blocked_seconds + 59) // 60)
        return jsonify({
            "error": f"ניסיונות כניסה רבים מדי. ניתן לנסות שוב בעוד {minutes} דקות"
        }), 429
    password = str((request.get_json(silent=True) or {}).get("password", ""))
    # compare_digest on str raises TypeError for non-ASCII input, so compare
    # UTF-8 bytes — Hebrew admin passwords must work.
    if not hmac.compare_digest(
        password.encode("utf-8"), admin_password.encode("utf-8")
    ):
        blocked_seconds = limiter.record_failure(client_key)
        if blocked_seconds:
            return jsonify({
                "error": "ניסיונות כניסה רבים מדי. הכניסה נחסמה למשך 5 דקות"
            }), 429
        return jsonify({"error": "סיסמה שגויה"}), 401
    limiter.reset(client_key)
    session.clear()
    session["admin"] = True
    session.permanent = True
    return jsonify({"success": True})


@api_bp.post("/admin/logout")
def admin_logout():
    session.clear()
    return "", 204
