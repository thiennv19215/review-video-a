"""Measure projected shape from a localized object. No physical scale is inferred."""
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps


@lru_cache(maxsize=1)
def models():
    import torch
    from transformers import AutoImageProcessor, AutoModel, Sam2Model, Sam2Processor

    sam = "facebook/sam2.1-hiera-tiny"
    dino = "facebook/dinov2-small"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    return (Sam2Processor.from_pretrained(sam), Sam2Model.from_pretrained(sam).eval().to(device),
            AutoImageProcessor.from_pretrained(dino), AutoModel.from_pretrained(dino).eval().to(device))


def segment(image, rect, advanced):
    x, y, w, h = rect
    if advanced:
        import torch
        processor, model, _, _ = models()
        inputs = processor(images=image, input_boxes=[[[x, y, x+w, y+h]]],
                           return_tensors="pt").to(model.device)
        with torch.inference_mode():
            output = model(**inputs, multimask_output=False)
        masks = processor.post_process_masks(output.pred_masks.cpu(), inputs["original_sizes"].cpu())[0]
        return masks.reshape(-1, image.height, image.width)[0].numpy().astype(np.uint8)
    pixels = np.asarray(image)
    mask = np.zeros(pixels.shape[:2], np.uint8)
    cv2.grabCut(pixels, mask, rect, None, None, 3, cv2.GC_INIT_WITH_RECT)
    return mask & 1


def descriptor(image, mask, rect):
    import torch
    _, _, processor, model = models()
    x, y, w, h = rect
    clean = Image.composite(image, Image.new("RGB", image.size, "white"), Image.fromarray(mask * 255))
    inputs = processor(images=clean.crop((x, y, x+w, y+h)), return_tensors="pt").to(model.device)
    with torch.inference_mode():
        feature = model(**inputs).last_hidden_state[0, 0].float().cpu().numpy()
    return feature / max(float(np.linalg.norm(feature)), 1e-8)


def measure(path, view, advanced):
    if not view or not view.usable or len(view.box) != 4:
        return None
    top, left, bottom, right = view.box
    if not (0 < left < right < 1000 and 0 < top < bottom < 1000):
        return None
    with Image.open(path) as src:
        image = ImageOps.exif_transpose(src).convert("RGB")
    image.thumbnail((960, 960))
    x, y = int(left * image.width / 1000), int(top * image.height / 1000)
    w = int((right-left) * image.width / 1000)
    h = int((bottom-top) * image.height / 1000)
    if min(w, h) < 24:
        return None
    rect = (x, y, w, h)
    try:
        mask = segment(image, rect, advanced)
    except cv2.error:
        return None
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    bx, by, bw, bh = cv2.boundingRect(contour)
    if (cv2.contourArea(contour) < 0.15*w*h or not 0.72 <= bw/w <= 1.2
            or not 0.72 <= bh/h <= 1.2 or abs(bx-x) > w*.3 or abs(by-y) > h*.3):
        return None
    a, b = cv2.minAreaRect(contour)[1]
    if min(a, b) < 12:
        return None
    vector = descriptor(image, mask, (bx, by, bw, bh)) if advanced else None
    return image, contour, max(a, b)/min(a, b), vector


def comparison(sample, current, path, caption, alert):
    canvas = Image.new("RGB", (800, 485), "#131c2c")
    from PIL import ImageDraw
    draw = ImageDraw.Draw(canvas)
    for i, (image, contour, _, _) in enumerate((sample, current)):
        pixels = np.array(image)
        color = (255, 72, 65) if i and alert else (40, 214, 181)
        cv2.drawContours(pixels, [contour], -1, color, 3)
        preview = ImageOps.contain(Image.fromarray(pixels), (384, 420))
        canvas.paste(preview, (400*i + (400-preview.width)//2, 30+(420-preview.height)//2))
        draw.text((400*i+12, 8), "VIDEO" if i else "SKU", fill="white")
    draw.text((12, 460), caption, fill="white")
    canvas.save(path, quality=91)
