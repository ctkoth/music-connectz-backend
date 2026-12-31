"""Genres on a persona and its skills: several, and no rap on a Weightlifter."""
from django.test import SimpleTestCase

from .personaz import clean_persona


class PersonaGenreTests(SimpleTestCase):
    def test_a_persona_keeps_several_genres(self):
        out = clean_persona({"key": "indieartist", "genres": ["Trap", "Drill", "trap", "Jazz"]})
        self.assertEqual(out["genres"], ["Trap", "Drill", "Jazz"])

    def test_more_than_eight_on_a_skill(self):
        many = [f"G{i}" for i in range(12)]
        out = clean_persona({"key": "indieartist", "skills": [{"name": "trap", "genres": many}]})
        self.assertEqual(out["skills"][0]["genres"], many)

    def test_a_weightlifter_loses_music_genres_and_keeps_training_styles(self):
        out = clean_persona({"key": "weightlifter", "genres": ["Boom Bap", "Powerlifting"],
                             "skills": [{"name": "spotting", "genres": ["Trap"]}]})
        self.assertEqual(out["genres"], ["Powerlifting"])
        self.assertNotIn("genres", out["skills"][0])

    def test_a_persona_saved_by_name_counts_too(self):
        self.assertNotIn("genres", clean_persona({"name": "Weightlifter", "genres": ["Drill"]}))
