import logging
from flask import jsonify, current_app


def register_error_handlers(app):
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({"error": "bad_request", "message": str(e.description or "Bad request")}), 400

    @app.errorhandler(401)
    def unauthorized(e):
        return jsonify({"error": "unauthorized", "message": "Authentication required"}), 401

    @app.errorhandler(403)
    def forbidden(e):
        return jsonify({"error": "forbidden", "message": "Forbidden"}), 403

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "not_found", "message": "Resource not found"}), 404

    @app.errorhandler(405)
    def method_not_allowed(e):
        return jsonify({"error": "method_not_allowed", "message": "Method not allowed"}), 405

    @app.errorhandler(429)
    def ratelimit(e):
        return jsonify({"error": "rate_limited", "message": "Too many requests"}), 429

    @app.errorhandler(500)
    def internal_error(e):
        current_app.logger.exception("Unhandled exception")
        return jsonify({"error": "internal_error", "message": "An internal server error occurred"}), 500
