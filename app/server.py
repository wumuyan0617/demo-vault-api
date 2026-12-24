"""demo-vault-api: toy secret storage endpoint for training."""
from flask import Flask, jsonify, request

app = Flask(__name__)
_STORE: dict[str, str] = {}


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/vault")
def put_secret():
    name = request.json["name"]
    _STORE[name] = request.json["value"]
    return jsonify({"stored": name})


@app.get("/vault/<name>")
def get_secret(name):
    if name not in _STORE:
        return jsonify({"error": "not found"}), 404
    return jsonify({"name": name, "value": _STORE[name]})


if __name__ == "__main__":
    app.run(port=5000)
