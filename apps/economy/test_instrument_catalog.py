"""The instrument catalogue: every entry is a real General MIDI voice, every origin lands in a region, nothing that was
offered before has gone, and the regional combos are made only of instruments the composer can actually write."""
from django.test import SimpleTestCase

from apps.economy import instrument_catalog as cat
from apps.economy import instrumental_presets as presets
from apps.economy.instrumentalz import INSTRUMENTS


class CatalogTests(SimpleTestCase):

    def test_every_entry_is_a_real_general_midi_voice(self):
        for iid, label, family, origin, program, approx in cat.CATALOG:
            self.assertTrue(0 <= program <= 127, (iid, program))
            self.assertTrue(label and family and origin, iid)

    def test_ids_are_unique_and_do_not_shadow_the_core_parts(self):
        ids = [row[0] for row in cat.CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        core = {"piano", "epiano", "organ", "acoustic_guitar", "electric_guitar", "bass", "synth_bass", "strings",
                "choir", "children_choir", "ghost_choir", "angel_choir", "demon_choir",
                "brass", "lead", "pad", "drums"}
        self.assertFalse(core & set(ids))

    def test_every_origin_lands_in_a_named_region(self):
        for _, _, _, origin, _, _ in cat.CATALOG:
            self.assertIn(cat.region_of(origin), cat.REGION_ORDER, origin)
            self.assertNotEqual(cat.region_of(origin), "", origin)

    def test_the_regions_the_member_asked_for_are_all_present(self):
        present = {INSTRUMENTS[i]["region"] for i in INSTRUMENTS}
        for region in ("European", "American", "Indian", "Russian", "Asian"):
            self.assertIn(region, present)

    def test_an_unknown_origin_is_other_not_dropped(self):
        self.assertEqual(cat.region_of("Martian"), "Other")

    def test_the_picker_still_offers_everything_it_offered_before(self):
        for iid in ("piano", "epiano", "organ", "acoustic_guitar", "electric_guitar", "bass", "synth_bass",
                    "strings", "choir", "brass", "lead", "pad", "drums"):
            self.assertIn(iid, INSTRUMENTS)
            self.assertIn("region", INSTRUMENTS[iid])

    def test_approximations_are_marked_and_the_exact_ones_are_not(self):
        self.assertTrue(INSTRUMENTS["balalaika"]["approx"])
        self.assertFalse(INSTRUMENTS["koto"]["approx"])
        self.assertFalse(INSTRUMENTS["piano"]["approx"])

    def test_the_extra_choirs_are_their_own_parts(self):
        from apps.economy.instrumentalz import prompt_for
        kinds = ("choir", "children_choir", "ghost_choir", "angel_choir", "demon_choir")
        self.assertEqual(len({INSTRUMENTS[k]["program"] for k in kinds}), 5)
        self.assertTrue(all(INSTRUMENTS[k]["approx"] and INSTRUMENTS[k]["hint"] for k in kinds[1:]))
        text = prompt_for("", ["children_choir", "ghost_choir", "piano"], 90, "A minor", 4)
        self.assertIn("innocent voices", text)
        self.assertIn("eerie voices", text)
        self.assertIn('"piano" (Piano)', text)

    def test_the_boundary_is_written_down(self):
        self.assertEqual(set(cat.NOT_OFFERED), {"unpitched percussion", "solo voices", "duplicates"})


class RegionalPresetTests(SimpleTestCase):

    def test_each_combo_is_in_its_own_group_with_a_reason(self):
        combos = [p for p in presets.PRESETS if p["group"] == "By region"]
        self.assertEqual(sorted(p["label"] for p in combos),
                         ["American", "Asian", "Chinese", "European", "Indian", "Russian"])
        for p in combos:
            self.assertTrue(p["why"] and p["brief"], p["key"])

    def test_every_combo_is_built_from_offered_instruments_within_the_track_cap(self):
        from apps.economy.instrumentalz import MAX_TRACKS
        for p in presets.PRESETS:
            if p["group"] != "By region":
                continue
            self.assertLessEqual(len(p["instruments"]), MAX_TRACKS, p["key"])
            for i in p["instruments"]:
                self.assertIn(i, INSTRUMENTS, (p["key"], i))

    def test_the_presets_validate(self):
        self.assertEqual(presets.validate(), [])
