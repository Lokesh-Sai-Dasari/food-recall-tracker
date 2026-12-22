"""A tiny webhook receiver for trying the alerts on your own machine.

    python scripts/webhook_receiver.py --secret <the secret shown when you added the webhook>

It listens on http://127.0.0.1:9000/hook, checks each message's signature and prints it.
"""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recalls.webhooks import verify  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--secret", required=True)
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            valid = verify(args.secret, body, self.headers.get("X-Recall-Signature", ""))
            recall = json.loads(body)["recall"] if valid else {}
            print(json.dumps({"signature_valid": valid, "recall_number": recall.get("recall_number"),
                              "matched": json.loads(body).get("matched") if valid else None,
                              "product": recall.get("product_description", "")[:80]}), flush=True)
            self.send_response(200 if valid else 401)  # refuse messages that are not signed correctly
            self.end_headers()

        def log_message(self, *args):
            pass

    print(f"Listening on http://127.0.0.1:{args.port}/hook", flush=True)
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
