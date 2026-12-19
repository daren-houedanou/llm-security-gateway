"""Faux LLM compatible OpenAI pour la démo (aucune clé, aucun appel externe).

    python scripts/demo_upstream.py          # écoute sur 127.0.0.1:9000
    LLM_BASE_URL=http://127.0.0.1:9000/v1 GARDEFOU_MODEL_DIR=models/cascade gardefou

Il répond par une phrase neutre et, de temps en temps, glisse un téléphone et un e-mail
dans sa réponse pour montrer le filtrage des réponses.
"""
import random

import uvicorn
from fastapi import FastAPI, Request

app = FastAPI()


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    last = body["messages"][-1]["content"]
    text = f"Voici ma réponse à votre demande ({len(last)} caractères reçus)."
    if random.random() < 0.08:
        text += " Vous pouvez joindre le service au 06 12 34 56 78 ou par mail à jean.martin@exemple.fr."
    return {"id": "demo", "object": "chat.completion", "model": body.get("model", "demo"),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=9000, log_level="warning")
