# -*- coding: utf-8 -*-
"""LM Studio에 모델을 올리고 내리고, JSON 스키마로 답을 받는다. 파이썬 기본 모듈만 쓴다."""
import http.client
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request

URL = "http://127.0.0.1:1234"
RECOMMENDED = "gemma-4-12b-it"


_LOADED = {}  # 우리 이름 → 이 컴피가 올린 모델(바꿨는지 알려고)


class LLMError(RuntimeError):
    pass


def models(url=URL):
    """LM Studio에 받아 둔 대화용 모델 이름들(임베딩·우리가 올린 이름 빼고). 서버가 꺼져 있으면 빈 목록"""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/v0/models", timeout=3) as r:
            data = json.load(r).get("data", [])
    except (OSError, ValueError, http.client.HTTPException):
        return []
    return sorted({m["id"] for m in data if m.get("type") in ("llm", "vlm") and m.get("quantization")
                   and not m["id"].startswith(LMStudio.ID)})


class LMStudio:
    ID = "toobusy-local-agent"

    def __init__(self, model, swap=False, url=URL, ttl=3600):
        # 번갈아 쓰기는 그래픽카드에 올렸다 바로 내린다. CPU에 올려 둔 것과 섞이지 않게 이름을 따로 쓴다
        self.ID = LMStudio.ID + ("-gpu" if swap else "")
        self.model, self.swap, self.url, self.ttl = model, swap, url.rstrip("/"), ttl
        self.lms = shutil.which("lms") or os.path.join(os.path.expanduser("~"), ".lmstudio", "bin",
                                                       "lms.exe" if os.name == "nt" else "lms")

    def _run(self, *args, timeout=300):
        if not os.path.isfile(self.lms):
            raise LLMError("LM Studio를 찾지 못했어요. LM Studio를 설치하고 한 번 실행해 주세요.")
        return subprocess.run([self.lms, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _state(self):
        """None = 서버 꺼짐, 아니면 {우리 이름: 올라온 모델 경로}"""
        try:
            with urllib.request.urlopen(self.url + "/api/v0/models", timeout=10) as r:
                data = json.load(r).get("data", [])
        except (OSError, ValueError, http.client.HTTPException):
            return None
        return {m["id"]: m for m in data if m.get("state") == "loaded"}

    def up(self):
        state = self._state()
        if state is None:  # 켜져 있을 때 부르면 서버가 다시 켜지면서 다른 프로그램의 요청이 끊긴다(12-07 확인)
            self._run("server", "start", timeout=120)
            state = self._state() or {}
        if self.ID in state:
            if _LOADED.get(self.ID) == self.model:
                return
            self.down()  # 노드에서 모델을 바꿨거나, 컴피를 다시 켜서 무엇이 올라와 있는지 모르면 내리고 다시 올린다
        r = self._run("load", self.model, "-y", "--gpu", "max" if self.swap else "off", "-c", "8192",
                      "--ttl", str(self.ttl), "--identifier", self.ID)
        if r.returncode:
            raise LLMError(f"LLM을 올리지 못했어요({self.model}): {(r.stderr or r.stdout).strip()[-300:]}")
        _LOADED[self.ID] = self.model

    def down(self):
        _LOADED.pop(self.ID, None)
        self._run("unload", self.ID, timeout=120)

    def ask(self, system, user, schema, max_tokens=1200):
        body = {"model": self.ID, "temperature": 0.2, "max_tokens": max_tokens, "reasoning_effort": "none",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        t0 = time.time()
        for left in (2, 1, 0):  # 다른 프로그램이 LM Studio 서버를 다시 켜면 답이 중간에 끊긴다 → 다시 묻기
            self.up()
            try:
                with urllib.request.urlopen(req, timeout=1800) as r:
                    d = json.load(r)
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
