# -*- coding: utf-8 -*-
"""예제 워크플로(UI 형식) 만들기: 말로 프롬프트 고치기 → MiniMax H3 Image(16MP, lcm 6스텝, Ostris VAE)"""
import json, pathlib, sys

NOTE = """## 말로 프롬프트 고치기

1. **said** 칸에 그리고 싶은 걸 한국어로 한 줄 적고 **Run**.
2. 그림을 보고 고칠 점을 **이어서** 적고 다시 Run. 예) `목도리는 초록색으로`, `그다음은 한 입 베어 무는 장면`
   말한 칸만 바뀌고 나머지 프롬프트는 그대로예요.
3. Run을 여러 번 누르면 대기열에 쌓여 순서대로 그려요.
4. 처음부터 하려면 **start_over**를 켜고 한 번 Run, 그다음 다시 꺼요. 이야기를 여러 개 두려면 **story** 이름을 바꿔요.

- **ratio**: 그림 비율. `말에 맞춰`면 "16대9로"처럼 말로 바꾸고, 직접 골라도 돼요
- **model**: LM Studio에 받아 둔 LLM. 추천 gemma-4-12b-it
- **gpu**: 자동·번갈아 쓰기 = 컴피를 잠깐 비우고 LLM을 그래픽카드에서 돌린 뒤 내림. CPU·램 = LM Studio에 미리 올려 둔 모델을 그대로 씀
- **이번에 바뀐 칸**에는 바뀐 곳이, 가운데 **AI가 쓴 전체 프롬프트**에는 컴피에 넘긴 영어 프롬프트 전체가 나와요. 기록은 `output/prompt_loop/이야기이름.json`
- 많이 안 변하면 `파격적으로 확 바꿔봐`처럼 적어요. 옛 설명을 버리고 새로 써요. 같은 말로 한 장 더 보려면 `다시 뽑아줘`
- 색이나 소품만 고치면 시드를 그대로 둬서 구도가 지켜지고, 자세·구도를 바꾸거나 파격적으로 바꾸면 시드도 바뀌어요
"""

N = {}   # id → node
L = []   # links


def node(i, typ, pos, size, wv, inputs=(), outputs=(), title=None):
    n = {"id": i, "type": typ, "pos": list(pos), "size": list(size), "flags": {}, "order": len(N), "mode": 0,
         "inputs": [dict(name=a, type=t, link=None, **({"widget": {"name": a}} if w else {})) for a, t, w in inputs],
         "outputs": [{"name": a, "type": t, "links": []} for a, t in outputs],
         "properties": {"Node name for S&R": typ}, "widgets_values": wv}
    if title:
        n["title"] = title
    N[i] = n


def link(a, ao, b, bi_name):
    b_inputs = N[b]["inputs"]
    bi = next(k for k, x in enumerate(b_inputs) if x["name"] == bi_name)
    lid = len(L) + 1
    typ = N[a]["outputs"][ao]["type"]
    L.append([lid, a, ao, b, bi, typ])
    N[a]["outputs"][ao]["links"].append(lid)
    b_inputs[bi]["link"] = lid


node(50, "MarkdownNote", (0, 0), (430, 560), [NOTE], title="쓰는 법")
node(100, "ToobusyPromptLoopTalk", (470, 0), (440, 455),
     ["눈 오는 겨울밤, 붕어빵 노점 앞에 선 여자", "gemma-4-12b-it", "자동", "기본", False, 16.0, "말에 맞춰"],
     outputs=[("prompt", "STRING"), ("width", "INT"), ("height", "INT"), ("note", "STRING"), ("seed", "INT")])
node(101, "PreviewAny", (470, 500), (440, 220), [], inputs=[("source", "*", False)], outputs=[("STRING", "STRING")],
     title="이번에 바뀐 칸")
node(102, "PreviewAny", (950, 470), (380, 300), [], inputs=[("source", "*", False)], outputs=[("STRING", "STRING")],
     title="AI가 쓴 전체 프롬프트")
node(1, "UNETLoader", (950, 0), (380, 110), ["minimax_h3_image_pruned_int8_convrot.safetensors", "default"],
     outputs=[("MODEL", "MODEL")])
node(2, "CLIPLoader", (950, 150), (380, 140), ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "minimax", "default"],
     outputs=[("CLIP", "CLIP")])
node(7, "VAELoader", (950, 330), (380, 90), ["ostris_h3_image_vae_fp16.safetensors"], outputs=[("VAE", "VAE")])
node(4, "MiniMaxH3ImageConditioning", (1370, 0), (360, 230), ["", 1024, 1024],
     inputs=[("clip", "CLIP", False), ("vae", "VAE", False), ("images.image_1", "IMAGE", False),
             ("prompt", "STRING", True), ("width", "INT", True), ("height", "INT", True)],
     outputs=[("positive", "CONDITIONING"), ("LATENT", "LATENT")])
node(5, "ConditioningZeroOut", (1370, 270), (360, 60), [], inputs=[("conditioning", "CONDITIONING", False)],
     outputs=[("CONDITIONING", "CONDITIONING")])
node(6, "KSampler", (1370, 370), (360, 320), [471319036, "fixed", 6, 1.0, "lcm", "simple", 1.0],
     inputs=[("model", "MODEL", False), ("positive", "CONDITIONING", False), ("negative", "CONDITIONING", False),
             ("latent_image", "LATENT", False), ("seed", "INT", True)], outputs=[("LATENT", "LATENT")])
node(8, "VAEDecode", (1770, 0), (220, 60), [], inputs=[("samples", "LATENT", False), ("vae", "VAE", False)],
     outputs=[("IMAGE", "IMAGE")])
node(9, "SaveImage", (1770, 100), (560, 650), ["prompt_loop/기본"], inputs=[("images", "IMAGE", False)])

link(100, 0, 4, "prompt"); link(100, 1, 4, "width"); link(100, 2, 4, "height"); link(100, 3, 101, "source"); link(100, 0, 102, "source"); link(100, 4, 6, "seed")
link(1, 0, 6, "model"); link(2, 0, 4, "clip"); link(4, 0, 5, "conditioning"); link(4, 0, 6, "positive")
link(5, 0, 6, "negative"); link(4, 1, 6, "latent_image"); link(6, 0, 8, "samples"); link(7, 0, 8, "vae")
link(8, 0, 9, "images")

wf = {"last_node_id": max(N), "last_link_id": len(L), "nodes": list(N.values()), "links": L, "groups": [], "config": {},
      "extra": {"ds": {"scale": 0.55, "offset": [60, 80]}}, "version": 0.4}
for out in sys.argv[1:]:
    p = pathlib.Path(out); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(wf, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print("saved", p)
