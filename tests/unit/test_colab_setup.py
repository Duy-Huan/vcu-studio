"""google-colab-cli is part of the image, and its login lives only in the private cache volume."""

from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_image_installs_a_pinned_colab_cli_in_its_own_python() -> None:
    text = (ROOT / "Containerfile").read_text("utf-8")
    assert "google-colab-cli==0.8.0" in text and "--python 3.12" in text and "keyrings.alt==" in text
    assert "scripts/vcu-colab" in text


def test_wrapper_keeps_the_login_in_a_private_folder_of_the_cache_volume() -> None:
    script = ROOT / "scripts" / "vcu-colab"
    text = script.read_text("utf-8")
    assert script.stat().st_mode & 0o111
    assert "/root/.cache/vcu-colab" in text and "umask 077" in text and "chmod 700" in text
    assert "keyrings.alt.file.PlaintextKeyring" in text and 'exec colab "$@"' in text
