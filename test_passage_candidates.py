import unittest

from scripts.build_passage_candidates import (
    clean_text,
    make_candidate,
    pack_numbered_records,
    evenly_spaced,
    append_quran_record,
    parse_gita_verse_records,
    strip_braced_notes,
    split_sentences,
)


class CandidateGeneratorTests(unittest.TestCase):
    def test_clean_text_removes_markup_and_decodes_entities(self):
        self.assertEqual(clean_text("A &mdash; <i>Б</i>"), "A — Б")

    def test_quran_continuation_line_merges_into_same_ayah(self):
        records = []
        append_quran_record(records, 1, "Открывающая", 7, "путём тех, которых Ты облагодетельствовал,")
        append_quran_record(records, 1, "Открывающая", 7, "не тех, которые под гневом, ни тех, которые блуждают.")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["text"], "путём тех, которых Ты облагодетельствовал, не тех, которые под гневом, ни тех, которые блуждают.")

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

    def test_candidate_flags_source_encoding_artifacts(self):
        candidate = make_candidate(
            "quran", "draft-2", "Сура 2, аят 1", "Текст ? ? с артефактом",
            "Перевод", "https://example.org", "Нужна сверка",
        )
        self.assertIn("source_contains_question_mark_artifacts", candidate["review_flags"])

    def test_even_spacing_covers_start_middle_and_end(self):
        values = [{"id": str(i)} for i in range(100)]
        selected = evenly_spaced(values, 4)
        self.assertEqual([item["id"] for item in selected], ["0", "33", "66", "99"])

    def test_sentence_splitter_preserves_russian_abbreviations(self):
        parts = split_sentences("Фраза с пояснением (т. е. пример) продолжается. Следующая фраза.")
        self.assertEqual(len(parts), 2)
        self.assertIn("(т. е. пример)", parts[0])


if __name__ == "__main__":
    unittest.main()
