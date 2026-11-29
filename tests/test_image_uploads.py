import io
import os
import tempfile
import unittest

from PIL import Image

from utils.image_uploads import (
    ImageUploadError,
    MAX_PHOTO_BYTES,
    save_uploaded_photos,
)


class FakeUpload:
    def __init__(self, filename, content):
        self.filename = filename
        self.stream = io.BytesIO(content)


def make_image_bytes(image_format="PNG"):
    output = io.BytesIO()
    Image.new("RGB", (80, 60), (40, 120, 70)).save(output, format=image_format)
    return output.getvalue()


class ImageUploadTests(unittest.TestCase):
    def test_valid_image_is_saved_with_server_generated_name(self):
        with tempfile.TemporaryDirectory() as folder:
            upload = FakeUpload("../../visitor.png", make_image_bytes("PNG"))
            names = save_uploaded_photos([upload], folder)
            self.assertEqual(len(names), 1)
            self.assertRegex(names[0], r"^[a-f0-9]{32}\.png$")
            self.assertTrue(os.path.isfile(os.path.join(folder, names[0])))
            with Image.open(os.path.join(folder, names[0])) as saved:
                self.assertEqual(saved.format, "PNG")
                self.assertEqual(saved.size, (80, 60))

    def test_real_content_not_filename_extension_controls_saved_format(self):
        with tempfile.TemporaryDirectory() as folder:
            upload = FakeUpload("photo.jpg", make_image_bytes("PNG"))
            names = save_uploaded_photos([upload], folder)
            self.assertTrue(names[0].endswith(".png"))

    def test_rejects_non_image_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            upload = FakeUpload("fake.jpg", b"this is not an image")
            with self.assertRaises(ImageUploadError):
                save_uploaded_photos([upload], folder)
            self.assertEqual(os.listdir(folder), [])

    def test_rejects_photo_larger_than_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            upload = FakeUpload("large.jpg", b"x" * (MAX_PHOTO_BYTES + 1))
            with self.assertRaises(ImageUploadError):
                save_uploaded_photos([upload], folder)
            self.assertEqual(os.listdir(folder), [])

    def test_rejects_more_than_five_photos(self):
        with tempfile.TemporaryDirectory() as folder:
            uploads = [FakeUpload(f"{i}.png", make_image_bytes()) for i in range(6)]
            with self.assertRaises(ImageUploadError):
                save_uploaded_photos(uploads, folder)
            self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    unittest.main()
