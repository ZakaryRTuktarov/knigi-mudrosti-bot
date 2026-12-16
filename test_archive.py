import unittest
from unittest.mock import patch

import archive_publisher as archive


class ArchivePublisherTests(unittest.TestCase):
    def test_telegram_message_edit_treats_unchanged_message_as_successful_noop(self):
        error = RuntimeError(
            'Telegram API editMessageText: HTTP 400: '
            '{"ok":false,"description":"Bad Request: message is not modified: '
            'specified new message content and reply markup are exactly the same"}'
        )
        with patch.object(archive, "telegram_api", side_effect=error):
            self.assertFalse(archive.edit_telegram_message("editMessageText", {}))

    def test_telegram_message_edit_does_not_suppress_other_errors(self):
        error = RuntimeError("Telegram API editMessageText: HTTP 400: Bad Request: message text is empty")
        with patch.object(archive, "telegram_api", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "message text is empty"):
                archive.edit_telegram_message("editMessageText", {})

    def test_archive_message_edit_uses_safe_noop_handling(self):
        error = RuntimeError(
            'Telegram API editMessageText: HTTP 400: '
            '{"ok":false,"description":"Bad Request: message is not modified"}'
        )
        with patch.object(archive, "telegram_api", side_effect=error):
            archive.edit_archive_message("-100123", 456, "same text")

    def test_all_fulltext_collections_have_expected_extents(self):
        expected = {
            "quran": 114,
            "dhammapada": 26,
            "bible": 1189,
            "bhagavad_gita": 18,
            "tao_te_ching": 81,
        }
        for book_id, count in expected.items():
            with self.subTest(book=book_id):
                items = archive.build_book_items(book_id)
                self.assertEqual(len(items), count)
                self.assertTrue(all(item["body"].strip() for item in items))

    def test_quran_verses_are_separated_for_readability(self):
        item = archive.build_book_items("quran")[0]
        self.assertIn("\n\n1(2).", item["body"])
        self.assertIn("\n\n2(3).", item["body"])

    def test_bible_verses_are_separated_for_readability(self):
        item = next(
            item for item in archive.build_book_items("bible")
            if item["key"] == "bible:01-genesis.dat:1"
        )
        self.assertIn("\n\n2. ", item["body"])
        self.assertIn("\n\n3. ", item["body"])

    def test_archive_messages_have_consistent_project_heading(self):
        item = archive.build_book_items("dhammapada")[0]
        message = archive.render_messages(item)[0]
        self.assertTrue(message.startswith("КНИГИ МУДРОСТИ\n\nДХАММАПАДА"))

    def test_bhagavad_gita_archive_preserves_numbering_and_marks_source_gaps(self):
        items = archive.build_book_items("bhagavad_gita")
        verse_counts = {
            item["key"]: len(__import__("re").findall(r"(?m)^\d+\.", item["body"]))
            for item in items
        }
        verse_count = sum(verse_counts.values())
        self.assertEqual(verse_count, 701, verse_counts)
        chapter_nine = next(item for item in items if item["key"] == "bhagavad_gita:9")
        chapter_thirteen = next(item for item in items if item["key"] == "bhagavad_gita:13")
        self.assertIn("4. [Русский текст стиха отсутствует", chapter_nine["body"])
        self.assertIn("35. [Русский текст стиха отсутствует", chapter_thirteen["body"])
        for item in items:
            self.assertNotIn("{", item["body"], item["key"])
            self.assertNotIn("}", item["body"], item["key"])

    def test_clean_markup_removes_unmatched_and_nested_brace_notes(self):
        self.assertEqual(
            archive.clean_markup("Текст {примечание {вложенное}} и артефакт}"),
            "Текст  и артефакт",
        )

    def test_stanza_paragraphs_are_not_split_when_they_fit(self):
        body = "1. Первая строфа\nеё продолжение\n\n2. Вторая строфа\nеё продолжение"
        chunks = archive.split_body(body, limit=34)
        self.assertEqual(len(chunks), 2)
        self.assertIn("1. Первая строфа\nеё продолжение", chunks[0])
        self.assertIn("2. Вторая строфа\nеё продолжение", chunks[1])

    def test_dhammapada_contains_423_verses(self):
        items = archive.build_book_items("dhammapada")
        verse_count = sum(
            len(__import__("re").findall(r"(?m)^\d+\.", item["body"]))
            for item in items
        )
        self.assertEqual(verse_count, 423)

    def test_every_archive_message_fits_telegram_limit(self):
        for book_id in archive.BOOK_ORDER:
            for item in archive.build_book_items(book_id):
                for message in archive.render_messages(item):
                    self.assertLessEqual(
                        archive.telegram_length(message),
                        archive.TELEGRAM_LIMIT,
                        item["key"],
                    )

    def test_torah_and_bible_reference_to_same_chapter(self):
        self.assertEqual(
            archive.archive_key_for_passage("torah", "Бытие 13:8–9"),
            "bible:01-genesis.dat:13",
        )
        self.assertEqual(
            archive.archive_key_for_passage("bible", "Бытие 13:8–9"),
            "bible:01-genesis.dat:13",
        )

    def test_all_six_scripture_reference_formats_resolve(self):
        cases = [
            ("quran", "Сура 2 «Корова», аяты 36–37", "quran:2"),
            ("dhammapada", "Глава 5 «Глупец», строфы 60–63", "dhammapada:5"),
            ("bible", "Неемия 9:30–32", "bible:17-nehemiah.dat:9"),
            ("bible", "Послание Иакова 1:1–6", "bible:57-james.dat:1"),
            ("bible", "Второе послание к Фессалоникийцам 1:1–5", "bible:72-2thessalonians.dat:1"),
            ("bible", "Екклесиаст 8:12–15", "bible:25-ecclesiastes.dat:8"),
            ("bible", "Притчи Соломона 21:24–31", "bible:24-proverbs.dat:21"),
            ("bible", "От Иоанна 21:22–25", "bible:55-john.dat:21"),
            ("bible", "Послание к Филиппийцам 2:1–6", "bible:69-philippians.dat:2"),
            ("bible", "Послание к Евреям 13:19–24", "bible:77-hebrews.dat:13"),
            ("bhagavad_gita", "Глава 2, стихи 11–14", "bhagavad_gita:2"),
            ("tao_te_ching", "Глава 8, фрагмент 1", "tao_te_ching:8"),
            ("torah", "Исход 20:16–17", "bible:02-exodus.dat:20"),
            ("torah", "Левит 19:17–18", "bible:03-leviticus.dat:19"),
            ("torah", "Числа 6:24–26", "bible:04-numbers.dat:6"),
            ("torah", "Второзаконие 30:19–20", "bible:05-deuteronomy.dat:30"),
        ]
        for book_id, reference, expected in cases:
            with self.subTest(book=book_id, reference=reference):
                self.assertEqual(
                    archive.archive_key_for_passage(book_id, reference),
                    expected,
                )

    def test_all_reviewed_collections_are_authorized_for_fulltext_archive(self):
        self.assertEqual(
            archive.ARCHIVE_APPROVED_BOOKS,
            {"quran", "dhammapada", "bible", "bhagavad_gita", "tao_te_ching"},
        )

    def test_torah_is_not_a_separate_copy_in_archive_order(self):
        self.assertNotIn("torah", archive.BOOK_ORDER)
        self.assertEqual(archive.archive_key_for_passage("torah", "Бытие 1:1"), "bible:01-genesis.dat:1")


if __name__ == "__main__":
    unittest.main()
