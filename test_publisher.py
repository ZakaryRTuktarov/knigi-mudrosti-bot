import unittest

import publisher


class PublisherTests(unittest.TestCase):
    def test_seven_moscow_slots_are_mapped(self):
        expected = {
            "0 6 * * *": (6, "quran"),
            "0 9 * * *": (9, "dhammapada"),
            "0 12 * * *": (12, "bible"),
            "0 14 * * *": (14, "bhagavad_gita"),
            "0 16 * * *": (16, "tao_te_ching"),
            "0 18 * * *": (18, "upanishads"),
            "0 20 * * *": (20, "torah"),
        }
        self.assertEqual(publisher.SCHEDULE_CRONS, expected)

    def test_message_has_book_reference_translation_and_source(self):
        passage = {
            "id": "test-1",
            "reference": "Глава 1, стих 1",
            "text": "Тестовый текст",
            "translation": "Тестовый перевод",
            "source_url": "https://example.org/source",
            "rights_note": "Тестовая заметка о правах",
            "approved": True,
        }
        message = publisher.format_message("quran", passage)
        for expected in ("КОРАН", "Глава 1, стих 1", "Тестовый перевод", "https://example.org/source", "#Коран"):
            self.assertIn(expected, message)

    def test_empty_library_is_rejected(self):
        empty = {book_id: [] for book_id in publisher.BOOKS}
        with self.assertRaisesRegex(RuntimeError, "пока не готова"):
            publisher.validate_passages(empty)

    def test_validation_accepts_complete_records_and_rejects_non_https_url(self):
        data = {book_id: [] for book_id in publisher.BOOKS}
        for book_id in publisher.BOOKS:
            data[book_id] = [
                {
                    "id": f"{book_id}-{n}",
                    "reference": "ref",
                    "text": "text",
                    "translation": "translator / edition",
                    "source_url": "https://example.org",
                    "rights_note": "public domain / verified permission",
                    "approved": True,
                }
                for n in range(15)
            ]
        publisher.validate_passages(data)
        data["quran"][0]["source_url"] = "not-a-url"
        with self.assertRaisesRegex(RuntimeError, r"HTTP\(S\)-ссылкой"):
            publisher.validate_passages(data)

    def test_schedule_cron_resolves(self):
        self.assertEqual(publisher.resolve_schedule("0 6 * * *"), (6, "quran"))
        with self.assertRaises(RuntimeError):
            publisher.resolve_schedule("0 7 * * *")


if __name__ == "__main__":
    unittest.main()
