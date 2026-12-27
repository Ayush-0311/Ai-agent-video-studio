import unittest
from types import SimpleNamespace

import animation


class AnimationTests(unittest.TestCase):
    def test_storyboard(self):
        p = SimpleNamespace(prompt="3D robot in a forest", generation_mode="3d",
                            scene_mode="auto", language="hi", duration=10)
        self.assertIn("रोबोट", animation.storyboard(p)[0][0])
        p.prompt = "A purple fox walks, jumps and waves"
        self.assertEqual([v.split()[0] for _,v in animation.storyboard(p)], ["walk","jump","wave"])
        p.generation_mode = "code"
        p.prompt = "Sales 25 40 90\nNext steps"
        self.assertEqual(len(animation.storyboard(p)), 2)

    def test_cartoon_direction(self):
        import cartoon
        p=SimpleNamespace(prompt='3D purple rabbit in a red coat walks "Jump now!" and waves "Hello!"',
                          generation_mode='3d',scene_mode='auto',language='en',duration=10)
        shots=animation.storyboard(p)
        self.assertEqual([text for text,_ in shots], ['Jump now!', 'Hello!'])
        props=[cartoon.describe(visual) for _,visual in shots]
        self.assertEqual([item['action'] for item in props],['walk','wave'])
        for item in props:
            self.assertEqual(item['body'],cartoon.COLORS['purple'])
            self.assertEqual(item['coat'],cartoon.COLORS['red'])
        with self.assertRaises(ValueError):
            cartoon.model_path('@../outside.glb')

    def test_short_hinglish_story(self):
        import cartoon
        p=SimpleNamespace(prompt="Ek gaon mein gulabi khargosh aur titli",language="hi",duration=12)
        shots=cartoon.plan(p)
        self.assertEqual([v.split()[0] for _,v in shots],['walk','look','jump','wave'])
        specs=[cartoon.describe(v) for _,v in shots]
        self.assertTrue(all(v['village'] and v['body']==cartoon.COLORS['pink'] for v in specs))
        self.assertEqual([v['butterfly'] for v in specs],[False,True,True,True])
        self.assertIn('तितली',shots[1][0])

    def test_planner_validation(self):
        import cartoon
        p=SimpleNamespace(prompt="A wizard",language="en",duration=10)
        shot=dict(action="fly",place="beach",night=False,prop="none",line="Up!")
        planner=lambda *args,**kwargs:dict(character="wizard",shots=[shot])
        self.assertEqual(cartoon.direct(p,planner)[0][0],"Up!")
        shot['action']="invalid"
        with self.assertRaises(ValueError):
            cartoon.direct(p,planner)

    def test_duel_and_dialogue(self):
        import cartoon
        p=SimpleNamespace(prompt='Orange flame guardian vs blue horned warrior in a karate fight "चलो!"',
                          generation_mode='3d',language='hi',duration=15,scene_mode='auto')
        shots=animation.storyboard(p)
        self.assertEqual(shots[0][0],'चलो!')
        actors=[cartoon.describe(v) for _,v in shots]
        self.assertEqual([x['action'] for x in actors],['guard','strike','evade','kick','bow'])
        for hero in actors:
            self.assertTrue(hero['spikes'] and hero['opponent']['horns'])
            self.assertNotEqual(hero['body'],hero['opponent']['body'])
        self.assertFalse(cartoon.battle('no fighting'))
        self.assertNotEqual(cartoon.describe('idle | Zarvo')['wide'],cartoon.describe('idle | Piko')['wide'])

    def test_motion(self):
        for prompt in ("Blue robot", "Saturn"):
            a, b = [animation.frame(180, 320, t, 10, prompt) for t in (.1, .8)]
            self.assertNotEqual(a.tobytes(), b.tobytes())
            self.assertEqual(a.size, (180, 320))

    def test_cancel_before_drawing(self):
        with self.assertRaises(ValueError):
            animation.render(None, None, "3d", 100, 100, 86400, "robot", None)

