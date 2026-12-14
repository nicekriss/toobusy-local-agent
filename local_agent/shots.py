# -*- coding: utf-8 -*-
"""칸(slot) → 프롬프트 조립. LLM은 '무엇을 바꿀지'만 정하고, 문장 틀은 전부 여기서 만든다(프롬프트 루프 앱 shots.py에서 가져옴)."""
import copy
import re

SLOTS = ("subject", "outfit", "action", "scene", "camera", "style")
ORIENTATIONS = ("portrait", "landscape", "wide", "tall", "square", "widescreen", "vertical")
DEFAULT_STYLE = "Photorealistic, natural skin texture, detailed face, eyes and fabric, sharp focus"

# 시트 배치: 12B에게 배치 문장을 쓰게 하면 틀려서(12-06 실험 C6) 이름만 고르게 한다.
LAYOUTS = {
    "single_photo": {"ko": "사진 한 장", "orientation": "portrait"},
    "sheet_row4": {
        "ko": "캐릭터 시트: 전신 3 + 얼굴 1, 한 줄", "orientation": "wide",
        "panels": "the same four panels (full-body front, side, back, and the face close-up on the right)",
        "labels": '"FRONT", "SIDE", "BACK", "FACE"',
        "text": ("arranged in a single horizontal row of four tall panels from left to right: (1) full-body front view, "
                 "(2) full-body side profile view, (3) full-body back view, each showing the entire body from head to toe "
                 "large enough to fill the panel height, standing in a neutral pose, and (4) on the far right a large "
                 "head-and-shoulders close-up portrait of the face with a gentle smile looking at the camera. "
                 'Small clean labels "FRONT", "SIDE", "BACK", "FACE" under each panel')},
    "sheet_2rows": {
        "ko": "캐릭터 시트: 위 전신 3 + 아래 상반신·표정 3", "orientation": "landscape",
        "panels": "the same panels (three full-body views on top, the upper-body portrait and three expressions below)",
        "labels": '"FRONT", "SIDE", "BACK", "SMILE", "SURPRISED", "POUTING"',
        "text": ("in two rows. The top row shows three full-body views from head to toe in a neutral pose — front view, side "
                 'profile view and back view — with small clean labels "FRONT", "SIDE", "BACK" under each figure. The bottom '
                 "row shows a waist-up portrait on the left, and on the right three head-and-shoulders close-ups of clearly "
                 'different facial expressions: "SMILE" with a big bright open smile showing teeth, "SURPRISED" with wide eyes '
                 'and an open O-shaped mouth, and "POUTING" with puffed cheeks and pursed lips, each labeled underneath')},
}


def is_sheet(layout):
    return layout != "single_photo"


def _s(text):
    """문장 하나로 다듬기: 첫 글자 대문자, 끝에 마침표."""
    t = re.sub(r"\s+", " ", (text or "")).strip().rstrip(",;")
    if not t:
        return ""
    t = t[0].upper() + t[1:]
    return t if t[-1] in ".!?\"" else t + "."


def _p(text):
    """문장 중간에 끼울 구절로 다듬기: 끝 마침표 제거, 관사만 소문자로, 'wearing' 겹침 제거."""
    t = re.sub(r"\s+", " ", (text or "")).strip().rstrip(".,; ")
    t = re.sub(r"^(?:(?:she|he|they)\s+(?:is|are)\s+|(?:the\s+)?(?:subject|outfit)\s*(?:is|:)\s*)", "", t, flags=re.I)
    t = re.sub(r"^(?:(?:she|he|they)\s+)?(?:wearing|wears?|dressed in)\s+", "", t, flags=re.I)
    return re.sub(r"^(An?|The)\b", lambda m: m.group(1).lower(), t)


def _tidy(text):
    """문구를 빼낸 자리에 남은 쉼표·and를 정리한다: "fair skin, and , black hair" → "fair skin, black hair" """
    t = re.sub(r"\s+", " ", text)
    t = re.sub(r"(?:\s*,)?\s+(?:and|with)\s*(?=[,.;]|$)", "", t)
    t = re.sub(r"\s+([,.;])", r"\1", t)
    t = re.sub(r",(?:\s*,)+", ",", t)
    return re.sub(r",\s*(?=[.;]|$)", "", t).strip(" ,;")


_W = r"(?!(?:and|with)\b)[\w-]+"
_FACE = re.compile(rf"(?:,\s*(?:(?:and|with)\s+)?|\s+(?:and|with)\s+)(?:an?|his|her|their)?\s*(?:{_W},\s+)?(?:{_W}\s+){{0,3}}?"
                   r"(?:(?:facial\s+)?expression|smile|smiling face)\b(?:\s+on\s+(?:his|her|their)\s+face)?", re.I)


def drop_expression(subject):
    """표정은 동작 칸에만 둔다. 인물 칸에 남은 "a fresh, radiant facial expression" 같은 옛 표정이 새 표정을 이기는 걸 막는다(12-12 형 사용에서 확인)."""
    def cut(m):
        # "with a warm smile and blue eyes"에서 표정만 빼면 with가 같이 사라져 "a woman and blue eyes"가 된다 → 뒤에 남는 것에 with를 이어 준다
        rest = re.match(r"\s+and\s+(?:(?:is|has)\s+)?(wearing|dressed|holding|standing|sitting|looking)?", m.string[m.end():], re.I)
        if not rest or not re.match(r"[\s,]*with\b", m.group(0), re.I):
            return ""
        return ",\0" if rest.group(1) else " with\0"
    out = re.sub(r"\0\s+and\b", "", _FACE.sub(cut, subject)).replace("\0", "")
    return _tidy(out) or subject


_NONE = re.compile(r"\s*(?:none|null|n/?a|no outfit|no clothes|no clothing)\s*\.?\s*$", re.I)  # 동물·사물의 옷 칸에 LLM이 적는 "없음"


def blank():
    return {"slots": {k: "" for k in SLOTS} | {"style": DEFAULT_STYLE}, "layout": "single_photo", "orientation": "portrait"}


def apply_plan(state, plan):
    """직전 상태 + LLM이 낸 바뀐 칸 → 새 상태와 실제로 바뀐 칸 이름들. 안 나온 칸은 글자 그대로 유지."""
    new = blank() if plan.get("how") == "new_subject" else copy.deepcopy(state)
    changed = []
    for k, v in (plan.get("slots") or {}).items():
        if k in SLOTS and isinstance(v, str) and v.strip() and not _NONE.match(v) and v.strip() != state["slots"].get(k, "").strip():
            new["slots"][k] = v.strip()
            changed.append(k)
    if "action" in changed and re.search(r"expression|smil|gaze|frown|grin|pout|\bface\b|\beyes\b|\blips\b", new["slots"]["action"], re.I):
        who = drop_expression(new["slots"]["subject"])
        if who != new["slots"]["subject"]:
            new["slots"]["subject"] = who
            if "subject" not in changed:
                changed.append("subject")
    layout = plan.get("layout")
    if layout in LAYOUTS and layout != new["layout"]:
        new["layout"] = layout
        new["orientation"] = LAYOUTS[layout]["orientation"]
        changed.append("layout")
    if plan.get("orientation") in ORIENTATIONS and plan["orientation"] != new["orientation"]:
        # 시트를 세로로 세우면 칸이 찌그러지므로 시트는 가로 계열만 허용
        if not is_sheet(new["layout"]) or plan["orientation"] in ("landscape", "wide", "widescreen"):
            new["orientation"] = plan["orientation"]
            changed.append("orientation")
    return new, changed


def text_prompt(state):
    s = state["slots"]
    who = _p(s["subject"])
    wear = _p(s["outfit"])
    if is_sheet(state["layout"]):
        return "\n".join(x for x in (
            "A professional character reference sheet on a clean light gray studio background, the same consistent character "
            f"in every panel, {LAYOUTS[state['layout']]['text']}.",
            f"The character: {who}." + (f" Outfit: {wear}." if wear else ""),
            "Even soft studio lighting, consistent face, hair color, outfit and proportions across all panels, "
            f"model turnaround sheet. {_s(s['style'])}") if x)
    lead = (f"The main subject is {who}" + (f", wearing {wear}" if wear else "") + ".") if who else ""
    return " ".join(x for x in (_s(s["camera"]), lead, _s(s["action"]), _s(s["scene"]), _s(s["style"])) if x)
