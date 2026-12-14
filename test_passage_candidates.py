import unittest

from scripts.build_passage_candidates import clean_text, make_candidate, pack_numbered_records


class CandidateGeneratorTests(unittest.TestCase):
    def test_clean_text_removes_markup_and_decodes_entities(self):
        self.assertEqual(clean_text("A &mdash; <i>Б</i>"), "A — Б")

    def test_sura_reference_format_is_clear(self):
        records = [
            {"chapter": 1, "chapter_label": "Сура 1 «Открывающая»", "reference_mode": "sura", "number": 1, "text": "Первый аят текста."},
            {"chapter": 1, "chapter_label": "Сура 1 «Открывающая»", "reference_mode": "sura", "number": 2, "text": "Второй аят достаточно длинный для тестового фрагмента."},
        ]
        reference, _ = pack_numbered_records(records)[0]
        self.assertEqual(reference, "Сура 1 «Открывающая», аяты 1–2")

    def test_dhammapada_reference_format_is_clear(self):
        records = [
            {"chapter": 1, "chapter_label": "Глава 1 «Парные строфы»", "reference_mode": "stanza", "number": 1, "text": "Первый текст строфы."},
            {"chapter": 1, "chapter_label": "Глава 1 «Парные строфы»", "reference_mode": "stanza", "number": 2, "text": "Второй текст строфы достаточно длинный."},
        ]
        reference, _ = pack_numbered_records(records)[0]
        self.assertEqual(reference, "Глава 1 «Парные строфы», строфы 1–2")

    def test_generated_candidate_is_never_approved(self):
        candidate = make_candidate(
            "quran", "draft-1", "Сура 1, аят 1", "Текст",
            "Перевод", "https://example.org", "Требуется проверка",
        )
        self.assertIs(candidate["approved"], False)


if __name__ == "__main__":
    unittest.main()
