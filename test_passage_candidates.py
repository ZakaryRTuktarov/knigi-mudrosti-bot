import unittest

from scripts.build_passage_candidates import (
    clean_text,
    make_candidate,
    pack_numbered_records,
    parse_gita_verse_records,
    strip_braced_notes,
)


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

    def test_gita_parser_keeps_last_verse_and_drops_notes(self):
        text = (
            "||1-1||\nЭто достаточно длинный русский текст первого стиха. "
            "{Пояснительная заметка переводчика, которая не должна попасть в цитату.}\n"
            "||1-2||\nЭто второй и последний стих главы с достаточным количеством русского текста."
        )
        records = parse_gita_verse_records(text, 1)
        self.assertEqual([record["number"] for record in records], [1, 2])
        self.assertNotIn("Пояснительная заметка", records[0]["text"])
        self.assertIn("первого стиха", records[0]["text"])

    def test_braced_note_removal_handles_nested_braces(self):
        self.assertEqual(strip_braced_notes("Текст {сноска {внутри}} конец"), "Текст  конец")


if __name__ == "__main__":
    unittest.main()
