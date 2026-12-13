# -*- coding: utf-8 -*-
import pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from local_agent import loop, shots


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.calls = []

    def fake(self, plans):
        def ask(system, user, schema):
            self.calls.append(user)
            return plans.pop(0), 1.5
        return ask

    def test_first_line_fills_then_only_changed_slot(self):
        st = loop.Story(self.dir, "겨울")
        ask = self.fake([
            {"heard": "", "note": "새로 그려요", "how": "new_image", "slots": {
                "subject": "a young Korean woman", "outfit": "a red scarf and a white coat", "scene": "snowy night street"}},
            {"heard": "", "note": "목도리를 초록색으로", "how": "new_image", "slots": {"outfit": "a green scarf and a white coat"}},
        ])
        t1, fresh = st.say("눈 오는 밤 여자", ask)
        self.assertTrue(fresh)
        self.assertEqual(set(t1["changed"]), {"subject", "outfit", "scene"})
        t2, _ = st.say("목도리는 초록색으로", ask)
        self.assertEqual(t2["changed"], ["outfit"])
        self.assertIn("green scarf", t2["prompt"])
        self.assertIn("snowy night street", t2["prompt"].lower())
        self.assertIn("a red scarf", self.calls[1])  # 둘째 질문엔 앞 칸이 들어간다
        again = loop.Story(self.dir, "겨울")  # 파일에서 다시 읽힌다
        self.assertEqual(len(again.data["turns"]), 2)

    def test_same_line_does_not_call_llm_again(self):
        st = loop.Story(self.dir, "a")
        ask = self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": "a cat"}}])
        st.say("고양이", ask)
        t, fresh = st.say("고양이", ask)
        self.assertFalse(fresh)
        self.assertEqual(len(self.calls), 1)

    def test_reset_keeps_old_file(self):
        st = loop.Story(self.dir, "b")
        st.say("고양이", self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": "a cat"}}]))
        st.reset()
        self.assertEqual(st.data["turns"], [])
        self.assertEqual(len(list(pathlib.Path(self.dir).glob("b_*.json"))), 1)

    def test_size_matches_h3_16mp(self):
        self.assertEqual(loop.size("portrait", 16), (3456, 4608))
        self.assertEqual(loop.size("landscape", 16), (4608, 3456))
        self.assertEqual(loop.size("wide", 16), (4896, 3264))
        self.assertEqual(loop.size("portrait", 1), (864, 1152))

    def test_safe_name(self):
        self.assertEqual(loop.safe_name("../a:b"), "ab")
        self.assertEqual(loop.safe_name("  "), "기본")


if __name__ == "__main__":
    unittest.main()
