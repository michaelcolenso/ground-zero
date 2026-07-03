#!/usr/bin/env python3
"""Local zero-shot detonation classifier (CLIP ViT-B/32, CPU).

Scores each frame by how strongly CLIP matches it to "nuclear detonation"
prompts versus the everyday footage in these reels (sky, ships, title cards,
diagrams, talking heads). No API, no GPU, no network after the first model
fetch. This replaces the frontier-API vision seam with a local model.
"""
import sys, json
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

MODEL = "openai/clip-vit-base-patch32"

# Prompt banks. Detonation mass = softmax probability summed over POSITIVE
# prompts; the negatives are the specific false positives we actually observed.
POSITIVE = [
    "a nuclear explosion fireball",
    "an atomic bomb mushroom cloud rising into the sky",
    "a blinding nuclear detonation flash",
    "a massive dense white column of water and spray thrown up by an underwater nuclear explosion",
]
NEGATIVE = [
    "a pale empty blue sky",
    "an aerial view of clouds from an airplane window",
    "calm ocean water meeting the horizon",
    "a title card with printed text",
    "an animated cartoon technical diagram",
    "people standing or talking in a room",
    "military ships on the sea",
    "a desert landscape with scrub",
    "a dark or black frame",
    "an old film countdown clock",
    "a smoke plume from a small fire",
]
PROMPTS = POSITIVE + NEGATIVE
NPOS = len(POSITIVE)

_model = None
_proc = None

def load():
    global _model, _proc
    if _model is None:
        _model = CLIPModel.from_pretrained(MODEL)
        _proc = CLIPProcessor.from_pretrained(MODEL)
        _model.eval()
    return _model, _proc

@torch.no_grad()
def score_batch(paths, batch_size=16):
    model, proc = load()
    out = []
    for i in range(0, len(paths), batch_size):
        chunk = paths[i:i + batch_size]
        imgs = [Image.open(p).convert("RGB") for p in chunk]
        inputs = proc(text=PROMPTS, images=imgs, return_tensors="pt", padding=True)
        logits = model(**inputs).logits_per_image          # [n_imgs, n_prompts]
        probs = logits.softmax(dim=1)
        det = probs[:, :NPOS].sum(dim=1)                   # detonation mass
        best = probs.argmax(dim=1)
        for p, d, b in zip(chunk, det.tolist(), best.tolist()):
            out.append({"path": p, "detonation_score": round(d, 4), "best_label": PROMPTS[b]})
    return out

if __name__ == "__main__":
    res = score_batch(sys.argv[1:])
    print(json.dumps(res, indent=2))
