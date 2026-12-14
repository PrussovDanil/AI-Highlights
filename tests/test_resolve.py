import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.resolve import main, summary
from app.resolve_inventory import InventoryError, inventory


def folder(uid: str, *items: Mock) -> Mock:
    node = Mock(spec=["GetName", "GetUniqueId", "GetClipList", "GetSubFolderList"])
    node.GetUniqueId.return_value = uid
    node.GetName.return_value = uid
    node.GetClipList.return_value = list(items)
    node.GetSubFolderList.return_value = []
    return node


def item(uid: str, **props: object) -> Mock:
    clip = Mock(spec=["GetName", "GetUniqueId", "GetClipProperty"])
    clip.GetName.return_value = "Объект"
    clip.GetUniqueId.return_value = uid
    clip.GetClipProperty.return_value = props
    return clip


class ResolveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resolve = Mock(spec=["GetProjectManager"])
        self.manager = self.resolve.GetProjectManager.return_value
        self.project = self.manager.GetCurrentProject.return_value
        self.project.GetName.return_value = "Тест"
        self.root = folder("Master")
        self.project.GetMediaPool.return_value.GetRootFolder.return_value = self.root

    def test_nested_files_and_non_file_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "клип.mp4"
            source.write_bytes(b"test")
            self.root.GetClipList.return_value = [item("timeline", Type="Временная шкала")]
            child = folder(
                "Видео",
                item("video", **{"File Path": str(source), "FPS": 60.0, "Video Codec": "H.264"}),
                item("audio", **{"File Path": str(source.with_suffix(".wav"))}),
            )
            self.root.GetSubFolderList.return_value = [child]
            report = inventory(self.resolve)
            self.assertEqual(source.read_bytes(), b"test")
        self.assertEqual(report.folders, 2)
        self.assertEqual([c.uid for c in report.clips], ["timeline", "video", "audio"])
        self.assertEqual([c.available for c in report.clips], [False, True, False])
        self.assertEqual(report.clips[1].folder, "Master/Видео")
        self.assertEqual(report.clips[1].fps, "60.0")
        self.assertIn("1/2", summary(report))
        self.assertNotIn(tmp, summary(report))

    def test_empty(self) -> None:
        self.assertEqual(inventory(self.resolve).clips, [])

    def test_no_connection_or_project(self) -> None:
        with self.assertRaises(InventoryError):
            inventory(None)
        self.manager.GetCurrentProject.return_value = None
        with self.assertRaisesRegex(InventoryError, "Откройте проект"):
            inventory(self.resolve)

    def test_bad_folder_and_cycle(self) -> None:
        self.root.GetSubFolderList.return_value = [self.root]
        with self.assertRaisesRegex(InventoryError, "повтор"):
            inventory(self.resolve)
        self.root.GetClipList.return_value = None
        with self.assertRaises(InventoryError):
            inventory(self.resolve)

    def test_private_error(self) -> None:
        self.root.GetClipList.side_effect = OSError("hidden-path")
        with self.assertRaises(InventoryError) as error:
            inventory(self.resolve)
        self.assertNotIn("hidden-path", str(error.exception))

    @patch("sys.argv", ["resolve"])
    @patch("sys.stderr")
    @patch("subprocess.run", side_effect=subprocess.TimeoutExpired("python", 60))
    def test_timeout(self, run, stderr) -> None:
        self.assertEqual(main(), 1)
        self.assertTrue(stderr.write.called)
