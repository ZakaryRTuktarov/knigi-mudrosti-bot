import json
import unittest
from datetime import date

import publisher


class PublisherTests(unittest.TestCase):
    def test_six_moscow_slots_are_mapped(self):
        expected = {
            "0 6 * * *": (9, "quran"),
            "0 8 * * *": (11, "dhammapada"),
            "0 10 * * *": (13, "bible"),
            "0 12 * * *": (15, "torah"),
            "0 15 * * *": (18, "bhagavad_gita"),
            "0 18 * * *": (21, "tao_te_ching"),
        }
        self.assertEqual(publisher.SCHEDULE_CRONS, expected)
        self.assertNotIn("upanishads", publisher.BOOKS)

    def test_message_contains_only_editorial_post_content(self):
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
        for expected in ("КОРАН", "Глава 1, стих 1", "Тестовый текст"):
            self.assertIn(expected, message)
        for unwanted in ("Перевод:", "Источник:", "Тестовый перевод", "https://example.org/source", "#Коран"):
            self.assertNotIn(unwanted, message)

    def test_archive_button_links_to_matching_published_chapter(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        passage = {
            "reference": "Глава 5 «Глупец», строфы 60–63",
        }
        with tempfile.TemporaryDirectory() as directory:
            map_path = Path(directory) / "archive_message_map.json"
            map_path.write_text(json.dumps({
                "channel_username": "wisdom_archive",
                "entries": {
                    "dhammapada:5": {
                        "complete": True,
                        "message_ids": [123],
                    }
                },
            }), encoding="utf-8")
            with patch.object(publisher, "ARCHIVE_MAP_PATH", map_path), patch.dict(
                os.environ, {"TELEGRAM_ARCHIVE_CHANNEL_USERNAME": "wisdom_archive"}
            ):
                markup = publisher.archive_reply_markup("dhammapada", passage)
        self.assertEqual(
            markup,
            {"inline_keyboard": [[{
                "text": "Перейти к писанию",
                "url": "https://t.me/wisdom_archive/123",
            }]]},
        )

    def test_archive_button_is_omitted_when_matching_text_is_not_published(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        passage = {"reference": "Сура 2 «Корова», аяты 36–37"}
        with tempfile.TemporaryDirectory() as directory:
            map_path = Path(directory) / "archive_message_map.json"
            map_path.write_text(json.dumps({
                "channel_username": "wisdom_archive",
                "entries": {},
            }), encoding="utf-8")
            with patch.object(publisher, "ARCHIVE_MAP_PATH", map_path), patch.dict(
                os.environ, {"TELEGRAM_ARCHIVE_CHANNEL_USERNAME": "wisdom_archive"}
            ):
                markup = publisher.archive_reply_markup("quran", passage)
        self.assertIsNone(markup)

    def test_archive_button_rejects_a_mismatched_channel_username(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            map_path = Path(directory) / "archive_message_map.json"
            map_path.write_text(json.dumps({
                "channel_username": "old_archive",
                "entries": {},
            }), encoding="utf-8")
            with patch.object(publisher, "ARCHIVE_MAP_PATH", map_path), patch.dict(
                os.environ, {"TELEGRAM_ARCHIVE_CHANNEL_USERNAME": "new_archive"}
            ):
                with self.assertRaisesRegex(RuntimeError, "относится к"):
                    publisher.archive_reply_markup(
                        "dhammapada",
                        {"reference": "Глава 5 «Глупец», строфы 60–63"},
                    )

    def test_empty_library_is_rejected(self):
        empty = {book_id: [] for book_id in publisher.BOOKS}
        with self.assertRaisesRegex(RuntimeError, "пока не готова"):
            publisher.validate_passages(empty)

    def test_validation_rejects_fewer_than_fifteen_approved_passages(self):
        data = {book_id: [] for book_id in publisher.BOOKS}
        data["quran"] = [
            {
                "id": f"quran-{n}",
                "reference": "Сура 1, аят 1",
                "text": "Текст",
                "translation": "Г. С. Саблуков",
                "source_url": "https://lib.ru/RELIGION/ISLAM/koran_sab.txt",
                "rights_note": "Общественное достояние по отметке Lib.ru",
                "approved": True,
            }
            for n in range(14)
        ]
        with self.assertRaisesRegex(RuntimeError, "нужно минимум 15"):
            publisher.validate_passages(data, book_ids=["quran"])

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
                    "themes": [theme_id for theme_id, _label in publisher.DAILY_THEMES],
                }
                for n in range(15)
            ]
        publisher.validate_passages(data)
        data["quran"][0]["source_url"] = "not-a-url"
        with self.assertRaisesRegex(RuntimeError, r"HTTP\(S\)-ссылкой"):
            publisher.validate_passages(data, book_ids=["quran"])

    def test_one_book_can_be_previewed_independently(self):
        data = {book_id: [] for book_id in publisher.BOOKS}
        data["quran"] = [
            {
                "id": f"quran-{n}",
                "reference": "Сура 1, аят 1",
                "text": "Текст",
                "translation": "Г. С. Саблуков",
                "source_url": "https://lib.ru/RELIGION/ISLAM/koran_sab.txt",
                "rights_note": "Общественное достояние по отметке Lib.ru",
                "approved": True,
            }
            for n in range(15)
        ]
        publisher.validate_passages(data, book_ids=["quran"])
        with self.assertRaisesRegex(RuntimeError, "ДХАММАПАДА"):
            publisher.validate_passages(data)

    def test_schedule_cron_resolves(self):
        self.assertEqual(publisher.resolve_schedule("0 6 * * *"), (9, "quran"))
        self.assertEqual(publisher.resolve_schedule("0 18 * * *"), (21, "tao_te_ching"))
        with self.assertRaises(RuntimeError):
            publisher.resolve_schedule("*/5 5-18 * * *")



    def test_daily_plan_is_reproducible_and_rotates_book_order(self):
        day = date(2026, 12, 15)
        plan_a = publisher.build_daily_plan(day)
        plan_b = publisher.build_daily_plan(day)
        self.assertEqual(
            [(item["book_id"], item["scheduled_at"]) for item in plan_a],
            [(item["book_id"], item["scheduled_at"]) for item in plan_b],
        )
        next_day = publisher.build_daily_plan(date(2026, 12, 16))
        self.assertNotEqual(plan_a[0]["book_id"], next_day[0]["book_id"])

    def test_daily_plan_uses_six_distinct_moscow_hours_inside_window(self):
        plan = publisher.build_daily_plan(date(2026, 12, 15))
        hours = [item["scheduled_at"].hour for item in plan]
        self.assertEqual(len(plan), 6)
        self.assertEqual(len(set(hours)), 6)
        self.assertTrue(all(8 <= hour <= 22 for hour in hours))
        self.assertTrue(all(item["scheduled_at"].minute % 5 == 0 for item in plan))
        self.assertTrue(all(item["scheduled_at"].tzinfo is publisher.TZ for item in plan))
        self.assertTrue(all(
            item["scheduled_at"].hour < 22 or item["scheduled_at"].minute == 0
            for item in plan
        ))

    def test_daily_theme_is_common_to_the_whole_day(self):
        plan = publisher.build_daily_plan(date(2026, 12, 15))
        self.assertEqual(len({item["theme_id"] for item in plan}), 1)
        self.assertEqual(plan[0]["theme_id"], publisher.theme_for_day(date(2026, 12, 15))[0])

    def test_daily_selection_requires_matching_theme(self):
        passage = {
            "id": "quran-test",
            "reference": "Сура 1, аят 1",
            "text": "Текст",
            "translation": "Переводчик",
            "source_url": "https://example.org",
            "rights_note": "Подтверждённый источник",
            "approved": True,
            "themes": ["wisdom"],
        }
        data = {"quran": [passage]}
        chosen = publisher.choose_passage("quran", data, {}, theme_id="wisdom")
        self.assertEqual(chosen["id"], "quran-test")
        with self.assertRaises(publisher.NoEligiblePassage):
            publisher.choose_passage("quran", data, {}, theme_id="patience")

    def test_due_slot_is_selected_once_in_time_order(self):
        day = date(2026, 12, 15)
        first = publisher.build_daily_plan(day)[0]
        before = first["scheduled_at"].replace(hour=7, minute=55)
        self.assertIsNone(publisher.next_due_publication(before, {}))
        due = publisher.next_due_publication(first["scheduled_at"], {})
        self.assertEqual(due["slot_key"], first["slot_key"])
        state = {"published_slots": [first["slot_key"]]}
        following = publisher.next_due_publication(first["scheduled_at"], state)
        self.assertIsNone(following)

    def test_theme_label_is_included_in_daily_message(self):
        passage = {
            "id": "test-1",
            "reference": "Глава 1, строфа 1",
            "text": "Тестовый текст",
            "translation": "Тестовый перевод",
            "source_url": "https://example.org/source",
            "rights_note": "Тестовая заметка о правах",
            "approved": True,
        }
        message = publisher.format_message("dhammapada", passage, theme_id="wisdom")
        self.assertIn("Тема дня: Мудрость", message)



    def test_all_committed_libraries_are_ready_and_thematically_covered(self):
        from pathlib import Path
        data = json.loads((Path(__file__).parent / "data" / "passages.json").read_text(encoding="utf-8"))
        publisher.validate_passages(data)
        for book_id in publisher.BOOKS:
            approved = [p for p in data[book_id] if p.get("approved") is True]
            for theme_id, _label in publisher.DAILY_THEMES:
                self.assertGreaterEqual(
                    sum(theme_id in p.get("themes", []) for p in approved),
                    publisher.MIN_PASSAGES_PER_THEME,
                    f"{book_id} lacks coverage for {theme_id}",
                )
            for passage in approved:
                message = publisher.format_message(book_id, passage, theme_id="wisdom")
                self.assertLessEqual(len(message), 4096)

    def test_theme_selection_does_not_fallback_to_recent_quote(self):
        passage = {
            "id": "quran-test",
            "reference": "Сура 1, аят 1",
            "text": "Текст",
            "translation": "Переводчик",
            "source_url": "https://example.org",
            "rights_note": "Подтверждённый источник",
            "approved": True,
            "themes": ["wisdom"],
        }
        data = {"quran": [passage]}
        state = {"recent": {"quran": ["quran-test"]}}
        with self.assertRaises(publisher.NoEligiblePassage):
            publisher.choose_passage("quran", data, state, theme_id="wisdom")

    def test_skipped_slots_are_not_selected_again(self):
        day = date(2026, 12, 15)
        first = publisher.build_daily_plan(day)[0]
        state = {"skipped_slots": [first["slot_key"]], "published_slots": []}
        later = publisher.build_daily_plan(day)[1]["scheduled_at"]
        following = publisher.next_due_publication(later, state)
        self.assertNotEqual(following["slot_key"], first["slot_key"])

    def test_publish_due_skips_all_stale_slots_and_publishes_latest_current_slot(self):
        from datetime import datetime
        from unittest.mock import patch

        now = datetime(2026, 12, 16, 19, 35, tzinfo=publisher.TZ)
        plan = publisher.build_daily_plan(now.date())
        state = {"published_slots": [], "skipped_slots": [], "recent": {}, "telegram_message_ids": []}
        stale_keys = [
            item["slot_key"] for item in plan
            if (now - item["scheduled_at"]).total_seconds() > 30 * 60
        ]
        current = [
            item for item in plan
            if (now - item["scheduled_at"]).total_seconds() <= 30 * 60
            and item["scheduled_at"] <= now
        ]
        self.assertTrue(stale_keys)
        self.assertTrue(current)
        expected = max(current, key=lambda item: item["scheduled_at"])

        with patch.object(publisher, "read_json", return_value=state), \
             patch.object(publisher, "save_state") as save_state, \
             patch.object(publisher, "publish", return_value=0) as publish:
            publisher.publish_due(now)

        self.assertEqual(state["skipped_slots"], stale_keys)
        save_state.assert_called_once_with(state)
        publish.assert_called_once_with(
            expected["book_id"],
            expected["slot_key"],
            theme_id=expected["theme_id"],
        )

    def test_publish_due_skips_all_stale_slots_without_publishing_backlog(self):
        from datetime import datetime
        from unittest.mock import patch

        now = datetime(2026, 12, 16, 19, 13, tzinfo=publisher.TZ)
        plan = publisher.build_daily_plan(now.date())
        state = {"published_slots": [], "skipped_slots": [], "recent": {}, "telegram_message_ids": []}
        stale_keys = [
            item["slot_key"] for item in plan
            if item["scheduled_at"] <= now
            and (now - item["scheduled_at"]).total_seconds() > 30 * 60
        ]
        with patch.object(publisher, "read_json", return_value=state), \
             patch.object(publisher, "save_state") as save_state, \
             patch.object(publisher, "publish") as publish:
            publisher.publish_due(now)

        self.assertEqual(state["skipped_slots"], stale_keys)
        save_state.assert_called_once_with(state)
        publish.assert_not_called()

if __name__ == "__main__":
    unittest.main()
