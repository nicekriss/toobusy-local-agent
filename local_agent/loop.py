# -*- coding: utf-8 -*-
"""말로 프롬프트 고치기: 이야기(story) 파일에 칸별 프롬프트를 남겨 두고, 한국어 한 줄마다 바뀐 칸만 LLM이 고친다."""
import datetime
import json
import math
import pathlib
import re

from . import shots

HOW = ("new_image", "new_subject")

SYSTEM = """You help a user write an image prompt step by step. The user looks at the last picture and says in Korean what to change or what comes next. You decide ONLY what changes; a program writes the final prompt.

The prompt is stored in slots (English):
- subject: who or what, as a noun phrase: age, nationality, face, hair, skin, body. No clothes here.
- outfit: clothes, shoes, hats and worn accessories only, as a noun phrase. Name every piece with its color, material and cut. For a costume list all its typical pieces from head to feet.
- action: full sentences: pose, expression, hands, and any other characters, animals or objects and what they do.
- scene: place, time of day, weather, lighting.
- camera: framing (full-body from head to toe, waist-up, close-up ...), angle, lens.
- style: medium and finish.

Output JSON:
- heard: literal, complete English translation of what the user said. Every item, every who-does-what. Then follow it exactly.
- note: one short Korean sentence telling the user what you changed.
- how: new_image = change some slots (default; also for "그다음은 ..." next shots of the story). new_subject = the user describes a completely new picture or character: fill every slot yourself with vivid concrete detail.
- slots: ONLY the slots that change, each with its COMPLETE new text. Never output a slot that stays the same.
  When you rewrite a slot, keep every detail of the old text that the user did not touch.
  A next shot usually changes action, camera and scene; remove old poses and framing that no longer fit.
  Negative feedback ("아냐", "그게 아니라") means the last picture failed on that point: rewrite the slot with strong, specific, explicit wording for it, and add a short negation such as "not ...".
  Include every single thing the user mentions. Do not drop any item. Keep who does what to whom exactly as said.
  The user types casually and misspells. Recognize well-known characters and describe their iconic look.
- layout (only if it changes): single_photo, sheet_row4 = character sheet in ONE row with 3 full-body views + 1 face close-up, sheet_2rows = character sheet with 3 full-body views on top and upper body + 3 expressions below.
- orientation (only if it changes): portrait, landscape, wide (wider than landscape), tall.

Example 1. Current outfit: "a yellow raincoat and green rubber boots". User: "장화만 빨간색으로" ->
{"heard":"only the boots, to red","note":"장화를 빨간색으로 바꿨어요","how":"new_image","slots":{"outfit":"a yellow raincoat and red rubber boots"}}
Example 2. Current subject: "a 40-year-old Greek fisherman with a gray beard and a thin body". User: "아냐 그리스 사람 같아야 하고 마른 게 아니라 다부진 느낌이야" ->
{"heard":"no, he must look Greek, and not thin but sturdy","note":"그리스인 얼굴을 또렷하게, 몸은 다부지게 고쳤어요","how":"new_image","slots":{"subject":"a 40-year-old Greek fisherman with a distinctly Greek Mediterranean face, like a local man from a Greek island: strong straight nose, deep-set dark eyes, olive sun-tanned skin, and a gray beard. His body is sturdy and solid with broad shoulders and strong forearms, not thin, not skinny"}}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "heard": {"type": "string", "maxLength": 600},
        "note": {"type": "string", "maxLength": 160},
        "how": {"type": "string", "enum": list(HOW)},
        "slots": {"type": "object", "properties": {k: {"type": "string"} for k in shots.SLOTS}, "additionalProperties": False},
        "layout": {"type": "string", "enum": list(shots.LAYOUTS)},
        "orientation": {"type": "string", "enum": list(shots.ORIENTATIONS)},
    },
    "required": ["heard", "note", "how", "slots"],
    "additionalProperties": False,
}

RATIO = {"portrait": (3, 4), "landscape": (4, 3), "wide": (3, 2), "tall": (2, 3)}
SLOT_KO = {"subject": "인물", "outfit": "옷", "action": "동작", "scene": "장소", "camera": "구도", "style": "화풍",
           "layout": "배치", "orientation": "방향"}


def size(orientation, megapixels):
    """방향과 화소 수 → 32의 배수 가로·세로. 16MP 세로 = 3456x4608"""
    a, b = RATIO.get(orientation, (3, 4))
    w = math.sqrt(megapixels * 1e6 * a / b)
    return max(256, round(w / 32) * 32), max(256, round(w * b / a / 32) * 32)


def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", (name or "").strip()).strip(". ")[:60]
    return name or "기본"


def context(story, said):
    out = []
    turns = story["turns"]
    if turns:
        out.append("Earlier requests (oldest first):\n" + "\n".join(f"- {t['said'][:80]}" for t in turns[-12:]))
        st = turns[-1]["state"]
        out.append(f"CURRENT prompt (layout={st['layout']}, orientation={st['orientation']}). Slots:\n"
                   + json.dumps({k: v for k, v in st["slots"].items() if v}, ensure_ascii=False, indent=0))
    else:
        out.append("There is no picture yet. This is the first request: use new_subject.")
    out.append(f"User says: {said}")
    return "\n\n".join(out)


class Story:
    """이야기 하나 = JSON 파일 하나. 한 줄 말할 때마다 turns에 한 칸씩 쌓인다."""

    def __init__(self, folder, name):
        self.path = pathlib.Path(folder) / f"{safe_name(name)}.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {"turns": []}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def reset(self):
        if self.data["turns"]:  # 지우지 않고 옆에 남겨 둔다
            stamp = datetime.datetime.now().strftime("%m%d_%H%M%S")
            self.path.with_name(f"{self.path.stem}_{stamp}.json").write_text(
                json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        self.data = {"turns": []}

    def say(self, said, ask):
        """ask(system, user, schema) → (plan, sec). 같은 말을 또 하면 LLM을 부르지 않고 직전 결과를 돌려준다."""
        said = (said or "").strip()
        if not said:
            raise ValueError("그리고 싶은 걸 한국어로 한 줄 적어 주세요.")
        turns = self.data["turns"]
        if turns and turns[-1]["said"] == said:
            return turns[-1], False
        plan, sec = ask(SYSTEM, context(self.data, said), SCHEMA)
        if not turns:
            plan["how"] = "new_subject"
        state, changed = shots.apply_plan(turns[-1]["state"] if turns else shots.blank(), plan)
        turn = {"said": said, "heard": plan.get("heard", ""), "note": plan.get("note", ""), "changed": changed,
                "state": state, "prompt": shots.text_prompt(state), "sec": sec,
                "time": datetime.datetime.now().isoformat(timespec="seconds")}
        turns.append(turn)
        self.save()
        return turn, True


def note_text(turn, n, sec=None):
    changed = ", ".join(SLOT_KO.get(k, k) for k in turn["changed"]) or "없음"
    took = f" · LLM {sec}초" if sec else ""
    return f"{n}번째 말: {turn['note']}\n바뀐 칸: {changed}{took}"
