# -*- coding: utf-8 -*-
import pathlib, sys, types, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from local_agent import lmstudio


class FakeLMS(lmstudio.LMStudio):
    """lms 명령 대신 올라온 모델 표만 바꾼다. loaded는 LM Studio 쪽 상태라 컴피를 다시 켜도 남는다."""
    loaded = {}

    def _state(self):
        return dict(self.loaded)

    def _run(self, *args, timeout=300):
        self.log.append(args[0])
        if args[0] == "load":
            self.loaded[args[args.index("--identifier") + 1]] = args[1]
        elif args[0] == "unload":
            self.loaded.pop(args[1], None)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")


class UpTest(unittest.TestCase):
    def setUp(self):
        FakeLMS.loaded = {}
        FakeLMS.log = []
        lmstudio._LOADED.clear()

    def test_same_model_is_loaded_once(self):
        FakeLMS("A").up()
        FakeLMS("A").up()
        self.assertEqual(FakeLMS.log, ["load"])

    def test_changed_model_replaces_old_one(self):
        FakeLMS("A").up()
        FakeLMS("B").up()
        self.assertEqual((FakeLMS.log, FakeLMS.loaded), (["load", "unload", "load"], {"toobusy-local-agent": "B"}))

    def test_after_comfy_restart_the_picked_model_is_used(self):
        FakeLMS("A").up()
        lmstudio._LOADED.clear()  # 컴피만 다시 켬: LM Studio에는 A가 남아 있다
        FakeLMS("B").up()
        self.assertEqual(FakeLMS.loaded, {"toobusy-local-agent": "B"})

    def test_swap_and_cpu_do_not_share_a_model(self):
        FakeLMS("A").up()
        FakeLMS("A", swap=True).up()
        self.assertEqual(FakeLMS.loaded, {"toobusy-local-agent": "A", "toobusy-local-agent-gpu": "A"})


if __name__ == "__main__":
    unittest.main()
