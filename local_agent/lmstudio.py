# -*- coding: utf-8 -*-
"""LM Studio에 모델을 올리고 내리고, JSON 스키마로 답을 받는다. 파이썬 기본 모듈만 쓴다."""
import http.client
import json
import re
import time
import urllib.error
import urllib.request

URL = "http://127.0.0.1:1234"
RECOMMENDED = "gemma-4-12b-it"


class LLMError(RuntimeError):
    pass


def models(url=URL):
    """LM Studio에 받아 둔 대화용 모델 이름들(임베딩 빼고). 서버가 꺼져 있으면 빈 목록"""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/v1/models", timeout=3) as r:
            data = json.load(r).get("models", [])
    except (OSError, ValueError, http.client.HTTPException):
        return []
    return sorted({m["key"] for m in data if m.get("type") == "llm"})


class LMStudio:
    """swap=True: 물을 때 올리고 다 쓰면 내린다. swap=False: 사용자가 LM Studio에 올려 둔 모델을 그대로 쓰고 건드리지 않는다"""

    def __init__(self, model, swap=True, url=URL):
        self.model, self.swap, self.url, self.id = model, swap, url.rstrip("/"), None

    def _post(self, path, body, timeout):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def _loaded(self):
        """지금 올라와 있는 {이름표: 모델}. 서버가 꺼져 있으면 켜는 법을 알려 준다"""
        try:
            with urllib.request.urlopen(self.url + "/api/v1/models", timeout=10) as r:
                data = json.load(r).get("models", [])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise LLMError("LM Studio 서버가 인증을 요구해요. 개발자 메뉴의 서버 설정에서 인증을 꺼 주세요.") from e
            raise LLMError("LM Studio가 예전 버전이에요. 최신 버전으로 업데이트해 주세요.") from e
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise LLMError("LM Studio 서버가 꺼져 있어요. LM Studio를 켜고 개발자(Developer) 메뉴에서 서버를 켠 뒤 다시 실행해 주세요.") from e
        return {i["id"]: m["key"] for m in data for i in m.get("loaded_instances", [])}

    def up(self):
        loaded = self._loaded()
        if self.id in loaded:
            return
        if not self.swap:
            self.id = next((i for i, key in loaded.items() if key == self.model), None)
            if self.id is None:
                raise LLMError(f"LM Studio에 {self.model}을(를) 먼저 올려 주세요. 올려 두기 싫으면 gpu 칸을 '번갈아 쓰기'로 바꾸면 돼요.")
            return
        try:
            self.id = self._post("/api/v1/models/load", {"model": self.model, "context_length": 8192}, 600)["instance_id"]
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:300]
            if "model_not_found" in text:
                raise LLMError(f"LM Studio에 {self.model} 모델이 없어요. LM Studio에서 먼저 받아 주세요.") from e
            raise LLMError(f"LLM을 올리지 못했어요({self.model}): {text}") from e
        except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
            raise LLMError(f"LLM을 올리지 못했어요({self.model}): {e}") from e

    def down(self):
        """우리가 올린 것만 내린다"""
        if not self.swap or self.id is None:
            return
        try:
            self._post("/api/v1/models/unload", {"instance_id": self.id}, 120)
        except (OSError, ValueError, http.client.HTTPException) as e:
            print(f"[toobusy-local-agent] LLM을 내리지 못했어요: {e}")
        self.id = None

    def ask(self, system, user, schema, max_tokens=1200):
        body = {"temperature": 0.2, "max_tokens": max_tokens, "reasoning_effort": "none",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
        t0 = time.time()
        for left in (2, 1, 0):  # 다른 프로그램이 LM Studio 서버를 다시 켜면 답이 중간에 끊긴다 → 다시 묻기
            self.up()
            try:
                d = self._post("/v1/chat/completions", {"model": self.id, **body}, 1800)
                break
            except urllib.error.HTTPError as e:
                raise LLMError("LLM 오류: " + e.read().decode("utf-8", "replace")[:300]) from e
            except (OSError, ValueError, http.client.HTTPException) as e:
                if not left:
                    raise LLMError(f"LM Studio에 연결하지 못했어요: {e}") from e
                time.sleep(3)
        raw = (d["choices"][0]["message"].get("content") or "").strip()
        m = re.search(r"\{[\s\S]*\}", raw.split("</think>")[-1])
        try:
            return json.loads(m.group(0)), round(time.time() - t0, 1)
        except (AttributeError, json.JSONDecodeError) as e:
            raise LLMError("LLM 답이 중간에 끊겼어요. 다시 실행해 주세요.") from e
