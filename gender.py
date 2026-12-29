"""gender.py voices16.wav spans.json model.safetensors out.json: how likely each span is a woman speaking."""
import json, sys, wave
import numpy as np
import torch
from safetensors.torch import load_file
from gender_model import ECAPA_gender

audio, spans, weights, out = sys.argv[1:]
model = ECAPA_gender(1024)
model.load_state_dict(load_file(weights))
model.eval()
with wave.open(audio) as w:
    sound = torch.from_numpy(np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768)
found = []
for start, end in json.load(open(spans)):
    piece = sound[int(start * 16000):int(end * 16000)]
    if len(piece) < 8000:  # under half a second tells it nothing
        found.append(None)
        continue
    with torch.no_grad():
        found.append(float(model(piece[None]).softmax(1)[0, 1]))
with open(out, "w") as f:
    json.dump(found, f)
