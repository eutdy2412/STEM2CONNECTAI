import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from ingestion.stages import gemini_secrets


class TestGeminiSecrets(unittest.TestCase):
    def setUp(self):
        project_root = Path(__file__).resolve().parents[2]
        self.temp_dir = tempfile.TemporaryDirectory(dir=project_root)
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.project_secrets = self.root / "project" / ".streamlit" / "secrets.toml"
        self.user_secrets = self.root / "home" / ".streamlit" / "secrets.toml"
        self.project_secrets.parent.mkdir(parents=True)
        self.user_secrets.parent.mkdir(parents=True)
        self.path_patches = (
            patch.object(gemini_secrets, "PROJECT_SECRETS_PATH", self.project_secrets),
            patch.object(gemini_secrets, "USER_SECRETS_PATH", self.user_secrets),
        )
        for path_patch in self.path_patches:
            path_patch.start()
            self.addCleanup(path_patch.stop)

    def write_secret(self, path, value):
        path.write_text('GEMINI_API_KEY = "{}"\n'.format(value), encoding="utf-8")

    def test_environment_value_has_highest_precedence(self):
        self.write_secret(self.project_secrets, "project-dummy")
        self.write_secret(self.user_secrets, "user-dummy")

        with patch.dict(os.environ, {"GEMINI_API_KEY": "environment-dummy"}):
            self.assertEqual(
                gemini_secrets.get_gemini_api_key(), "environment-dummy"
            )

    def test_project_file_overrides_user_file(self):
        self.write_secret(self.project_secrets, "project-dummy")
        self.write_secret(self.user_secrets, "user-dummy")

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            self.assertEqual(gemini_secrets.get_gemini_api_key(), "project-dummy")

    def test_user_file_is_used_when_project_file_is_absent(self):
        self.write_secret(self.user_secrets, "user-dummy")

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            self.assertEqual(gemini_secrets.get_gemini_api_key(), "user-dummy")

    def test_streamlit_secrets_are_used_as_server_side_fallback(self):
        fake_streamlit = types.ModuleType("streamlit")
        fake_streamlit.secrets = {"GEMINI_API_KEY": "cloud-dummy"}

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            with patch.dict("sys.modules", {"streamlit": fake_streamlit}):
                self.assertEqual(
                    gemini_secrets.get_gemini_api_key(), "cloud-dummy"
                )

    def test_missing_streamlit_secrets_file_uses_actionable_error(self):
        class MissingSecretsModule(types.ModuleType):
            @property
            def secrets(self):
                raise FileNotFoundError("synthetic missing secrets file")

        fake_streamlit = MissingSecretsModule("streamlit")

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            with patch.dict("sys.modules", {"streamlit": fake_streamlit}):
                with self.assertRaisesRegex(RuntimeError, "Streamlit Community Cloud"):
                    gemini_secrets.get_gemini_api_key()

    def test_missing_key_error_is_actionable_without_echoing_a_value(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            with patch.dict("sys.modules", {"streamlit": None}):
                with self.assertRaisesRegex(RuntimeError, "Streamlit Community Cloud"):
                    gemini_secrets.get_gemini_api_key()

    def test_invalid_multiline_environment_value_is_not_returned(self):
        with patch.dict(
            os.environ, {"GEMINI_API_KEY": "dummy-first\ndummy-second"}
        ):
            with self.assertRaisesRegex(RuntimeError, "single-line") as error:
                gemini_secrets.get_gemini_api_key()
            self.assertNotIn("dummy-first", str(error.exception))

    def test_secret_file_is_ignored_but_example_remains_trackable(self):
        project_root = Path(__file__).resolve().parents[2]
        secret_path = ".streamlit/secrets.toml"
        example_path = ".streamlit/secrets.toml.example"
        secret_result = subprocess.run(
            [
                "git",
                "-C",
                str(project_root),
                "check-ignore",
                "--no-index",
                "--quiet",
                secret_path,
            ],
            check=False,
        )
        example_result = subprocess.run(
            [
                "git",
                "-C",
                str(project_root),
                "check-ignore",
                "--no-index",
                "--quiet",
                example_path,
            ],
            check=False,
        )

        self.assertEqual(secret_result.returncode, 0)
        self.assertEqual(example_result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
