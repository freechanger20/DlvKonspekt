"""Подготовка фото: поворот, вырезание листа, выравнивание, освещение."""
import cv2
import numpy as np
from PIL import Image, ImageOps

PAGE_W = 2480


def load(path):
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def _order(q):
    q = q.reshape(4, 2).astype(np.float32)
    s, d = q.sum(1), np.diff(q, axis=1).ravel()
    return np.array([q[s.argmin()], q[d.argmin()], q[s.argmax()], q[d.argmax()]], np.float32)


def crop_page(img):
    """Если лист виден целиком на фоне стола, вырезает его и убирает перспективу."""
    h, w = img.shape[:2]
    k = 800 / max(h, w)
    small = cv2.GaussianBlur(cv2.resize(img, None, fx=k, fy=k), (7, 7), 0)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    masks = [cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
             cv2.dilate(cv2.Canny(gray, 40, 120), np.ones((3, 3), np.uint8))]
    masks[0] = cv2.morphologyEx(masks[0], cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    total = gray.size
    for m in masks:
        cs = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        for c in sorted(cs, key=cv2.contourArea, reverse=True)[:3]:
            hull = cv2.convexHull(c)
            a = cv2.contourArea(hull)
            if not 0.35 * total < a < 0.97 * total:
                continue
            q = cv2.approxPolyDP(hull, 0.03 * cv2.arcLength(hull, True), True)
            if len(q) != 4 or cv2.contourArea(q) < 0.9 * a:
                continue
            q = _order(q) / k
            W = int(max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3])))
            H = int(max(np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1])))
            if min(W, H) < 300:
                continue
            dst = np.array([[0, 0], [W, 0], [W, H], [0, H]], np.float32)
            return cv2.warpPerspective(img, cv2.getPerspectiveTransform(q, dst), (W, H),
                                       flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    return img


def flatten(gray):
    """Убирает тени: делит на размытый фон."""
    h, w = gray.shape
    k = 400 / max(h, w)
    s = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    bg = cv2.medianBlur(cv2.dilate(s, np.ones((9, 9), np.uint8)), 21)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR)
    out = cv2.divide(gray, bg, scale=255)
    lo = float(np.percentile(out[::4, ::4], 1))
    lut = np.clip((np.arange(256) - lo) * 255.0 / max(235 - lo, 40), 0, 255).astype(np.uint8)
    return cv2.LUT(out, lut)


def deskew(gray):
    h, w = gray.shape
    k = 700 / max(h, w)
    ink = cv2.resize(255 - gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ink = cv2.threshold(ink, 60, 255, cv2.THRESH_BINARY)[1]
    sh, sw = ink.shape

    def score(a):
        m = cv2.getRotationMatrix2D((sw / 2, sh / 2), a, 1)
        p = cv2.reduce(cv2.warpAffine(ink, m, (sw, sh)), 1, cv2.REDUCE_SUM, dtype=cv2.CV_32F).ravel()
        return float(((p[1:] - p[:-1]) ** 2).sum())

    best = max(np.arange(-8, 8.1, 1.0), key=score)
    best = max(np.arange(best - 1, best + 1.01, 0.1), key=score)
    if abs(best) < 0.1:
        return gray
    m = cv2.getRotationMatrix2D((w / 2, h / 2), float(best), 1)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)


def prepare(path, rotate=None):
    """-> серое чистое изображение шириной PAGE_W. rotate(gray) возвращает угол 0/90/180/270."""
    img = crop_page(load(path))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if rotate:
        turn = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180,
                270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(rotate(flatten(gray)))
        if turn is not None:
            gray = cv2.rotate(gray, turn)
    h, w = gray.shape
    k = PAGE_W / w if h >= w else PAGE_W * 1.35 / w
    gray = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    return deskew(flatten(gray))


def find_tables(gray):
    """Таблицы с рамками -> [(x0,y0,x1,y1,[(r0,r1,c0,c1,box)...])]. Понимает объединённые ячейки."""
    H, W = gray.shape
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    r = lambda a, b: cv2.getStructuringElement(cv2.MORPH_RECT, (a, b))
    hl = cv2.morphologyEx(cv2.dilate(ink, r(1, 5)), cv2.MORPH_OPEN, r(90, 1))
    vl = cv2.morphologyEx(cv2.dilate(ink, r(5, 1)), cv2.MORPH_OPEN, r(1, 58))
    hl = cv2.morphologyEx(hl, cv2.MORPH_CLOSE, r(61, 1))
    vl = cv2.morphologyEx(vl, cv2.MORPH_CLOSE, r(1, 61))
    grid = cv2.dilate(hl | vl, r(5, 5))
    out = []
    for c in cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        if w < 0.15 * W or h < 60 or (w > 0.98 * W and h > 0.98 * H):
            continue
        sub = cv2.copyMakeBorder(grid[y:y + h, x:x + w], 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        n, _, st, _ = cv2.connectedComponentsWithStats(cv2.bitwise_not(sub), connectivity=4)
        boxes = []
        for i in range(1, n):
            a, b, cw, ch, area = st[i]
            if a == 0 or b == 0 or a + cw >= w + 2 or b + ch >= h + 2:
                continue
            if cw < 30 or ch < 28 or area < 0.6 * cw * ch:
                continue
            boxes.append((x + a - 1, y + b - 1, x + a - 1 + cw, y + b - 1 + ch))
        if len(boxes) < 3 or sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) < 0.6 * w * h:
            continue
        xs = _edges([b[0] for b in boxes] + [b[2] for b in boxes])
        ys = _edges([b[1] for b in boxes] + [b[3] for b in boxes])
        near = lambda v, e: min(range(len(e)), key=lambda i: abs(e[i] - v))
        cells = []
        for b in boxes:
            c0, c1, r0, r1 = near(b[0], xs), near(b[2], xs), near(b[1], ys), near(b[3], ys)
            if c1 > c0 and r1 > r0:
                cells.append((r0, r1, c0, c1, b))
        if len(xs) > 2 or len(ys) > 2:
            out.append((x, y, x + w, y + h, cells))
    return sorted(out, key=lambda t: t[1])


def _edges(v, tol=24):
    groups = []
    for x in sorted(v):
        if groups and x - groups[-1][-1] <= tol:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [sum(g) / len(g) for g in groups]
