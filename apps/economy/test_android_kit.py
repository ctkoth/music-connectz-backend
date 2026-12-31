"""The four Android apps must stay four coherent apps.

Nothing here runs Gradle — CI does that, and there is no Android SDK on a dev
box. What a unit test CAN hold is the set of facts that, when they drift, ship an
app that builds green and misbehaves on a member's phone:

- the packages are distinct (four listings cannot share one),
- each app's `asset_statements` names the site that app opens (otherwise the URL
  bar comes back, which a Play reviewer reads as a repackaged website),
- the BodieZ, IntelligenceZ and SkillZ flavors' resources reference only things that exist
  (a missing drawable is an AAPT error in CI, found after the merge rather than
  before),
- their art is the size Android and Play expect, since the generators are scripts
  nobody re-runs until something looks wrong.
"""
import importlib.util
import re
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "android" / "app"
GRADLE = (APP / "build.gradle.kts").read_text()
FLAVORS = ("mcz", "bodiez", "intelligencez", "skillz")
# Flavors with a source set of their own: all of them, since Music ConnectZ wears its own handshake.
OWN_RES = ("mcz", "bodiez", "intelligencez", "skillz")


def _flavor(name):
    start = GRADLE.index(f'create("{name}")')
    return GRADLE[start:GRADLE.index("}", start)]


class AndroidFlavorTests(SimpleTestCase):
    def test_four_distinct_packages(self):
        ids = {n: re.search(r'applicationId = "([^"]+)"', _flavor(n)).group(1) for n in FLAVORS}
        self.assertEqual(ids, {"mcz": "net.musicconnectz.app", "bodiez": "net.musicconnectz.bodiez",
                               "intelligencez": "net.musicconnectz.intelligencez",
                               "skillz": "net.musicconnectz.skillz"})
        self.assertEqual(len(set(ids.values())), 4)

    def test_only_music_connectz_opens_the_omviardz_tour(self):
        # BodieZ opens a site with no OmviardZ in it; a `?omviardz=1` there is a
        # dead parameter on a screen that has never heard of it.
        self.assertIn('"FIRST_LAUNCH_TOUR", "true"', _flavor("mcz"))
        self.assertIn('"FIRST_LAUNCH_TOUR", "false"', _flavor("bodiez"))
        self.assertIn('"FIRST_LAUNCH_TOUR", "false"', _flavor("intelligencez"))
        self.assertIn('"FIRST_LAUNCH_TOUR", "false"', _flavor("skillz"))

    def test_only_music_connectz_says_it_is_the_play_app(self):
        # The site sells nothing and shows the first release's apps when it is told so (frontend src/playApp.js). Without the
        # marker the Play app would offer a card checkout, which is the likeliest reason for Google to refuse it. The other three
        # open sites that sell nothing to begin with.
        self.assertIn('"MARK_PLAY", "true"', _flavor("mcz"))
        for other in ("bodiez", "intelligencez", "skillz"):
            self.assertIn('"MARK_PLAY", "false"', _flavor(other))
        kt = (APP / "src/main/java/net/musicconnectz/app/MainActivity.kt").read_text()
        # On every launch, links included: the address is marked before anything can return it.
        self.assertIn("val url = marked(super.getLaunchingUrl())", kt)
        self.assertIn('const val APP_PARAM = "app"', kt)
        self.assertIn('appendQueryParameter(APP_PARAM, "play")', kt)

    def test_each_app_opens_its_own_site(self):
        # BodieZ opens the BodieZ-only build on its own host, never a path on the
        # main site: the main site is what carries the profile, orientation and
        # purchase screens the BodieZ listing exists to stay clear of.
        self.assertIn("bodiezUrl", _flavor("bodiez"))
        self.assertNotIn("siteUrl", _flavor("bodiez"))
        self.assertNotIn("/bodie\"", _flavor("bodiez"))
        # IntelligenceZ is the same decision for the same reason: its shell is
        # sign-in and four IntelligenceZ screens, and a path on the main site would
        # bring the whole platform (and its purchase flow) with it.
        self.assertIn("intelligencezUrl", _flavor("intelligencez"))
        self.assertNotIn("siteUrl", _flavor("intelligencez"))
        self.assertNotIn("bodiezUrl", _flavor("intelligencez"))
        # SkillZ is the same decision once more: the coaches record from the mic and
        # camera and send the take to an AI, and a path on the main site would bring
        # the profile, posting and purchase screens along with them.
        self.assertIn("skillzUrl", _flavor("skillz"))
        for other in ("siteUrl", "bodiezUrl", "intelligencezUrl"):
            self.assertNotIn(other, _flavor("skillz"))

    def test_asset_statements_name_the_site_each_app_opens(self):
        main = (APP / "src/main/res/values/strings.xml").read_text()
        bodiez = (APP / "src/bodiez/res/values/strings.xml").read_text()
        iz = (APP / "src/intelligencez/res/values/strings.xml").read_text()
        sz = (APP / "src/skillz/res/values/strings.xml").read_text()
        site = re.search(r'"siteUrl"\)\s+as String\?\)\s*\?:\s*"([^"]+)"', GRADLE).group(1)
        bodiez_site = re.search(r'"bodiezUrl"\)\s+as String\?\)\s*\?:\s*"([^"]+)"', GRADLE).group(1)
        iz_site = re.search(r'"intelligencezUrl"\)\s+as String\?\)\s*\?:\s*"([^"]+)"', GRADLE).group(1)
        sz_site = re.search(r'"skillzUrl"\)\s+as String\?\)\s*\?:\s*"([^"]+)"', GRADLE).group(1)
        self.assertIn(f'"site": "{site}"', main)
        self.assertIn(f'"site": "{bodiez_site}"', bodiez)
        self.assertIn(f'"site": "{iz_site}"', iz)
        self.assertIn(f'"site": "{sz_site}"', sz)
        # Four apps, four hosts: Chrome verifies a TWA against the host it
        # opens, so two apps on one host would contest one assetlinks.json.
        self.assertEqual(len({site, bodiez_site, iz_site, sz_site}), 4)

    def test_the_build_checks_every_flavors_asset_statements(self):
        # checkAssetStatements is what fails the build when a string drifts from
        # its -P property. A flavor missing from it ships a URL bar on the day
        # somebody overrides the host and forgets the string.
        for res in ("src/main", "src/bodiez", "src/intelligencez", "src/skillz"):
            self.assertIn(f'"{res}/res/values/strings.xml"', GRADLE)
        self.assertIn('inputs.property("intelligencezUrl", intelligencezUrl)', GRADLE)
        self.assertIn('inputs.property("skillzUrl", skillzUrl)', GRADLE)

    def test_workflow_builds_and_uploads_every_flavor(self):
        wf = (ROOT / ".github" / "workflows" / "android.yml").read_text()
        for name in ("Mcz", "Bodiez", "Intelligencez", "Skillz"):
            self.assertIn(f"assemble{name}Debug", wf)
            self.assertIn(f"bundle{name}Release", wf)
        for artifact in ("music-connectz-apk", "bodiez-apk", "intelligencez-apk",
                         "music-connectz-playstore-bundle", "bodiez-playstore-bundle",
                         "intelligencez-playstore-bundle", "skillz-apk", "skillz-playstore-bundle"):
            self.assertIn(f"name: {artifact}", wf)
        self.assertIn("intelligencez_url:", wf)
        self.assertIn("-PintelligencezUrl=", wf)
        self.assertIn("skillz_url:", wf)
        self.assertIn("-PskillzUrl=", wf)

    def test_flavor_resources_resolve(self):
        for flavor in OWN_RES:
            have = set()
            for res in (APP / "src/main/res", APP / f"src/{flavor}/res"):
                for f in res.rglob("*"):
                    if not f.is_file():
                        continue
                    kind = f.parent.name.split("-")[0]
                    if kind in ("drawable", "mipmap"):
                        have.add(f"@{kind}/{f.stem}")
                    elif kind == "values":
                        for m in re.finditer(r'<(color|string|style)\s+name="([^"]+)"', f.read_text()):
                            have.add(f"@{m.group(1)}/{m.group(2)}")
            missing = []
            for f in (APP / f"src/{flavor}/res").rglob("*.xml"):
                for ref in re.findall(r"@(?:drawable|color|mipmap|string)/[A-Za-z0-9_]+", f.read_text()):
                    if ref not in have:
                        missing.append((f.relative_to(APP).as_posix(), ref))
            self.assertEqual(missing, [], flavor)

    def test_each_flavor_overrides_what_makes_it_that_app(self):
        # A flavor that forgets its launcher icon or its name ships as the Music
        # ConnectZ app under another package id, which is the one failure here a
        # member can see on their home screen.
        for flavor in ("bodiez", "intelligencez", "skillz"):     # main's strings are Music ConnectZ's
            res = APP / f"src/{flavor}/res"
            for f in ("mipmap-anydpi-v26/ic_launcher.xml", "mipmap-anydpi-v26/ic_launcher_round.xml",
                      "values/strings.xml", "values/colors.xml", "values-v31/themes.xml", "drawable/splash.xml"):
                self.assertTrue((res / f).is_file(), f"{flavor}: {f}")
        self.assertIn('name="app_name">IntelligenceZ<', (APP / "src/intelligencez/res/values/strings.xml").read_text())
        self.assertIn('name="app_name">SkillZ<', (APP / "src/skillz/res/values/strings.xml").read_text())


class MusicConnectzArtTests(SimpleTestCase):
    """The Play listing and the launcher wear the neon handshake, at the sizes Google asks for."""

    def test_sizes(self):
        from PIL import Image
        play, res = ROOT / "brand" / "play", APP / "src/mcz/res/drawable-nodpi"
        for path, size in ((play / "icon-512.png", (512, 512)), (play / "feature-graphic-1024x500.png", (1024, 500)),
                           (res / "ic_mcz_foreground.png", (432, 432)), (res / "ic_mcz_monochrome.png", (432, 432))):
            with Image.open(path) as im:
                self.assertEqual(im.size, size, path.name)
        with Image.open(play / "feature-graphic-1024x500.png") as im:
            self.assertEqual(im.mode, "RGB")       # Play refuses a see-through banner

    def test_the_launcher_uses_it(self):
        for f in ("ic_launcher.xml", "ic_launcher_round.xml"):
            self.assertIn("ic_mcz_foreground", (APP / "src/mcz/res/mipmap-anydpi-v26" / f).read_text())


class BodiezArtTests(SimpleTestCase):
    def _size(self, path):
        from PIL import Image
        with Image.open(path) as im:
            return im.size, im.mode

    def test_play_graphics_have_the_sizes_play_requires(self):
        play = ROOT / "brand" / "play" / "bodiez"
        self.assertEqual(self._size(play / "icon-512.png"), ((512, 512), "RGBA"))
        self.assertEqual(self._size(play / "feature-graphic-1024x500.png")[0], (1024, 500))

    def test_adaptive_layers_are_108dp_at_xxxhdpi(self):
        res = APP / "src/bodiez/res/drawable-nodpi"
        for name in ("ic_bodiez_foreground", "ic_bodiez_monochrome"):
            self.assertEqual(self._size(res / f"{name}.png")[0], (432, 432), name)


class IntelligencezArtTests(SimpleTestCase):
    """The IntelligenceZ generator is `android/tools/make_intelligencez_assets.py`.
    These load it, so a size that drifts is a failing test and not a launcher
    icon that is quietly blurry or clipped."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = ROOT / "android" / "tools" / "make_intelligencez_assets.py"
        spec = importlib.util.spec_from_file_location("make_intelligencez_assets", path)
        cls.gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gen)

    def _size(self, path):
        from PIL import Image
        with Image.open(path) as im:
            return im.size, im.mode

    def test_adaptive_layers_are_108dp_at_xxxhdpi(self):
        res = APP / "src/intelligencez/res/drawable-nodpi"
        for name in ("ic_intelligencez_foreground", "ic_intelligencez_monochrome"):
            self.assertEqual(self._size(res / f"{name}.png")[0], (432, 432), name)
        self.assertEqual(self._size(res / "ic_intelligencez_splash.png")[0], (352, 352))

    def test_the_name_in_the_art_clears_a_circular_mask(self):
        # The sign's name sits near its top edge; a launcher that masks to a circle
        # would take the ends of "IntelligenceZ" if the art were any larger.
        self.assertTrue(self.gen.title_clears(self.gen.ART_SIDE))
        self.assertFalse(self.gen.title_clears(432), "the check must be able to fail")

    def test_play_graphics_have_the_sizes_play_requires(self):
        with tempfile.TemporaryDirectory() as tmp:
            icon, feature = Path(tmp) / "icon-512.png", Path(tmp) / "feature.png"
            self.gen.play_icon(str(icon))
            self.gen.feature_graphic(str(feature))
            self.assertEqual(self._size(icon), ((512, 512), "RGBA"))
            self.assertEqual(self._size(feature)[0], (1024, 500))

    def test_the_source_is_not_upscaled(self):
        # Every output is at most 512px, so the 1024px source is always downscaled.
        self.assertGreaterEqual(self._size(self.gen.SOURCE)[0][0], 1024)


class SkillzArtTests(SimpleTestCase):
    """The SkillZ generator is `android/tools/make_skillz_assets.py`. These load it,
    so a size that drifts is a failing test and not a launcher icon that is quietly
    blurry or has lost the end of its name."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = ROOT / "android" / "tools" / "make_skillz_assets.py"
        spec = importlib.util.spec_from_file_location("make_skillz_assets", path)
        cls.gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gen)

    def _size(self, path):
        from PIL import Image
        with Image.open(path) as im:
            return im.size, im.mode

    def test_adaptive_layers_are_108dp_at_xxxhdpi(self):
        res = APP / "src/skillz/res/drawable-nodpi"
        for name in ("ic_skillz_foreground", "ic_skillz_monochrome"):
            self.assertEqual(self._size(res / f"{name}.png")[0], (432, 432), name)
        self.assertEqual(self._size(res / "ic_skillz_splash.png")[0], (352, 352))

    def test_the_name_in_the_art_clears_a_circular_mask(self):
        # The sign's name sits near its BOTTOM edge; a launcher that masks to a
        # circle would take the ends of "SkillZ" if the art were any larger.
        self.assertTrue(self.gen.title_clears(self.gen.ART_SIDE))
        self.assertFalse(self.gen.title_clears(432), "the check must be able to fail")

    def test_play_graphics_have_the_sizes_play_requires(self):
        with tempfile.TemporaryDirectory() as tmp:
            icon, feature = Path(tmp) / "icon-512.png", Path(tmp) / "feature.png"
            self.gen.play_icon(str(icon))
            self.gen.feature_graphic(str(feature))
            self.assertEqual(self._size(icon), ((512, 512), "RGBA"))
            self.assertEqual(self._size(feature)[0], (1024, 500))

    def test_the_source_is_not_upscaled(self):
        # Every output is at most 512px, so the 1024px source is always downscaled.
        self.assertGreaterEqual(self._size(self.gen.SOURCE)[0][0], 1024)

    def test_the_source_has_no_white_corner_left_in_it(self):
        # The supplied art is a rounded square on white. A white notch inside a
        # launcher or Play mask is the one flaw a member would see at once.
        from PIL import Image
        with Image.open(self.gen.SOURCE).convert("RGB") as im:
            n = im.width
            for xy in ((2, 2), (n - 3, 2), (2, n - 3), (n - 3, n - 3)):
                self.assertLess(min(im.getpixel(xy)), 235, xy)

    def test_the_feature_graphic_shows_only_coaches_the_app_has(self):
        # The sign shows ten people; the app has coaches for five of them. The
        # graphic is built from those five portraits and nothing else.
        self.assertEqual(set(self.gen.PORTRAITS), {"singer", "rapper", "guitarist", "drummer", "pianist"})
