import unittest
from package_release import MODELS, validate


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.files = ['SilverPalace/_internal/onnxocr/models/ppocrv6/small/' + name
                      for name in sorted(MODELS) + ['ppocrv6_dict.txt']]

    def test_runtime_only(self):
        validate(self.files, ['look', 'pilot', 'onnxocr.onnx_paddleocr'])

    def test_unwanted_or_missing_files(self):
        for files in (self.files[1:], self.files[:-1], self.files + ['v4.onnx'],
                      self.files + ['cv2/opencv_videoio_ffmpeg4130_64.dll']):
            with self.assertRaises(ValueError):
                validate(files, [])

    def test_developer_modules(self):
        for name in ('simulate', 'evaluate_ocr', 'evaluate_scenarios', 'rapidocr_onnxruntime.main'):
            with self.assertRaises(ValueError):
                validate(self.files, [name])
