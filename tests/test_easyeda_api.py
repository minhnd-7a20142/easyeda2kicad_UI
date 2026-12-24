from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

import requests


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from altium_lcsc_importer.easyeda_api import EasyEdaApi, EasyEdaModelDownloadError


class EasyEdaApiTests(unittest.TestCase):
    def test_lcsc_search_reports_footprint_and_3d_capabilities(self) -> None:
        api = EasyEdaApi()
        api.get_component = Mock(
            return_value={
                "result": {
                    "title": "Example",
                    "description": "Example part",
                    "dataStr": {
                        "head": {
                            "c_para": {
                                "Manufacturer Part": "EXAMPLE-1",
                                "Manufacturer": "ACME",
                                "package": "QFN-8",
                            }
                        }
                    },
                    "packageDetail": {
                        "dataStr": {
                            "shape": [
                                "PAD~1~2~3",
                                'SVGNODE~{"attrs":{"uuid":"model-id"}}',
                            ]
                        }
                    },
                }
            }
        )

        result = api.search("c123")[0]

        self.assertEqual(result.mpn, "EXAMPLE-1")
        self.assertTrue(result.has_footprint)
        self.assertTrue(result.has_3d)

    def test_mpn_search_uses_device_info_for_description_and_capabilities(self) -> None:
        api = EasyEdaApi()
        response = Mock()
        response.json.return_value = {
            "result": {
                "productList": [
                    {
                        "number": "C456",
                        "mpn": "EXAMPLE-2",
                        "manufacturer": "ACME",
                        "device_info": {
                            "Description": "Detailed component description",
                            "attributes": {"Footprint": "SOT-23"},
                            "footprint_info": {"model_3d": {"uuid": "model-id"}},
                        },
                    }
                ]
            }
        }
        api.session.post = Mock(return_value=response)

        result = api.search("EXAMPLE-2")[0]

        self.assertEqual(result.description, "Detailed component description")
        self.assertEqual(result.package, "SOT-23")
        self.assertTrue(result.has_footprint)
        self.assertTrue(result.has_3d)

    def test_session_retries_transient_download_failures(self) -> None:
        api = EasyEdaApi()
        retry = api.session.get_adapter("https://").max_retries

        self.assertEqual(retry.connect, 3)
        self.assertEqual(retry.read, 2)
        self.assertIn(503, retry.status_forcelist)

    def test_model_download_error_is_actionable_and_hides_transport_details(self) -> None:
        api = EasyEdaApi()
        api.session.get = Mock(side_effect=requests.ConnectionError("getaddrinfo failed"))

        with self.assertRaises(EasyEdaModelDownloadError) as raised:
            api.download_step("fake-model-id")

        message = str(raised.exception)
        self.assertIn("modules.easyeda.com", message)
        self.assertIn("Symbol và footprint vẫn được import", message)
        self.assertNotIn("fake-model-id", message)


if __name__ == "__main__":
    unittest.main()
