"""CPU YOLOX-S / COCO. No embeddings or persistent identities."""

from functools import lru_cache

import numpy as np
from PIL import Image

LABELS = (
    "Person Fahrrad Auto Motorrad Flugzeug Bus Zug LKW Boot Ampel Hydrant Stoppschild Parkuhr Bank "
    "Vogel Katze Hund Pferd Schaf Kuh Elefant Bär Zebra Giraffe Rucksack Regenschirm Handtasche "
    "Krawatte Koffer Frisbee Ski Snowboard Ball Drachen Baseballschläger Baseballhandschuh Skateboard "
    "Surfbrett Tennisschläger Flasche Weinglas Tasse Gabel Messer Löffel Schüssel Banane Apfel Sandwich "
    "Orange Brokkoli Karotte Hotdog Pizza Donut Kuchen Stuhl Sofa Topfpflanze Bett Esstisch Toilette "
    "Fernseher Laptop Maus Fernbedienung Tastatur Handy Mikrowelle Ofen Toaster Spüle Kühlschrank Buch "
    "Uhr Vase Schere Teddybär Haartrockner Zahnbürste"
).split()


@lru_cache(maxsize=1)
def model():
    import onnxruntime as rt

    options = rt.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return rt.InferenceSession("/opt/yolox.onnx", sess_options=options, providers=["CPUExecutionProvider"])


def grid():
    for stride in (8, 16, 32):
        for y in range(640 // stride):
            for x in range(640 // stride):
                yield x, y, stride


ANCHORS = np.asarray(list(grid()), dtype=np.float32)


def overlap(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = sum((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return w * h / max(area - w * h, 1e-8)


def decode(prediction):
    if prediction.shape != (8400, 85):
        raise ValueError()
    matches = []
    confidence = prediction[:, 4] * prediction[:, 5:].max(axis=1)
    for i in confidence.argsort()[::-1][:160]:
        score = float(confidence[i])
        if score < 0.5:
            break
        row = prediction[i]
        if not np.isfinite(row).all():
            continue
        x, y, stride = ANCHORS[i]
        cx, cy = (x + row[0]) * stride, (y + row[1]) * stride
        w, h = np.exp(np.clip(row[2:4], -10, 10)) * stride / 2
        box = (
            np.clip([(cx - w) / 640, (cy - h) / 360, (cx + w) / 640, (cy + h) / 360], 0, 1).round(4).tolist()
        )
        label = LABELS[int(np.argmax(row[5:]))]
        if box[2] - box[0] < 0.01 or box[3] - box[1] < 0.01:
            continue
        if any(m["label"] == label and overlap(box, m["box"]) > 0.45 for m in matches):
            continue
        matches.append(dict(label=label, box=box, score=round(score, 2)))
        if len(matches) == 20:
            break
    return matches


def infer(rgb):
    session = model()
    image = Image.frombytes("RGB", (800, 450), rgb).resize((640, 360), Image.Resampling.BILINEAR)
    padded = np.full((640, 640, 3), 114, dtype=np.float32)
    padded[:360] = np.asarray(image)
    result = session.run(None, {session.get_inputs()[0].name: padded.transpose(2, 0, 1)[None]})
    return decode(result[0][0])


class Tracker:
    def __init__(self):
        self.last = []
        self.serial = 0

    def track(self, boxes):
        previous = list(self.last)
        for obj in boxes:
            choices = [
                (overlap(obj["box"], p["box"]), i)
                for i, p in enumerate(previous)
                if obj["label"] == p["label"]
            ]
            match, idx = max(choices, default=(0, 0))
            if match > 0.2:
                old = previous.pop(idx)
                obj.update(id=old["id"], hits=old["hits"] + 1)
            else:
                self.serial += 1
                obj.update(id=self.serial, hits=1)
        self.last = boxes
        return boxes
