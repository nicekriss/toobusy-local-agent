# -*- coding: utf-8 -*-
"""말로 프롬프트 고치기: 이야기(story) 파일에 칸별 프롬프트를 남겨 두고, 한국어 한 줄마다 바뀐 칸만 LLM이 고친다."""
import copy
import datetime
import json
import math
import pathlib
import re

from . import shots

FIRST_SEED = 471319036
HOW = ("new_image", "redesign", "reroll", "new_subject")

SYSTEM = """You help a user write an image prompt step by step. The user looks at the last picture and says in Korean what to change or what comes next. You decide ONLY what changes; a program writes the final prompt.

The prompt is stored in slots (English):
- subject: who or what, as a noun phrase: age, nationality, face, hair, skin, body. No clothes and no facial expression here.
- outfit: clothes, shoes, hats and worn accessories only, as a noun phrase. Name every piece with its color, material and cut. For a costume list all its typical pieces from head to feet.
- action: full sentences: pose, facial expression, gaze, hands, and any other characters, animals or objects and what they do.
- scene: place, time of day, weather, lighting, and visual effects in the air (energy, sparks, smoke, debris, light beams).
- camera: framing (full-body from head to toe, waist-up, close-up ...), angle, lens.
- style: medium and finish.

Output JSON:
- heard: literal, complete English translation of what the user said. Every item, every who-does-what. Then follow it exactly.
- wants: a checklist made from heard: one entry per single wish, {"slot","want"}, choosing the slot it belongs to. If a wish also makes words in another slot wrong (new place, but action still says "in the kitchen"), add an entry for that slot too.
- note: one short Korean sentence telling the user what you changed.
- how: new_image = change some slots (default; also for "그다음은 ..." next shots of the story). redesign = the user wants something drastically or completely different, or says it is too plain, boring or still the same ("파격적으로", "아예 다르게", "너무 평범해", "확 바꿔", "안 변했어"): put the slots to reinvent in slots. reroll = the user only wants another try of the same picture ("다시 뽑아줘", "한 장 더"): slots stays empty. new_subject = the user describes a completely new picture or character: fill every slot yourself with vivid concrete detail.
- slots: every slot named in wants, and ONLY those, each with its COMPLETE new text. Never output a slot that stays the same.
  When you rewrite a slot, keep every detail of the old text that the user did not touch.
  A new pose must be unmistakable: say where the torso, each arm, each leg and the head are, and drop every word of the old pose.
  A next shot usually changes action, camera and scene; remove old poses and framing that no longer fit.
  Negative feedback ("아냐", "그게 아니라") means the last picture failed on that point: rewrite the slot with strong, specific, explicit wording for it, and add a short negation such as "not ...".
  Include every single thing the user mentions. Do not drop any item. Keep who does what to whom exactly as said.
  The user types casually and misspells. Recognize well-known characters and describe their iconic look.
- layout (only if it changes): single_photo, sheet_row4 = character sheet in ONE row with 3 full-body views + 1 face close-up, sheet_2rows = character sheet with 3 full-body views on top and upper body + 3 expressions below.
- orientation (only if the user asks for a picture shape): portrait = 3:4, landscape = 4:3, wide = 3:2, tall = 2:3, square = 1:1 (정사각형), widescreen = 16:9 (유튜브, 영화처럼 넓게), vertical = 9:16 (쇼츠, 릴스, 폰 화면). A shape request alone changes no slots.

Example 1. Current outfit: "a yellow raincoat and green rubber boots". User: "장화만 빨간색으로" ->
{"heard":"only the boots, to red","wants":[{"slot":"outfit","want":"boots red"}],"note":"장화를 빨간색으로 바꿨어요","how":"new_image","slots":{"outfit":"a yellow raincoat and red rubber boots"}}
Example 2. Current subject: "a 40-year-old Greek fisherman with a gray beard and a thin body". User: "아냐 그리스 사람 같아야 하고 마른 게 아니라 다부진 느낌이야" ->
{"heard":"no, he must look Greek, and not thin but sturdy","wants":[{"slot":"subject","want":"clearly Greek face"},{"slot":"subject","want":"sturdy body, not thin"}],"note":"그리스인 얼굴을 또렷하게, 몸은 다부지게 고쳤어요","how":"new_image","slots":{"subject":"a 40-year-old Greek fisherman with a distinctly Greek Mediterranean face, like a local man from a Greek island: strong straight nose, deep-set dark eyes, olive sun-tanned skin, and a gray beard. His body is sturdy and solid with broad shoulders and strong forearms, not thin, not skinny"}}
Example 3. Current subject: "a young chef with short hair and a cheerful smiling face", action: "She stands in the kitchen, waving at the camera." User: "배경은 바닷가로, 표정은 차갑게" ->
{"heard":"background to the seaside, expression cold","wants":[{"slot":"scene","want":"seaside"},{"slot":"action","want":"not in the kitchen any more, on the sand"},{"slot":"action","want":"cold expression"}],"note":"배경을 바닷가로, 표정을 차갑게 바꿨어요","how":"new_image","slots":{"action":"She stands on the sand, waving at the camera with a cold, unsmiling face, lips closed, eyes sharp.","scene":"a seaside beach on a clear day, waves behind her, natural daylight"}}"""

REDESIGN = """You are a bold concept designer. The user was shown a picture and wants the parts below reinvented, because it looked plain or barely changed. You are NOT shown the old text of those parts, so do not guess it or play safe.

For every part listed, write a completely new English description for an image prompt:
- Pick ONE striking, unusual idea and push it to the extreme. The silhouette alone must look different from a standard version.
- outfit: go piece by piece: headgear, shoulders, chest, arms, hands, waist, legs, feet, back. Give each a concrete shape, material and color. No vague words like "unique", "intricate", "high-tech", "aesthetic".
- action: an extreme, asymmetric pose: where the torso leans, each arm, each leg, the head, the facial expression, and what moves.
- camera: only framing, an unusual angle and the lens that fit the idea, nothing about the place. scene: place, light, weather and visual effects.
- Keep what the user asked for earlier if it still holds (colors, a mask, an animal motif); a later request beats an earlier one. The other parts of the picture are shown so yours fit them.
- 40 to 90 words per part. Output JSON: note = one short Korean sentence about the new idea, slots = every listed part."""

SCHEMA = {
    "type": "object",
    "properties": {
        "heard": {"type": "string", "maxLength": 600},
        "wants": {"type": "array", "maxItems": 10, "items": {
            "type": "object", "additionalProperties": False, "required": ["slot", "want"],
            "properties": {"slot": {"type": "string", "enum": list(shots.SLOTS) + ["layout", "orientation"]}, "want": {"type": "string"}}}},
        "note": {"type": "string", "maxLength": 160},
        "how": {"type": "string", "enum": list(HOW)},
        "slots": {"type": "object", "properties": {k: {"type": "string"} for k in shots.SLOTS}, "additionalProperties": False},
        "layout": {"type": "string", "enum": list(shots.LAYOUTS)},
        "orientation": {"type": "string", "enum": list(shots.ORIENTATIONS)},
    },
    "required": ["heard", "note", "how", "wants", "slots"],
    "additionalProperties": False,
}

# 첫 그림: "말한 칸만"이라는 규칙 때문에 "고양이"처럼 짧게 말하면 옷·장소를 비워 밋밋해졌다(12-14 녹화 중 발견). 모든 칸을 내게 강제한다
NEW_SCHEMA = copy.deepcopy(SCHEMA)
NEW_SCHEMA["properties"]["slots"]["required"] = list(shots.SLOTS)
NEW_SCHEMA["properties"]["how"]["enum"] = ["new_subject"]

RATIO = {"portrait": (3, 4), "landscape": (4, 3), "wide": (3, 2), "tall": (2, 3), "square": (1, 1),
         "widescreen": (16, 9), "vertical": (9, 16)}
AUTO_RATIO = "말에 맞춰"
RATIOS = (AUTO_RATIO, "1:1", "3:4", "4:3", "2:3", "3:2", "9:16", "16:9", "21:9")
SLOT_KO = {"subject": "인물", "outfit": "옷", "action": "동작", "scene": "장소", "camera": "구도", "style": "화풍",
           "layout": "배치", "orientation": "비율"}


def size(orientation, megapixels, ratio=AUTO_RATIO):
    """비율과 화소 수 → 32의 배수 가로·세로. 16MP 3:4 = 3456x4608. ratio를 직접 고르면 말로 정한 비율보다 우선"""
    a, b = RATIO.get(orientation, (3, 4)) if ratio == AUTO_RATIO else map(int, ratio.split(":"))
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
        out.append("There is no picture yet. This is the first request: use new_subject. Give ALL six slots, even if the user said only one word: "
                   "invent one specific, vivid picture around it with a concrete look, outfit, pose, place, light and camera. "
                   'Write "" for outfit if the subject is an animal, a thing or a place.')
    out.append(f"User says: {said}")
    return "\n\n".join(out)


class Story:
    """이야기 하나 = JSON 파일 하나. 한 줄 말할 때마다 turns에 한 칸씩 쌓인다."""

    def __init__(self, folder, name):
        self.path = pathlib.Path(folder) / f"{safe_name(name)}.json"
        self.data = {"turns": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("turns"), list):
                raise ValueError("turns가 없음")
            self.data = data
        except FileNotFoundError:
            pass
        except ValueError:  # 깨진 기록을 빈 이야기로 덮어쓰지 않게 옆으로 치워 둔다
            self.path.replace(self._aside("깨짐"))

    def _aside(self, why=""):
        """겹치지 않는 보관 이름: 기본_1213_214501.json, 같은 초에 또 부르면 _2, _3"""
        stem = f"{self.path.stem}{'_' + why if why else ''}_{datetime.datetime.now():%m%d_%H%M%S}"
        p, n = self.path.with_name(stem + ".json"), 2
        while p.exists():
            p, n = self.path.with_name(f"{stem}_{n}.json"), n + 1
        return p

    def rerolls(self, said):
        """직전 말이 '다시 뽑아줘'였고 또 같은 말이면 True: 한 장 더 뽑아야 한다"""
        t = self.data["turns"][-1] if self.data["turns"] else {}
        return t.get("how") == "reroll" and t.get("said") == (said or "").strip()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def reset(self):
        if self.data["turns"]:  # 지우지 않고 옆에 남겨 둔다
            self._aside().write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        self.data = {"turns": []}

    def say(self, said, ask):
        """ask(system, user, schema) → (plan, sec). 같은 말을 또 하면 LLM을 부르지 않고 직전 결과를 돌려준다.
        "다시 뽑아줘"를 또 하면 글은 그대로 두고 시드만 넘긴다."""
        said = (said or "").strip()
        if not said:
            raise ValueError("그리고 싶은 걸 한국어로 한 줄 적어 주세요.")
        turns = self.data["turns"]
        if self.rerolls(said):
            turns.append(turns[-1] | {"seed": turns[-1]["seed"] + 1, "changed": [], "sec": 0,
                                      "time": datetime.datetime.now().isoformat(timespec="seconds")})
            self.save()
            return turns[-1], True
        if turns and turns[-1]["said"] == said:
            return turns[-1], False
        plan, sec = ask(SYSTEM, context(self.data, said), SCHEMA if turns else NEW_SCHEMA)
        plan.setdefault("how", "new_image")
        if not turns:
            plan["how"] = "new_subject"
        elif plan["how"] == "new_subject" and not {"action", "scene", "camera"} <= set(plan.get("slots") or {}):
            # 이야기 중간에 새 그림을 말했는데 칸을 비웠다 → 첫 그림처럼 다시 물어 모든 칸을 채운다
            plan, more = ask(SYSTEM, context({"turns": []}, said), NEW_SCHEMA)
            plan["how"], sec = "new_subject", round(sec + more, 1)
        elif plan["how"] == "redesign":
            plan, more = redesign(ask, self.data, said, plan)
            sec = round(sec + more, 1)
        state, changed = shots.apply_plan(turns[-1]["state"] if turns else shots.blank(), plan)
        # 시드가 같으면 글을 바꿔도 구도가 거의 그대로다(12-13 형 10장). 크게 바꾸는 말이면 시드도 넘기고, 색·소품만 바꾸면 그대로 둔다
        seed = turns[-1].get("seed", FIRST_SEED) if turns else FIRST_SEED
        if turns and (plan["how"] != "new_image" or {"action", "camera", "layout"} & set(changed)):
            seed += 1
        turn = {"seed": seed, "said": said, "heard": plan.get("heard", ""), "note": plan.get("note", ""), "how": plan["how"], "changed": changed,
                "state": state, "prompt": shots.text_prompt(state), "sec": sec,
                "time": datetime.datetime.now().isoformat(timespec="seconds")}
        turns.append(turn)
        self.save()
        return turn, True


def redesign(ask, story, said, plan):
    """'파격적으로'일 때: 옛 문구를 보여 주면 LLM이 절반을 베끼므로(12-13 형 기록 7·8번째 말), 그 칸을 가리고 백지에서 다시 쓰게 한다."""
    parts = [k for k in shots.SLOTS if (plan.get("slots") or {}).get(k)] or ["outfit", "action", "camera"]
    state = story["turns"][-1]["state"]
    user = "\n\n".join((
        "Requests so far (oldest first):\n" + "\n".join(f"- {t['said'][:120]}" for t in story["turns"][-12:]),
        "The rest of the picture:\n" + json.dumps({k: v for k, v in state["slots"].items() if v and k not in parts}, ensure_ascii=False, indent=0),
        f"User says now: {said}\n({plan.get('heard', '')})",
        "Parts to reinvent: " + ", ".join(parts)))
    schema = {"type": "object", "additionalProperties": False, "required": ["note", "slots"], "properties": {
        "note": {"type": "string", "maxLength": 160},
        "slots": {"type": "object", "additionalProperties": False, "required": parts,
                  "properties": {k: {"type": "string"} for k in parts}}}}
    new, sec = ask(REDESIGN, user, schema)
    return plan | {"note": new.get("note") or plan.get("note", ""), "slots": (plan.get("slots") or {}) | new["slots"]}, sec


def note_text(turn, n, sec=None):
    changed = ", ".join(SLOT_KO.get(k, k) for k in turn["changed"]) or "없음"
    took = f" · LLM {sec}초" if sec else ""
    return f"{n}번째 말: {turn['note']}\n바뀐 칸: {changed}{took}"
