import unittest
from unittest.mock import patch

from app.main import list_files_api, playlist_files_api


class FileListApiTests(unittest.TestCase):
    def test_filters_before_pagination_and_returns_total(self) -> None:
        files = [
            {
                "id": 1,
                "source": "content",
                "relative_path": "Holiday.mp4",
                "size_bytes": 1024,
            },
            {
                "id": 2,
                "source": "content2",
                "relative_path": "holiday.mp4",
                "size_bytes": 2048,
            },
            {
                "id": 3,
                "source": "content2",
                "relative_path": "holiday.jpg",
                "size_bytes": 4096,
            },
        ]
        with (
            patch("app.main.get_files", return_value=files),
            patch("app.main.resolve_content_path", return_value=None),
        ):
            result = list_files_api(
                query="HOLIDAY",
                category="video",
                source="content2",
                page=1,
                page_size=1,
            )

        self.assertEqual(result["total"], 1)
        self.assertEqual([item["id"] for item in result["items"]], [2])
        self.assertEqual(result["items"][0]["size_display"], "2.00 KiB")

    def test_paginates_filtered_results(self) -> None:
        files = [
            {
                "id": file_id,
                "source": "content",
                "relative_path": f"clip-{file_id}.mp4",
                "size_bytes": 1,
            }
            for file_id in range(1, 4)
        ]
        with (
            patch("app.main.get_files", return_value=files),
            patch("app.main.resolve_content_path", return_value=None),
        ):
            result = list_files_api(
                query="",
                category="all",
                source="all",
                page=2,
                page_size=1,
            )

        self.assertEqual(result["total"], 3)
        self.assertEqual([item["id"] for item in result["items"]], [2])

    def test_playlist_endpoint_returns_only_requested_media(self) -> None:
        files = [
            {"id": 1, "filename": "first.mp3"},
            {"id": 2, "filename": "second.mp4"},
        ]
        with patch("app.main.playable_files", return_value=files):
            result = playlist_files_api(ids=[2])

        self.assertEqual(result["items"], [files[1]])


if __name__ == "__main__":
    unittest.main()
