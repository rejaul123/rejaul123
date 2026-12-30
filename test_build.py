import unittest
import build as b

class ProfileTests(unittest.TestCase):
    def test_render(self):
        start = b.dt.date(2026,1,1)
        days = [(str(start+b.dt.timedelta(days=i)), 7 if i==4 else 0)
                for i in range(365)]
        item = (b.dt.datetime(2026,1,5,tzinfo=b.dt.timezone.utc),
                "demo_repo","Python")
        out = b.render(days,1,{"Python":1},[item])
        self.assertIn(b"[7, 1, 1]",out[b.dynamic/"stats.svg"])
        self.assertIn(b"/demo_repo)",out[b.readme])
        self.assertEqual(out,b.render(days,1,{"Python":1},[item]))

    def test_markers(self):
        a = b"<!-- RECENT_DEVELOPMENT:START -->"
        z = b"<!-- RECENT_DEVELOPMENT:END -->"
        for nl in (b"\n",b"\r\n"):
            old = nl.join([b"before",a,b"old",z,b"after"])
            self.assertEqual(b.replace(old,"new"),old.replace(b"old",b"new"))
            for bad in (old+nl+a, z+nl+a, b"", b"x"+a+nl+z):
                with self.assertRaises(ValueError):
                    b.replace(bad,"new")

if __name__ == "__main__":
    unittest.main()
