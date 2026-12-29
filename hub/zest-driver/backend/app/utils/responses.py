from flask import jsonify


def success_response(data=None, message=None, status=200):
    body = {}
    if data is not None:
        body["data"] = data
    if message:
        body["message"] = message
    return jsonify(body), status


def error_response(error, message, status=400):
    return jsonify({"error": error, "message": message}), status


def paginate(query, page, per_page, max_per_page=100):
    page = max(1, int(page or 1))
    per_page = min(max(1, int(per_page or 20)), max_per_page)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return {
        "items": [item.to_dict() for item in pagination.items],
        "page": page,
        "per_page": per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    }
