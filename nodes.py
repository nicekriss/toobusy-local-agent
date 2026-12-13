# -*- coding: utf-8 -*-
"""컴피 노드: 한국어 한 줄 → (LM Studio LLM) → 영어 프롬프트. 앞 프롬프트를 이야기 파일에 기억해 두고 말한 칸만 고친다."""
import os
import time

from .local_agent import lmstudio, loop

GPU = ("자동", "번갈아 쓰기", "CPU·램")
SWAP_UNDER_GB = 48  # 메인PC(램 32GB) 실측: CPU에 두면 남은 램 0GB → 번갈아 쓰기가 빠르고 안전(12-11)


_MODELS = {"at": 0, "names": []}


def _models():
    """노드 목록을 열 때마다 불리므로 30초 동안은 앞 답을 쓴다(LM Studio가 꺼져 있으면 연결 실패에 2초씩 걸림)"""
    if time.time() - _MODELS["at"] > 30:
        _MODELS.update(at=time.time(), names=lmstudio.models())
    return list(_MODELS["names"])


def _ram_gb():
    try:
        import psutil
        return psutil.virtual_memory().total / 2**30
    except Exception:
        return 0


def _free_comfy_vram():
    import comfy.model_management as mm
    mm.unload_all_models()
    mm.soft_empty_cache()


def _folder():
    import folder_paths
    return os.path.join(folder_paths.get_output_directory(), "prompt_loop")


class PromptLoopTalk:
    CATEGORY = "toobusy/local agent"
    RETURN_TYPES = ("STRING", "INT", "INT", "STRING", "INT")
    RETURN_NAMES = ("prompt", "width", "height", "note", "seed")
    FUNCTION = "run"
    DESCRIPTION = ("한국어로 한 줄 적으면 내 PC의 LLM(LM Studio)이 영어 프롬프트를 써요. 그림을 보고 '목도리는 초록색으로'처럼 "
                   "이어서 적고 다시 실행하면, 앞 프롬프트에서 말한 부분만 고쳐요. 기록은 output/prompt_loop/이야기이름.json")

    @classmethod
    def INPUT_TYPES(cls):
        names = _models()
        if lmstudio.RECOMMENDED in names:
            names.remove(lmstudio.RECOMMENDED)
        names = [lmstudio.RECOMMENDED] + names
        return {"required": {
            "said": ("STRING", {"multiline": True, "default": "",
                                "placeholder": "예) 눈 오는 겨울밤, 붕어빵 노점 앞에 선 여자\n그다음엔: 목도리는 초록색으로\n비율도: 유튜브 비율로 넓게",
                                "tooltip": "그리고 싶은 것, 또는 고칠 점을 한국어로 한 줄. 바꿔 적고 실행할 때마다 이어서 고쳐요."}),
            "model": (names, {"default": lmstudio.RECOMMENDED,
                              "tooltip": "LM Studio에 받아 둔 모델. 추천은 gemma-4-12b-it. 목록이 비면 LM Studio를 켜고 R을 눌러 새로고침"}),
            "gpu": (list(GPU), {"default": GPU[0],
                                "tooltip": "번갈아 쓰기: 컴피를 잠깐 비우고 LLM을 그래픽카드에서 돌린 뒤 바로 내려요(램을 덜 씀). "
                                           "CPU·램: LLM을 램에 계속 둬요(그래픽카드는 그림만). 자동: 램 48GB 미만이면 번갈아 쓰기"}),
            "story": ("STRING", {"default": "기본", "tooltip": "이야기 이름. 이름마다 따로 기억해요."}),
            "start_over": ("BOOLEAN", {"default": False, "label_on": "새로 시작", "label_off": "이어서",
                                       "tooltip": "켜면 앞 기억을 옆 파일로 치우고 처음부터 써요. 한 번 실행한 뒤 다시 꺼 두세요."}),
            "megapixels": ("FLOAT", {"default": 1.0, "min": 0.25, "max": 25.0, "step": 0.25,
                                     "tooltip": "그림 크기(백만 화소). H3 Image는 16"}),
            "ratio": (list(loop.RATIOS), {"default": loop.AUTO_RATIO,
                                          "tooltip": "가로:세로. '말에 맞춰'로 두면 '16대9로', '쇼츠 비율로'처럼 말한 대로 바꿔요(처음은 3:4). "
                                                     "직접 고르면 그 비율이 우선이고, 비율만 바꿔 실행하면 프롬프트는 그대로 둬요."}),
        }}

    @classmethod
    def VALIDATE_INPUTS(cls, model):
        return True  # LM Studio가 꺼져 있어도 큐에는 넣고, 실행할 때 알기 쉬운 말로 알려 준다

    @classmethod
    def IS_CHANGED(cls, said="", story="", **_):
        # 입력이 같으면 컴피가 노드를 건너뛴다. "다시 뽑아줘"를 연달아 실행할 때만 다시 돌게 한다
        # 말이 다른 칸에서 선으로 들어오면 여기선 None이라 평소처럼 컴피 판단에 맡긴다
        if not isinstance(said, str) or not isinstance(story, str):
            return ""
        return time.time() if loop.Story(_folder(), story).rerolls(said) else ""

    def run(self, said, model, gpu, story, start_over, megapixels, ratio=loop.AUTO_RATIO):
        swap = gpu == GPU[1] or (gpu == GPU[0] and _ram_gb() < SWAP_UNDER_GB)

        def ask(system, user, schema):
            llm = lmstudio.LMStudio(model, swap=swap)
            if not swap:
                return llm.ask(system, user, schema)
            _free_comfy_vram()
            try:
                return llm.ask(system, user, schema)
            finally:
                llm.down()

        st = loop.Story(_folder(), story)
        if start_over:
            st.reset()
        turn, fresh = st.say(said, ask)
        w, h = loop.size(turn["state"]["orientation"], megapixels, ratio)
        note = loop.note_text(turn, len(st.data["turns"]), turn["sec"] if fresh else None)
        print(f"[toobusy-local-agent] {note.splitlines()[0]} ({'번갈아 쓰기' if swap else 'CPU·램'})")
        return (turn["prompt"], w, h, note, turn.get("seed", loop.FIRST_SEED))


NODE_CLASS_MAPPINGS = {"ToobusyPromptLoopTalk": PromptLoopTalk}
NODE_DISPLAY_NAME_MAPPINGS = {"ToobusyPromptLoopTalk": "말로 프롬프트 고치기 (LM Studio)"}
