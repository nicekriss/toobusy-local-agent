# toobusy-local-agent

*ComfyUI node: describe a picture in Korean, and a local LLM in LM Studio writes the English prompt and edits only what you ask to change. No cloud services.*

너무바쁜베짱이 **로컬 에이전트 시리즈**의 ComfyUI 노드 모음이에요. 내 PC의 LLM(LM Studio)과 ComfyUI를 한 캔버스에서 이어요. 인터넷 AI 서비스는 쓰지 않아요.

## 노드

### 말로 프롬프트 고치기 (LM Studio)

긴 영어 프롬프트에서 고칠 곳을 찾느라 흐름이 끊길 때, 떠오른 것만 한글로 적어 보세요.
첫 줄을 적으면 LLM이 옷·장소·구도까지 채워 영어 프롬프트를 써요. 이어서 "목도리는 초록색으로"라고 하면 **말한 부분만** 고치고, 이미지 모델이 그 프롬프트로 다음 그림을 새로 그려요.
예제에서 **AI가 쓴 전체 프롬프트**와 **이번에 바뀐 칸**을 나란히 확인할 수 있어요.

| 입력 | 뜻 |
|---|---|
| said | 그리고 싶은 것, 또는 고칠 점 한 줄 |
| model | LM Studio에 받아 둔 모델. 추천은 `gemma-4-12b-it`. 다른 모델은 프롬프트 쓰는 솜씨가 다를 수 있어요 |
| gpu | **자동·번갈아 쓰기**: 컴피를 잠깐 비우고 LLM을 그래픽카드에서 돌린 뒤 바로 내려요. **CPU·램**: LM Studio에 미리 올려 둔 모델을 그대로 써요(LM Studio에서 GPU 오프로드를 0으로 해서 올려 두면 램에서 돌아요). |
| story | 이야기 이름. 이름마다 따로 기억해요 |
| start_over | 켜면 앞 기억을 옆 파일로 치우고 처음부터 써요 |
| megapixels | 그림 크기(백만 화소). MiniMax H3 Image는 16 |
| ratio | 가로:세로 비율. **말에 맞춰**로 두면 "16대9로", "쇼츠 비율로"처럼 말한 대로 바꿔요(처음은 3:4). 1:1부터 21:9까지 직접 골라도 돼요 |

| 출력 | 뜻 |
|---|---|
| prompt | 영어 프롬프트. 그림 모델의 프롬프트 칸에 꽂아요 |
| width, height | 크기. 그림 모델의 크기 칸에 꽂아요 |
| note | 이번에 무엇을 바꿨는지(한국어). `Preview as Text` 노드로 보면 편해요 |
| seed | 그림 시드. KSampler의 seed에 꽂아요. 작은 수정은 그대로 둬서 구도를 지키고, 자세·구도를 바꾸거나 "파격적으로", "다시 뽑아줘"라고 하면 바뀌어요 |

- 프롬프트는 인물·옷·동작·장소·구도·화풍 칸으로 나눠 기억해요. 말하지 않은 칸은 글자 그대로 둬서 장면이 엉뚱하게 바뀌지 않아요.
- Run을 여러 번 누르면 컴피 대기열에 쌓여 순서대로 돌아요. 그리는 동안 다음 말을 미리 걸어 둘 수 있어요.
- 기록은 `ComfyUI/output/prompt_loop/이야기이름.json`에 남아요.
- 같은 말로 다시 실행하면 LLM을 다시 부르지 않고 직전 프롬프트를 그대로 써요.
- **크게 바꾸고 싶으면** "아예 다르게", "파격적으로"라고 적어요. 옛 설명을 가리고 새로 쓰고 시드도 바꿔요. LLM을 한 번 더 불러서 조금 더 걸려요.
- **같은 그림을 한 장 더 보고 싶으면** "다시 뽑아줘"라고 적어요. 이어서 또 실행하면 시드만 바꿔 계속 새로 뽑아요.

#### 번갈아 쓰기 실측 (MiniMax H3 Image 16MP 한 바퀴)

| PC | CPU·램 | 번갈아 쓰기 |
|---|---|---|
| RTX 3090 24GB · 램 64GB | 116~133초 | 92~105초 |
| RTX 4070 Ti SUPER 16GB · 램 32GB | 141~157초 (LLM 쓸 때 남은 램 0GB) | 116~117초 |

## 설치

1. ComfyUI Manager에서 `toobusy-local-agent`를 검색해 설치하거나, `custom_nodes` 폴더에 이 저장소를 받아요. 따로 깔 파이썬 꾸러미는 없어요.
2. [LM Studio](https://lmstudio.ai)를 설치하고 LLM을 하나 받아 둬요(추천 `gemma-4-12b-it`). LM Studio의 개발자(Developer) 메뉴에서 서버를 켜 두면 돼요. 모델을 올리고 내리는 건 노드가 알아서 해요.
3. ComfyUI를 다시 켜고 `example_workflows`의 워크플로를 열어요.

#### LM Studio 연결

ComfyUI가 실행되는 PC의 `127.0.0.1:1234`에 직접 연결해요. 노드 목록을 열 때 모델 목록을 확인하고, 실행할 때 프롬프트 작성에 필요한 지시와 이야기 내용을 보내요. 번갈아 쓰기에서는 모델을 올리고 내리는 요청도 보내요. 워크플로에서 목적지를 바꿀 수 없고 시스템 프록시나 HTTP 리다이렉트를 따르지 않아요.

The node connects directly to LM Studio on the ComfyUI host at `127.0.0.1:1234`. It lists models, optionally loads and unloads a model, and sends prompt instructions and story context to the local chat endpoint. No workflow-supplied URLs, system proxies or HTTP redirects are used.

예제 워크플로(MiniMax H3 Image)에 쓰는 모델이에요. 주소를 누르면 바로 받아져요. 모델마다 라이선스가 따로 있으니 쓰기 전에 확인해 주세요.

| 넣을 폴더 | 파일 |
|---|---|
| `models/diffusion_models` | [minimax_h3_image_pruned_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3-Image/resolve/main/diffusion_models/minimax_h3_image_pruned_int8_convrot.safetensors) |
| `models/text_encoders` | [qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors) |
| `models/vae` | [ostris_h3_image_vae_fp16.safetensors](https://huggingface.co/ostris/ostris_h3_image_vae/resolve/main/ostris_h3_image_vae_fp16.safetensors) |

다른 그림 모델도 프롬프트·크기·시드 칸에 선만 꽂으면 쓸 수 있어요.

## 라이선스

MIT
