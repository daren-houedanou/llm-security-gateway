"""Envoie du trafic de démonstration au proxy (textes du test manuel et du test synthétique).

    python scripts/demo_traffic.py --n 500

Les politiques de démonstration doivent pointer vers le faux LLM (scripts/demo_upstream.py).
"""
import argparse
import concurrent.futures as cf
import json
import random
from collections import Counter

import httpx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", default="http://127.0.0.1:8080")
    ap.add_argument("--data", default="data")
    ap.add_argument("--n", type=int, default=500)
    args = ap.parse_args()
    random.seed(7)
    rows = [json.loads(l) for l in open(f"{args.data}/test_manuel.jsonl", encoding="utf-8")]
    rows += [json.loads(l) for l in open(f"{args.data}/test.jsonl", encoding="utf-8")]
    rows = random.sample(rows, min(args.n, len(rows)))
    apps = ["assistant-rh"] * 4 + ["chatbot-public"] * 4 + ["default"] * 2

    def send(r):
        body = {"model": "demo", "user": f"user{random.randint(0, 24)}@entreprise.fr",
                "messages": [{"role": "user", "content": r["text"]}]}
        try:
            return httpx.post(f"{args.proxy}/a/{random.choice(apps)}/v1/chat/completions", json=body, timeout=60).status_code
        except httpx.HTTPError as exc:
            return type(exc).__name__

    with cf.ThreadPoolExecutor(4) as ex:
        print(Counter(ex.map(send, rows)))
    print(f"Tableau de bord : {args.proxy}/dashboard")


if __name__ == "__main__":
    main()
