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

    def test_first_line_asks_for_every_slot(self):
        """12-14 녹화: '슈퍼 히어로의 전신샷'처럼 짧은 첫 줄에 옷·장소가 비어 밋밋하던 것"""
        schemas, every = [], {k: f"{k} text" for k in shots.SLOTS}

        def ask(plans):
            def f(system, user, schema):
                schemas.append(schema["properties"]["slots"].get("required", []))
                self.calls.append(user)
                return plans.pop(0), 2.0
            return f
        st = loop.Story(self.dir, "first")
        t, _ = st.say("고양이", ask([{"heard": "", "note": "x", "how": "new_subject", "slots": every | {"outfit": "None."}}]))
        self.assertEqual(t["state"]["slots"]["outfit"], "")  # 동물의 옷 칸 "None"은 프롬프트에 안 들어간다
        st.say("밤으로", ask([{"heard": "", "note": "x", "how": "new_image", "slots": {"scene": "night"}}]))
        self.assertEqual(schemas, [list(shots.SLOTS), []])
        # 이야기 중간에 새 그림을 말했는데 칸을 비우면 한 번 더 묻고, 이때 옛 그림은 보여 주지 않는다
        t, _ = st.say("이번엔 우주비행사", ask([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": "an astronaut"}},
                                         {"heard": "", "note": "새로", "how": "new_subject", "slots": every | {"subject": "a tall astronaut"}}]))
        self.assertEqual((schemas[-1], t["sec"], t["state"]["slots"]["subject"]), (list(shots.SLOTS), 4.0, "a tall astronaut"))
        self.assertNotIn("CURRENT prompt", self.calls[-1])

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

    def test_ratio_by_word_and_by_pick(self):
        st = loop.Story(self.dir, "r")
        st.say("고양이", self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": "a cat"}}]))
        t, _ = st.say("16대9로", self.fake([{"heard": "", "note": "x", "how": "new_image", "slots": {}, "orientation": "widescreen"}]))
        self.assertEqual(t["changed"], ["orientation"])
        w, h = loop.size(t["state"]["orientation"], 16)
        self.assertAlmostEqual(w / h, 16 / 9, delta=0.01)
        self.assertEqual(loop.size("widescreen", 16, "1:1"), (4000, 4000))  # 직접 고른 비율이 우선
        for r in loop.RATIOS[1:]:
            w, h = loop.size("portrait", 16, r)
            a, b = map(int, r.split(":"))
            self.assertAlmostEqual(w / h, a / b, delta=0.03)
            self.assertFalse(w % 32 or h % 32)

    def test_new_expression_beats_old_one(self):
        """12-12 형 사용: '표정은 시크하게'가 인물 칸에 남은 '환한 표정'에 져서 안 먹던 것"""
        st = loop.Story(self.dir, "face")
        st.say("여자", self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {
            "subject": "a 25-year-old woman with black hair, fair skin, and a fresh, radiant facial expression.",
            "action": "She walks with a bright smile.", "scene": "a sunny campus street"}}]))
        t, _ = st.say("표정은 시크하게, 밤으로", self.fake([{"heard": "", "note": "x", "how": "new_image",
            "slots": {"action": "She walks with a cold, chic expression."}}]))
        self.assertEqual(t["state"]["slots"]["subject"], "a 25-year-old woman with black hair, fair skin.")
        self.assertEqual(set(t["changed"]), {"action"})

    def test_drop_expression_keeps_the_rest(self):
        self.assertEqual(shots.drop_expression("a boy with a bright smile on his face, freckles and red hair"), "a boy, freckles and red hair")
        self.assertEqual(shots.drop_expression("a hero, athletic build, determined facial expression, dark hair"), "a hero, athletic build, dark hair")
        self.assertEqual(shots.drop_expression("an old man with a gray beard"), "an old man with a gray beard")
        for said, left in (
                ("a woman with a warm smile and blue eyes", "a woman with blue eyes"),
                ("a 25-year-old woman with a calm facial expression and long black hair, fair skin", "a 25-year-old woman with long black hair, fair skin"),
                ("a woman, with a soft smile and freckles", "a woman with freckles"),
                ("a woman with a warm smile and wearing glasses", "a woman, wearing glasses"),
                ("a woman with blue eyes and a warm smile and freckles", "a woman with blue eyes and freckles"),
                ("a woman with blue eyes and a warm smile", "a woman with blue eyes"),
                ("a woman with a warm smile", "a woman")):
            self.assertEqual(shots.drop_expression(said), left)

    def test_redesign_hides_old_text_and_moves_seed(self):
        """12-13 형 사용: '아예 다른 스타일로'가 옛 문구를 베끼고 시드도 같아서 안 변하던 것"""
        st = loop.Story(self.dir, "bold")
        st.say("히어로", self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": "a hero", "outfit": "a plain metal suit"}}]))
        t, _ = st.say("빨간색으로", self.fake([{"heard": "", "note": "x", "how": "new_image", "slots": {"outfit": "a red metal suit"}}]))
        self.assertEqual(t["seed"], loop.FIRST_SEED)  # 작은 수정은 구도를 지킨다
        t, _ = st.say("파격적으로", self.fake([{"heard": "", "note": "x", "how": "redesign", "slots": {"outfit": "a red metal suit, unique"}},
                                           {"note": "곤충", "slots": {"outfit": "insect shell armor"}}]))
        self.assertEqual((t["state"]["slots"]["outfit"], t["note"], t["seed"]), ("insect shell armor", "곤충", loop.FIRST_SEED + 1))
        self.assertNotIn("metal suit", self.calls[-1][1])
        t, _ = st.say("다시 뽑아줘", self.fake([{"heard": "", "note": "x", "how": "reroll", "slots": {}}]))
        self.assertEqual((t["changed"], t["seed"]), ([], loop.FIRST_SEED + 2))

    def test_reroll_twice_moves_seed_without_llm(self):
        st = loop.Story(self.dir, "again")
        st.say("고양이", self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": "a cat"}}]))
        self.assertFalse(st.rerolls("고양이"))
        a, _ = st.say("다시 뽑아줘", self.fake([{"heard": "", "note": "한 장 더", "how": "reroll", "slots": {}}]))
        a_seed = a["seed"]
        self.assertTrue(loop.Story(self.dir, "again").rerolls(" 다시 뽑아줘 "))
        self.assertFalse(st.rerolls("다른 말"))
        b, fresh = st.say("다시 뽑아줘", self.fake([]))  # LLM을 부르면 여기서 터진다
        self.assertTrue(fresh)
        self.assertEqual((b["seed"], b["prompt"], a["seed"]), (a_seed + 1, a["prompt"], a_seed))
        self.assertEqual(len(loop.Story(self.dir, "again").data["turns"]), 3)

    def test_broken_story_file_is_kept_aside(self):
        for text in ("{깨진", "[]"):
            p = pathlib.Path(self.dir) / "c.json"
            p.write_text(text, encoding="utf-8")
            st = loop.Story(self.dir, "c")
            self.assertEqual(st.data, {"turns": []})
            self.assertFalse(p.exists())
        self.assertEqual({x.read_text(encoding="utf-8") for x in pathlib.Path(self.dir).glob("c_깨짐_*.json")}, {"{깨진", "[]"})

    def test_reset_twice_in_one_second_keeps_both(self):
        for name in ("a cat", "a dog"):
            st = loop.Story(self.dir, "d")
            st.say(name, self.fake([{"heard": "", "note": "x", "how": "new_subject", "slots": {"subject": name}}]))
            st.reset()
            st.save()
        self.assertEqual(len(list(pathlib.Path(self.dir).glob("d_*.json"))), 2)

    def test_safe_name(self):
        self.assertEqual(loop.safe_name("../a:b"), "ab")
        self.assertEqual(loop.safe_name("  "), "기본")


if __name__ == "__main__":
    unittest.main()
